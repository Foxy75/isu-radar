"""Offline tests for Newsroom Radar PostgreSQL query layer in dashboard/db.py."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

import dashboard.db as dash_db
from dashboard.db import (
    acknowledge_alert,
    acknowledge_all_alerts,
    load_alerts,
    load_entities,
    load_overview_metrics,
    load_scraper_health,
    load_sources,
    load_topics,
    load_unread_alert_count,
    load_unread_alerts,
    search_articles,
)
from pipeline.models import (
    Alert,
    Article,
    ArticleEntity,
    ArticleTopic,
    Base,
    CrawlRun,
    Entity,
    Source,
    Topic,
)


def test_article_filters_sources_semantics() -> None:
    clauses, params, expanding = dash_db._article_filters()
    assert clauses == []
    assert params == {}
    assert expanding == []

    clauses, _params, _expanding = dash_db._article_filters(sources=[])
    assert clauses == ["1 = 0"]

    clauses, params, expanding = dash_db._article_filters(sources=["kompas"])
    assert "s.name IN :sources" in clauses[0]
    assert params["sources"] == ["kompas"]
    assert expanding


def test_dashboard_empty_state() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    assert load_sources(engine) == []
    assert load_unread_alert_count(engine) == 0
    assert load_unread_alerts(engine) == []
    assert load_topics(engine) == []
    assert load_entities(engine) == []
    assert load_alerts(engine) == []
    assert load_scraper_health(engine) == []
    assert search_articles(engine, "   ") == []

    overview = load_overview_metrics(engine)
    assert overview == {
        "articles": 0,
        "active_sources": 0,
        "topics": 0,
        "alerts": 0,
        "unread_alerts": 0,
        "top_spike": None,
    }


def test_dashboard_queries_and_alert_acknowledgement(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal: sessionmaker[Session] = sessionmaker(bind=engine, expire_on_commit=False)

    with SessionLocal() as db:
        src = Source(name="kompas", base_url="https://kompas.com", is_active=True)
        db.add(src)
        db.flush()

        art = Article(
            source_id=src.id,
            url="https://kompas.com/1",
            title="Inflasi dan Suku Bunga BI",
            body="Berita ekonomi nasional.",
            published_at=datetime(2026, 12, 15, 10, 0, tzinfo=UTC),
            content_hash="hash-1",
        )
        db.add(art)
        db.flush()

        topic = Topic(
            label="inflasi, suku, bunga",
            keywords=["inflasi", "suku", "bunga"],
            created_for_date=date(2026, 12, 15),
            article_count=1,
        )
        db.add(topic)
        db.flush()
        db.add(ArticleTopic(article_id=art.id, topic_id=topic.id, probability=0.95))

        ent = Entity(canonical_name="Bank Indonesia", type="ORG")
        db.add(ent)
        db.flush()
        db.add(ArticleEntity(article_id=art.id, entity_id=ent.id, mention_text="BI", count=3))

        a1 = Alert(
            kind="spike",
            subject_type="topic",
            subject_id=topic.id,
            detected_at=datetime(2026, 12, 15, 11, 0, tzinfo=UTC),
            magnitude=6.0,
            baseline=1.0,
            details_json={"name": "inflasi"},
            notified_at=None,
        )
        a2 = Alert(
            kind="spike",
            subject_type="entity",
            subject_id=ent.id,
            detected_at=datetime(2026, 12, 15, 12, 0, tzinfo=UTC),
            magnitude=8.0,
            baseline=2.0,
            details_json={"name": "Bank Indonesia"},
            notified_at=None,
        )
        db.add_all([a1, a2])

        db.add(
            CrawlRun(
                source_id=src.id,
                started_at=datetime(2026, 12, 15, 8, 0, tzinfo=UTC),
                finished_at=datetime(2026, 12, 15, 8, 5, tzinfo=UTC),
                status="success",
                pages_attempted=10,
                pages_ok=10,
                pages_failed=0,
                selector_failures=0,
                avg_latency_ms=120.0,
            )
        )
        db.commit()
        a1_id = a1.id

    overview = load_overview_metrics(engine)
    assert overview["articles"] == 1
    assert overview["active_sources"] == 1
    assert overview["topics"] == 1
    assert overview["alerts"] == 2
    assert overview["unread_alerts"] == 2
    assert overview["top_spike"] is not None

    assert len(load_topics(engine)) == 1
    entities = load_entities(engine)
    assert len(entities) == 1
    assert entities[0]["canonical_name"] == "Bank Indonesia"
    assert len(load_scraper_health(engine)) == 1

    assert load_unread_alert_count(engine) == 2
    unread = load_unread_alerts(engine)
    assert len(unread) == 2
    assert unread[0]["details_json"]["name"] == "Bank Indonesia"

    assert acknowledge_alert(engine, a1_id) is True
    assert acknowledge_alert(engine, a1_id) is False
    assert load_unread_alert_count(engine) == 1
    assert len(load_alerts(engine, status="acknowledged")) == 1
    assert len(load_alerts(engine, status="unread")) == 1

    assert acknowledge_all_alerts(engine) == 1
    assert load_unread_alert_count(engine) == 0

    captured: dict[str, Any] = {}

    def _fake_exec(_eng: Any, sql: str, params: dict[str, Any], _exp: Any) -> list[dict[str, Any]]:
        captured["sql"] = sql
        captured["params"] = params
        return [{"id": 1, "title": "Inflasi dan Suku Bunga BI", "portal": "kompas"}]

    monkeypatch.setattr(dash_db, "_execute_rows", _fake_exec)
    hits = search_articles(engine, "inflasi", sources=["kompas"], sentiment="neutral")
    assert len(hits) == 1
    assert "plainto_tsquery('simple', :q)" in captured["sql"]
    assert captured["params"]["q"] == "inflasi"
