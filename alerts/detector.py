"""Spike detection over topic and entity time series."""

from __future__ import annotations

import os
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pipeline.models import Alert, Article, ArticleEntity, ArticleTopic, Entity, Topic


@dataclass(slots=True)
class SpikeConfig:
    lookback_days: int = 14
    k_std: float = 2.0
    min_count: int = 5
    cooldown_hours: int = 24
    method: str = "zscore"
    ewma_alpha: float = 0.3

    @classmethod
    def from_env(cls) -> SpikeConfig:
        """Build config from ALERT_* env vars, falling back to defaults."""
        defaults = cls()

        def _int(key: str, fallback: int) -> int:
            raw = os.getenv(key)
            try:
                return int(str(raw).strip()) if raw not in (None, "") else fallback
            except ValueError:
                return fallback

        def _float(key: str, fallback: float) -> float:
            raw = os.getenv(key)
            try:
                return float(str(raw).strip()) if raw not in (None, "") else fallback
            except ValueError:
                return fallback

        method = (os.getenv("ALERT_METHOD") or defaults.method).strip().lower()
        if method not in {"zscore", "ewma"}:
            method = defaults.method
        return cls(
            lookback_days=_int("ALERT_LOOKBACK_DAYS", defaults.lookback_days),
            k_std=_float("ALERT_K_STD", defaults.k_std),
            min_count=_int("ALERT_MIN_COUNT", defaults.min_count),
            cooldown_hours=_int("ALERT_COOLDOWN_HOURS", defaults.cooldown_hours),
            method=method,
            ewma_alpha=_float("ALERT_EWMA_ALPHA", defaults.ewma_alpha),
        )


def is_spike(
    current: float,
    history: Sequence[float],
    config: SpikeConfig,
) -> tuple[bool, float, float]:
    """Evaluate whether current count exceeds baseline + k_std * std and min_count."""
    arr = np.asarray(history, dtype=np.float64) if history else np.zeros(1, dtype=np.float64)
    if config.method == "ewma":
        alpha = config.ewma_alpha
        ewma = float(arr[0])
        for val in arr[1:]:
            ewma = alpha * float(val) + (1.0 - alpha) * ewma
        baseline = ewma
        std = float(np.std(arr))
    else:
        baseline = float(np.mean(arr))
        std = float(np.std(arr))
    threshold = baseline + config.k_std * std
    fired = current >= config.min_count and current > threshold
    return fired, baseline, threshold


def _in_cooldown(
    db: Session, *, subject_type: str, subject_id: int, as_of: datetime, cooldown_hours: int
) -> bool:
    cutoff = as_of - timedelta(hours=cooldown_hours)
    existing = db.scalar(
        select(Alert.id).where(
            Alert.kind == "spike",
            Alert.subject_type == subject_type,
            Alert.subject_id == subject_id,
            Alert.detected_at >= cutoff,
        )
    )
    return existing is not None


