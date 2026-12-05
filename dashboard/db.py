"""Dual-backend (Postgres + SQLite FTS5) query layer for Newsroom Radar."""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine

DEFAULT_SNAPSHOT_PATH = "data/demo_snapshot.db"


def get_dashboard_engine(database_url: str | None = None) -> Engine:
    url = database_url or os.getenv("DATABASE_URL")
    if not url:
        url = f"sqlite:///{DEFAULT_SNAPSHOT_PATH}"
    return create_engine(url, future=True)


def is_sqlite(engine: Engine) -> bool:
    return engine.dialect.name == "sqlite"


def has_table(engine: Engine, table_name: str) -> bool:
    return inspect(engine).has_table(table_name)


def load_overview_metrics(engine: Engine) -> dict[str, Any]:
    with engine.connect() as conn:
        articles = conn.execute(text("SELECT COUNT(*) FROM articles")).scalar() or 0
        topics = conn.execute(text("SELECT COUNT(*) FROM topics")).scalar() or 0
        alerts = conn.execute(text("SELECT COUNT(*) FROM alerts")).scalar() or 0
        top_spike = conn.execute(
            text(
                "SELECT subject_type, subject_id, magnitude, baseline, details_json, detected_at "
                "FROM alerts ORDER BY detected_at DESC, magnitude DESC LIMIT 1"
            )
        ).mappings().first()
    return {
        "articles": int(articles),
        "topics": int(topics),
        "alerts": int(alerts),
        "top_spike": dict(top_spike) if top_spike else None,
    }


def load_topic_portal_matrix(engine: Engine) -> list[dict[str, Any]]:
    query = """
        SELECT t.label AS topic, s.name AS portal, COUNT(*) AS articles
        FROM article_topics at
        JOIN topics t ON t.id = at.topic_id
        JOIN articles a ON a.id = at.article_id
        JOIN sources s ON s.id = a.source_id
        GROUP BY t.label, s.name
        ORDER BY articles DESC
    """
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(text(query)).mappings().all()]


def load_topics(engine: Engine, limit: int = 30) -> list[dict[str, Any]]:
    query = """
        SELECT id, label, keywords, created_for_date, article_count
        FROM topics ORDER BY created_for_date DESC, article_count DESC LIMIT :limit
    """
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(text(query), {"limit": limit}).mappings().all()]


def load_entities(engine: Engine, limit: int = 30) -> list[dict[str, Any]]:
    query = """
        SELECT e.canonical_name, e.type, SUM(ae.count) AS mentions
        FROM article_entities ae
        JOIN entities e ON e.id = ae.entity_id
        GROUP BY e.id, e.canonical_name, e.type
        ORDER BY mentions DESC LIMIT :limit
    """
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(text(query), {"limit": limit}).mappings().all()]


def load_alerts(engine: Engine, limit: int = 50) -> list[dict[str, Any]]:
    query = """
        SELECT id, kind, subject_type, subject_id, detected_at, magnitude, baseline, notified_at
        FROM alerts ORDER BY detected_at DESC LIMIT :limit
    """
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(text(query), {"limit": limit}).mappings().all()]


def load_scraper_health(engine: Engine) -> list[dict[str, Any]]:
    query = """
        SELECT s.name AS portal, cr.status, cr.started_at, cr.pages_attempted,
               cr.pages_ok, cr.pages_failed, cr.selector_failures, cr.avg_latency_ms
        FROM crawl_runs cr
        JOIN sources s ON s.id = cr.source_id
        ORDER BY cr.started_at DESC LIMIT 50
    """
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(text(query)).mappings().all()]


def search_articles(engine: Engine, query_text: str, limit: int = 25) -> list[dict[str, Any]]:
    q = query_text.strip()
    if not q:
        return []
    snippet_col = "a.snippet" if is_sqlite(engine) else "LEFT(a.body, 240) AS snippet"
    with engine.connect() as conn:
        if is_sqlite(engine) and has_table(engine, "articles_fts"):
            sql = f"""
                SELECT a.id, a.title, a.url, a.published_at, {snippet_col}
                FROM articles_fts f
                JOIN articles a ON a.id = f.rowid
                WHERE articles_fts MATCH :q
                ORDER BY a.published_at DESC LIMIT :limit
            """
            return [dict(r) for r in conn.execute(text(sql), {"q": q, "limit": limit}).mappings().all()]
        if not is_sqlite(engine):
            sql = f"""
                SELECT a.id, a.title, a.url, a.published_at, {snippet_col}
                FROM articles a
                WHERE a.search_vector @@ plainto_tsquery('simple', :q)
                ORDER BY a.published_at DESC LIMIT :limit
            """
            return [dict(r) for r in conn.execute(text(sql), {"q": q, "limit": limit}).mappings().all()]
        sql = f"""
            SELECT a.id, a.title, a.url, a.published_at, {snippet_col}
            FROM articles a
            WHERE a.title LIKE :like_q
            ORDER BY a.published_at DESC LIMIT :limit
        """
        return [
            dict(r)
            for r in conn.execute(text(sql), {"like_q": f"%{q}%", "limit": limit}).mappings().all()
        ]
