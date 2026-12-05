"""Offline tests for Newsroom Radar dashboard queries and snapshot export."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from dashboard.db import (
    get_dashboard_engine,
    load_alerts,
    load_entities,
    load_overview_metrics,
    load_scraper_health,
    load_topic_portal_matrix,
    load_topics,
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
from scripts.export_snapshot import MAX_SNIPPET_LEN, export_snapshot


def test_export_snapshot_strips_body_and_supports_dashboard_queries(tmp_path: Path) -> None:
    src_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(src_engine)
    SessionLocal: sessionmaker[Session] = sessionmaker(bind=src_engine, expire_on_commit=False)

    with SessionLocal() as db:
        src = Source(name="kompas", base_url="https://kompas.com")
        db.add(src)
        db.flush()
        art = Article(
            source_id=src.id,
            url="https://kompas.com/1",
            title="Inflasi dan Suku Bunga BI",
            body="SECRET_BODY_PREFIX " + ("x" * 400),
            published_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
            content_hash="h1",
        )
        db.add(art)
        db.flush()
        ent = Entity(canonical_name="Bank Indonesia", type="ORG")
        db.add(ent)
        db.flush()
        db.add(ArticleEntity(article_id=art.id, entity_id=ent.id, mention_text="BI", count=2))
        topic = Topic(
            label="inflasi, suku",
            keywords=["inflasi", "suku"],
            created_for_date=date(2026, 12, 1),
            article_count=1,
        )
        db.add(topic)
        db.flush()
        db.add(ArticleTopic(article_id=art.id, topic_id=topic.id, probability=0.9))
        db.add(
            Alert(
                kind="spike",
                subject_type="topic",
                subject_id=topic.id,
                detected_at=datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
                magnitude=6.0,
                baseline=1.0,
                details_json={"name": "inflasi, suku"},
            )
        )
        db.add(CrawlRun(source_id=src.id, status="ok", pages_attempted=1, pages_ok=1))
        db.commit()

    snap_path = tmp_path / "demo_snapshot.db"
    export_snapshot(src_engine, snap_path)

    conn = sqlite3.connect(snap_path)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(articles)").fetchall()]
    assert "body" not in cols
    assert "snippet" in cols
    snip = conn.execute("SELECT snippet FROM articles").fetchone()[0]
    assert len(snip) <= MAX_SNIPPET_LEN
    conn.close()

    dash_engine = get_dashboard_engine(f"sqlite:///{snap_path}")
    metrics = load_overview_metrics(dash_engine)
    assert metrics["articles"] == 1
    assert metrics["top_spike"] is not None
    assert load_topic_portal_matrix(dash_engine)
    assert load_topics(dash_engine)
    assert load_entities(dash_engine)
    assert load_alerts(dash_engine)
    assert load_scraper_health(dash_engine)
    res = search_articles(dash_engine, "Inflasi")
    assert len(res) == 1