def detect_spikes(
    db: Session,
    *,
    target_date: date,
    as_of: datetime | None = None,
    config: SpikeConfig | None = None,
) -> list[Alert]:
    """Detect topic and entity volume spikes for target_date."""
    cfg = config or SpikeConfig.from_env()
    now = as_of or datetime.now(UTC)
    created: list[Alert] = []
    hist_dates = [target_date - timedelta(days=i) for i in range(1, cfg.lookback_days + 1)]

    # Topic spikes
    today_topics = list(db.scalars(select(Topic).where(Topic.created_for_date == target_date)))
    for topic in today_topics:
        if _in_cooldown(
            db, subject_type="topic", subject_id=topic.id, as_of=now, cooldown_hours=cfg.cooldown_hours
        ):
            continue
        hist_rows = dict(
            db.execute(
                select(Topic.created_for_date, Topic.article_count).where(
                    Topic.label == topic.label, Topic.created_for_date.in_(hist_dates)
                )
            ).all()
        )
        history = [float(hist_rows.get(d, 0)) for d in hist_dates]
        fired, baseline, _ = is_spike(float(topic.article_count), history, cfg)
        if not fired:
            continue
        top_arts = db.execute(
            select(Article.id, Article.title, Article.url)
            .join(ArticleTopic, ArticleTopic.article_id == Article.id)
            .where(ArticleTopic.topic_id == topic.id)
            .order_by(Article.published_at.desc())
            .limit(3)
        ).all()
        alert = Alert(
            kind="spike",
            subject_type="topic",
            subject_id=topic.id,
            detected_at=now,
            magnitude=float(topic.article_count),
            baseline=baseline,
            details_json={
                "name": topic.label,
                "date": target_date.isoformat(),
                "top_articles": [
                    {"id": r[0], "title": r[1], "url": r[2]} for r in top_arts
                ],
            },
        )
        db.add(alert)
        created.append(alert)

    # Entity spikes
    day_start = datetime(target_date.year, target_date.month, target_date.day, tzinfo=UTC)
    day_end = day_start + timedelta(days=1)
    hist_start = day_start - timedelta(days=cfg.lookback_days)
    ent_rows = db.execute(
        select(Entity.id, Entity.canonical_name, func.count(func.distinct(ArticleEntity.article_id)))
        .join(ArticleEntity, ArticleEntity.entity_id == Entity.id)
        .join(Article, Article.id == ArticleEntity.article_id)
        .where(Article.published_at >= day_start, Article.published_at < day_end)
        .group_by(Entity.id, Entity.canonical_name)
    ).all()
    for ent_id, ent_name, today_count in ent_rows:
        if _in_cooldown(
            db, subject_type="entity", subject_id=ent_id, as_of=now, cooldown_hours=cfg.cooldown_hours
        ):
            continue
        art_dates = db.scalars(
            select(Article.published_at)
            .join(ArticleEntity, ArticleEntity.article_id == Article.id)
            .where(
                ArticleEntity.entity_id == ent_id,
                Article.published_at >= hist_start,
                Article.published_at < day_start,
            )
        ).all()
        counts_by_day: dict[date, int] = defaultdict(int)
        for dt in art_dates:
            if dt is not None:
                counts_by_day[dt.date()] += 1
        history = [float(counts_by_day.get(d, 0)) for d in hist_dates]
        fired, baseline, _ = is_spike(float(today_count), history, cfg)
        if not fired:
            continue
        top_arts = db.execute(
            select(Article.id, Article.title, Article.url)
            .join(ArticleEntity, ArticleEntity.article_id == Article.id)
            .where(
                ArticleEntity.entity_id == ent_id,
                Article.published_at >= day_start,
                Article.published_at < day_end,
            )
            .order_by(Article.published_at.desc())
            .limit(3)
        ).all()
        alert = Alert(
            kind="spike",
            subject_type="entity",
            subject_id=ent_id,
            detected_at=now,
            magnitude=float(today_count),
            baseline=baseline,
            details_json={
                "name": ent_name,
                "date": target_date.isoformat(),
                "top_articles": [
                    {"id": r[0], "title": r[1], "url": r[2]} for r in top_arts
                ],
            },
        )
        db.add(alert)
        created.append(alert)

    db.commit()
    return created


def retrospective_evaluate(
    series: dict[tuple[str, str], dict[date, float]],
    events: list[tuple[str, str, date]],
    config: SpikeConfig,
    *,
    tolerance_days: int = 0,
) -> dict[str, Any]:
    """Evaluate spike recall and false positives against labeled historical events."""
    detected_dates: dict[tuple[str, str], set[date]] = defaultdict(set)
    for key, day_map in series.items():
        days = sorted(day_map.keys())
        for d in days:
            history = [
                float(day_map.get(d - timedelta(days=i), 0.0))
                for i in range(1, config.lookback_days + 1)
            ]
            fired, _, _ = is_spike(float(day_map[d]), history, config)
            if fired:
                detected_dates[key].add(d)

    events_detected = 0
    matched_detections: set[tuple[str, str, date]] = set()
    for stype, sname, ev_date in events:
        key = (stype, sname)
        found = False
        for offset in range(-tolerance_days, tolerance_days + 1):
            cand = ev_date + timedelta(days=offset)
            if cand in detected_dates.get(key, set()):
                found = True
                matched_detections.add((stype, sname, cand))
        if found:
            events_detected += 1

    total_detections = sum(len(v) for v in detected_dates.values())
    false_positives = max(0, total_detections - len(matched_detections))
    total_events = len(events)
    return {
        "events_total": total_events,
        "events_detected": events_detected,
        "recall": (events_detected / total_events) if total_events else 0.0,
        "false_positives": false_positives,
    }
