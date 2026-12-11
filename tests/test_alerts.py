"""Offline tests for spike detection, Telegram notifications, and scheduler."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

import alerts.run as alerts_run
import scheduler.jobs as jobs_mod
from alerts.detector import (
    SpikeConfig,
    detect_spikes,
    is_spike,
    retrospective_evaluate,
)
from alerts.notifier import format_alert_message, notify_pending_alerts
from pipeline.models import (
    Alert,
    Article,
    ArticleEntity,
    ArticleTopic,
    Base,
    Entity,
    Source,
    Topic,
)


def test_is_spike_zscore_ewma_and_min_count() -> None:
    history = [1.0, 2.0, 1.0, 2.0, 1.0, 2.0, 1.0, 2.0, 1.0, 2.0, 1.0, 2.0, 1.0, 2.0]
    z_cfg = SpikeConfig(method="zscore", k_std=2.0, min_count=5)
    fired, baseline, threshold = is_spike(6.0, history, z_cfg)
    assert fired is True
    assert baseline == pytest.approx(1.5)
    assert threshold == pytest.approx(2.5)

    # Below min_count guard even if > threshold
    fired_low, _, _ = is_spike(4.0, [0.0] * 14, z_cfg)
    assert fired_low is False

    ewma_cfg = SpikeConfig(method="ewma", k_std=2.0, min_count=5, ewma_alpha=0.5)
    fired_ewma, ewma_base, _ = is_spike(7.0, history, ewma_cfg)
    assert fired_ewma is True
    assert 1.0 <= ewma_base <= 2.0


def test_detect_spikes_topics_entities_and_cooldown() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal: sessionmaker[Session] = sessionmaker(bind=engine, expire_on_commit=False)

    target = date(2026, 12, 15)
    with SessionLocal() as db:
        src = Source(name="kompas", base_url="https://kompas.com")
        db.add(src)
        db.flush()

        ent = Entity(canonical_name="Bank Indonesia", type="ORG")
        db.add(ent)
        db.flush()

        # Prior 14 days: 1 topic article/day, 1 entity mention/day
        for offset in range(1, 15):
            day = target - timedelta(days=offset)
            db.add(
                Topic(
                    label="inflasi, suku, bunga",
                    keywords=["inflasi", "suku", "bunga"],
                    created_for_date=day,
                    article_count=1,
                )
            )
            art = Article(
                source_id=src.id,
                url=f"https://kompas.com/hist/{offset}",
                title=f"Berita hist {offset}",
                body="Isi rahasia tidak boleh terkirim",
                published_at=datetime(day.year, day.month, day.day, 10, 0, tzinfo=UTC),
                content_hash=f"h-hist-{offset}",
            )
            db.add(art)
            db.flush()
            db.add(
                ArticleEntity(article_id=art.id, entity_id=ent.id, mention_text="BI", count=1)
            )

        # Target day: 6 articles for both topic and entity -> triggers spikes
        today_topic = Topic(
            label="inflasi, suku, bunga",
            keywords=["inflasi", "suku", "bunga"],
            created_for_date=target,
            article_count=6,
        )
        db.add(today_topic)
        db.flush()

        for i in range(6):
            art = Article(
                source_id=src.id,
                url=f"https://kompas.com/today/{i}",
                canonical_url=f"https://kompas.com/today/{i}",
                title=f"Lonjakan Inflasi Hari Ini {i}",
                body="FULL_BODY_MUST_NOT_LEAK",
                published_at=datetime(target.year, target.month, target.day, 9, i, tzinfo=UTC),
                content_hash=f"h-today-{i}",
            )
            db.add(art)
            db.flush()
            db.add(ArticleTopic(article_id=art.id, topic_id=today_topic.id, probability=0.9))
            db.add(
                ArticleEntity(article_id=art.id, entity_id=ent.id, mention_text="BI", count=2)
            )
        db.commit()

        cfg = SpikeConfig(lookback_days=14, k_std=2.0, min_count=5, cooldown_hours=24)
        as_of = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
        alerts = detect_spikes(db, target_date=target, as_of=as_of, config=cfg)
        assert len(alerts) == 2
        assert {a.subject_type for a in alerts} == {"topic", "entity"}
        for alert in alerts:
            assert alert.notified_at is None
            msg = format_alert_message(alert)
            assert "Lonjakan Inflasi Hari Ini" in msg
            assert "FULL_BODY_MUST_NOT_LEAK" not in msg

        # Re-running within cooldown window must not create duplicate alerts.
        dup_alerts = detect_spikes(
            db,
            target_date=target,
            as_of=as_of + timedelta(hours=6),
            config=cfg,
        )
        assert dup_alerts == []

        # Running after cooldown window expires can record a new alert.
        later_alerts = detect_spikes(
            db,
            target_date=target,
            as_of=as_of + timedelta(hours=25),
            config=cfg,
        )
        assert len(later_alerts) == 2


def test_retrospective_evaluate_and_notifier() -> None:
    start = date(2026, 11, 1)
    series = {
        ("entity", "BMKG"): {
            start + timedelta(days=i): (9.0 if i == 15 else 1.0)
            for i in range(20)
        }
    }
    events = [("entity", "BMKG", start + timedelta(days=15))]
    cfg = SpikeConfig(lookback_days=14, k_std=2.0, min_count=5, cooldown_hours=24)
    report = retrospective_evaluate(series, events, cfg, tolerance_days=0)
    assert report["events_total"] == 1
    assert report["events_detected"] == 1
    assert report["recall"] == 1.0
    assert report["false_positives"] == 0

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal: sessionmaker[Session] = sessionmaker(bind=engine, expire_on_commit=False)
    with SessionLocal() as db:
        db.add(
            Alert(
                kind="spike",
                subject_type="entity",
                subject_id=1,
                detected_at=datetime(2026, 12, 15, 12, 0, tzinfo=UTC),
                magnitude=8.0,
                baseline=1.0,
                details_json={
                    "name": "BMKG",
                    "date": "2026-12-15",
                    "top_articles": [{"id": 1, "title": "Gempa", "url": "https://x.id/1"}],
                },
                notified_at=None,
            )
        )
        db.commit()

        def failing_sender(_msg: str) -> None:
            raise RuntimeError("network down")

        assert notify_pending_alerts(db, sender=failing_sender) == 0
        row = db.scalar(select(Alert))
        assert row is not None and row.notified_at is None

        sent_msgs: list[str] = []
        assert notify_pending_alerts(db, sender=sent_msgs.append) == 1
        assert len(sent_msgs) == 1
        assert "BMKG" in sent_msgs[0]
        db.refresh(row)
        assert row.notified_at is not None

        # Second pass sends nothing.
        assert notify_pending_alerts(db, sender=sent_msgs.append) == 0


def test_alerts_cli_and_scheduler(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal: sessionmaker[Session] = sessionmaker(bind=engine, expire_on_commit=False)

    monkeypatch.setattr(alerts_run, "get_engine", lambda: engine)
    monkeypatch.setattr(alerts_run, "get_session_factory", lambda _e: SessionLocal)
    assert alerts_run.main(["--date", "2026-12-15", "--dry-run"]) == 0
    assert alerts_run.main(["--date", "2026-12-15", "--notify"]) == 0

    scheduler = jobs_mod.build_scheduler(
        session_factory=SessionLocal,
        scheduler_cls=BackgroundScheduler,
    )
    job_ids = {j.id for j in scheduler.get_jobs()}
    assert job_ids == {"crawl", "nlp", "topics", "alerts"}

    called: list[str] = []
    monkeypatch.setattr(jobs_mod, "crawl_job", lambda **_: called.append("crawl"))
    monkeypatch.setattr(jobs_mod, "nlp_job", lambda: called.append("nlp"))
    monkeypatch.setattr(jobs_mod, "topics_job", lambda **_: called.append("topics"))
    monkeypatch.setattr(
        jobs_mod,
        "alerts_job",
        lambda **kw: called.append(f"alerts:{kw.get('notify')}"),
    )
    monkeypatch.setattr(jobs_mod, "get_engine", lambda: engine)
    monkeypatch.setattr(jobs_mod, "get_session_factory", lambda _e: SessionLocal)

    assert jobs_mod.main(["--once", "--no-notify"]) == 0
    assert called == ["crawl", "nlp", "topics", "alerts:False"]

    def _fake_topic_summary(_db: Any) -> int:
        return 0

    assert callable(_fake_topic_summary)
