"""Direct PostgreSQL query layer for the IsuRadar local dashboard."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.engine import Engine

from pipeline.db import get_engine

MAX_SNIPPET_LEN = 240


def get_dashboard_engine(database_url: str | None = None) -> Engine:
    """Return a SQLAlchemy engine pointing directly to PostgreSQL."""
    return get_engine(database_url)


def _parse_json(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return default
    return value


def _snippet(body: str | None) -> str:
    clean = " ".join((body or "").split())
    if len(clean) <= MAX_SNIPPET_LEN:
        return clean
    return clean[: MAX_SNIPPET_LEN - 3].rstrip() + "..."


def _article_filters(
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    sources: Sequence[str] | None = None,
    article_alias: str = "a",
    source_alias: str = "s",
) -> tuple[list[str], dict[str, Any], list[Any]]:
    clauses: list[str] = []
    params: dict[str, Any] = {}
    expanding: list[Any] = []
    if start_date is not None:
        clauses.append(f"{article_alias}.published_at >= :start_dt")
        params["start_dt"] = datetime(start_date.year, start_date.month, start_date.day, tzinfo=UTC)
    if end_date is not None:
        clauses.append(f"{article_alias}.published_at < :end_dt")
        end_next = end_date + timedelta(days=1)
        params["end_dt"] = datetime(end_next.year, end_next.month, end_next.day, tzinfo=UTC)
    if sources is not None:
        if sources:
            clauses.append(f"{source_alias}.name IN :sources")
            params["sources"] = list(sources)
            expanding.append(bindparam("sources", expanding=True))
        else:
            clauses.append("1 = 0")
    return clauses, params, expanding


def _execute_rows(
    engine: Engine,
    sql: str,
    params: dict[str, Any] | None = None,
    expanding: Sequence[Any] = (),
) -> list[dict[str, Any]]:
    stmt = text(sql)
    for bp in expanding:
        stmt = stmt.bindparams(bp)
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(stmt, params or {}).mappings().all()]


def load_sources(engine: Engine) -> list[str]:
    rows = _execute_rows(engine, "SELECT name FROM sources WHERE is_active = TRUE ORDER BY name")
    return [str(r["name"]) for r in rows]


def load_unread_alert_count(engine: Engine) -> int:
    with engine.connect() as conn:
        val = conn.execute(text("SELECT COUNT(*) FROM alerts WHERE notified_at IS NULL")).scalar()
    return int(val or 0)


def load_unread_alerts(engine: Engine, *, limit: int = 10) -> list[dict[str, Any]]:
    rows = _execute_rows(
        engine,
        """
        SELECT id, kind, subject_type, subject_id, detected_at, magnitude, baseline, details_json
        FROM alerts
        WHERE notified_at IS NULL
        ORDER BY detected_at DESC, magnitude DESC
        LIMIT :limit
        """,
        {"limit": limit},
    )
    for row in rows:
        row["details_json"] = _parse_json(row.get("details_json"), {})
    return rows


def acknowledge_alert(engine: Engine, alert_id: int) -> bool:
    now = datetime.now(UTC)
    with engine.begin() as conn:
        res = conn.execute(
            text("UPDATE alerts SET notified_at = :now WHERE id = :id AND notified_at IS NULL"),
            {"now": now, "id": alert_id},
        )
        return (res.rowcount or 0) > 0


def acknowledge_all_alerts(engine: Engine) -> int:
    now = datetime.now(UTC)
    with engine.begin() as conn:
        res = conn.execute(
            text("UPDATE alerts SET notified_at = :now WHERE notified_at IS NULL"),
            {"now": now},
        )
        return int(res.rowcount or 0)


def load_overview_metrics(
    engine: Engine,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    sources: Sequence[str] | None = None,
) -> dict[str, Any]:
    clauses, params, expanding = _article_filters(
        start_date=start_date, end_date=end_date, sources=sources
    )
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    art_sql = f"""
        SELECT COUNT(*)
        FROM articles a
        JOIN sources s ON s.id = a.source_id
        {where_sql}
    """
    stmt = text(art_sql)
    for bp in expanding:
        stmt = stmt.bindparams(bp)
    with engine.connect() as conn:
        articles = conn.execute(stmt, params).scalar() or 0
        active_sources = conn.execute(
            text("SELECT COUNT(*) FROM sources WHERE is_active = TRUE")
        ).scalar() or 0
        topic_clauses: list[str] = []
        topic_params: dict[str, Any] = {}
        if start_date is not None:
            topic_clauses.append("created_for_date >= :t_start")
            topic_params["t_start"] = start_date
        if end_date is not None:
            topic_clauses.append("created_for_date <= :t_end")
            topic_params["t_end"] = end_date
        topic_where = f"WHERE {' AND '.join(topic_clauses)}" if topic_clauses else ""
        topics = conn.execute(
            text(f"SELECT COUNT(*) FROM topics {topic_where}"), topic_params
        ).scalar() or 0
        alerts = conn.execute(text("SELECT COUNT(*) FROM alerts")).scalar() or 0
        unread_alerts = conn.execute(
            text("SELECT COUNT(*) FROM alerts WHERE notified_at IS NULL")
        ).scalar() or 0
        top_spike_row = conn.execute(
            text(
                "SELECT id, subject_type, subject_id, magnitude, baseline, details_json, detected_at, notified_at "
                "FROM alerts ORDER BY (notified_at IS NULL) DESC, detected_at DESC, magnitude DESC LIMIT 1"
            )
        ).mappings().first()

    top_spike = dict(top_spike_row) if top_spike_row else None
    if top_spike is not None:
        top_spike["details_json"] = _parse_json(top_spike.get("details_json"), {})

    return {
        "articles": int(articles),
        "active_sources": int(active_sources),
        "topics": int(topics),
        "alerts": int(alerts),
        "unread_alerts": int(unread_alerts),
        "top_spike": top_spike,
    }


def load_daily_volume(
    engine: Engine,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    sources: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    clauses, params, expanding = _article_filters(
        start_date=start_date, end_date=end_date, sources=sources
    )
    clauses.append("a.published_at IS NOT NULL")
    where_sql = f"WHERE {' AND '.join(clauses)}"
    sql = f"""
        SELECT DATE(a.published_at) AS day, s.name AS portal, COUNT(*) AS articles
        FROM articles a
        JOIN sources s ON s.id = a.source_id
        {where_sql}
        GROUP BY DATE(a.published_at), s.name
        ORDER BY day ASC, s.name ASC
    """
    return _execute_rows(engine, sql, params, expanding)


def load_sentiment_breakdown(
    engine: Engine,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    sources: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    clauses, params, expanding = _article_filters(
        start_date=start_date, end_date=end_date, sources=sources
    )
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT st.label AS label, COUNT(*) AS count
        FROM article_sentiment st
        JOIN articles a ON a.id = st.article_id
        JOIN sources s ON s.id = a.source_id
        {where_sql}
        GROUP BY st.label
        ORDER BY count DESC
    """
    return _execute_rows(engine, sql, params, expanding)


def load_topic_portal_matrix(
    engine: Engine,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    sources: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    clauses, params, expanding = _article_filters(
        start_date=start_date, end_date=end_date, sources=sources
    )
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT t.label AS topic, s.name AS portal, COUNT(*) AS articles
        FROM article_topics at
        JOIN topics t ON t.id = at.topic_id
        JOIN articles a ON a.id = at.article_id
        JOIN sources s ON s.id = a.source_id
        {where_sql}
        GROUP BY t.label, s.name
        ORDER BY articles DESC
    """
    return _execute_rows(engine, sql, params, expanding)


def load_topics(
    engine: Engine,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: dict[str, Any] = {"limit": limit}
    if start_date is not None:
        clauses.append("created_for_date >= :start_date")
        params["start_date"] = start_date
    if end_date is not None:
        clauses.append("created_for_date <= :end_date")
        params["end_date"] = end_date
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT id, label, keywords, created_for_date, article_count
        FROM topics
        {where_sql}
        ORDER BY created_for_date DESC, article_count DESC
        LIMIT :limit
    """
    rows = _execute_rows(engine, sql, params)
    for row in rows:
        row["keywords"] = _parse_json(row.get("keywords"), [])
    return rows


def load_topic_detail(
    engine: Engine,
    topic_id: int,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    sources: Sequence[str] | None = None,
) -> dict[str, Any]:
    topic_rows = _execute_rows(
        engine,
        "SELECT id, label, keywords, created_for_date, article_count FROM topics WHERE id = :tid",
        {"tid": topic_id},
    )
    if not topic_rows:
        return {"topic": None, "timeline": [], "sentiment": [], "entities": [], "articles": []}
    topic = topic_rows[0]
    topic["keywords"] = _parse_json(topic.get("keywords"), [])

    clauses, params, expanding = _article_filters(
        start_date=start_date, end_date=end_date, sources=sources
    )
    clauses.append("at.topic_id = :tid")
    params["tid"] = topic_id
    where_sql = f"WHERE {' AND '.join(clauses)}"

    timeline = _execute_rows(
        engine,
        f"""
        SELECT DATE(a.published_at) AS day, COUNT(*) AS articles
        FROM article_topics at
        JOIN articles a ON a.id = at.article_id
        JOIN sources s ON s.id = a.source_id
        {where_sql} AND a.published_at IS NOT NULL
        GROUP BY DATE(a.published_at)
        ORDER BY day ASC
        """,
        params,
        expanding,
    )
    sentiment = _execute_rows(
        engine,
        f"""
        SELECT st.label AS label, COUNT(*) AS count
        FROM article_topics at
        JOIN articles a ON a.id = at.article_id
        JOIN sources s ON s.id = a.source_id
        JOIN article_sentiment st ON st.article_id = a.id
        {where_sql}
        GROUP BY st.label
        ORDER BY count DESC
        """,
        params,
        expanding,
    )
    entities = _execute_rows(
        engine,
        f"""
        SELECT e.canonical_name, e.type, SUM(ae.count) AS mentions
        FROM article_topics at
        JOIN articles a ON a.id = at.article_id
        JOIN sources s ON s.id = a.source_id
        JOIN article_entities ae ON ae.article_id = a.id
        JOIN entities e ON e.id = ae.entity_id
        {where_sql}
        GROUP BY e.id, e.canonical_name, e.type
        ORDER BY mentions DESC
        LIMIT 12
        """,
        params,
        expanding,
    )
    articles = _execute_rows(
        engine,
        f"""
        SELECT a.id, a.title, a.url, a.published_at, s.name AS portal,
               a.body, at.probability, st.label AS sentiment_label
        FROM article_topics at
        JOIN articles a ON a.id = at.article_id
        JOIN sources s ON s.id = a.source_id
        LEFT JOIN article_sentiment st ON st.article_id = a.id
        {where_sql}
        ORDER BY at.probability DESC, a.published_at DESC
        LIMIT 20
        """,
        params,
        expanding,
    )
    for art in articles:
        art["snippet"] = _snippet(art.pop("body", None))

    return {
        "topic": topic,
        "timeline": timeline,
        "sentiment": sentiment,
        "entities": entities,
        "articles": articles,
    }


def load_topic_bodies(
    engine: Engine,
    topic_id: int,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    sources: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Return every article in a topic with full body for Word Explorer."""
    clauses, params, expanding = _article_filters(
        start_date=start_date, end_date=end_date, sources=sources
    )
    clauses.append("at.topic_id = :tid")
    params["tid"] = topic_id
    where_sql = f"WHERE {' AND '.join(clauses)}"
    sql = f"""
        SELECT a.id, a.title, a.url, a.body, a.published_at,
               s.name AS portal, st.label AS sentiment_label, at.probability
        FROM article_topics at
        JOIN articles a ON a.id = at.article_id
        JOIN sources s ON s.id = a.source_id
        LEFT JOIN article_sentiment st ON st.article_id = a.id
        {where_sql}
        ORDER BY at.probability DESC, a.published_at DESC
    """
    return _execute_rows(engine, sql, params, expanding)


def load_entities(
    engine: Engine,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    sources: Sequence[str] | None = None,
    entity_type: str | None = None,
    search: str | None = None,
    limit: int = 40,
) -> list[dict[str, Any]]:
    clauses, params, expanding = _article_filters(
        start_date=start_date, end_date=end_date, sources=sources
    )
    if entity_type and entity_type != "All":
        clauses.append("e.type = :etype")
        params["etype"] = entity_type
    if search and search.strip():
        clauses.append("LOWER(e.canonical_name) LIKE :esearch")
        params["esearch"] = f"%{search.strip().lower()}%"
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params["limit"] = limit
    sql = f"""
        SELECT e.id, e.canonical_name, e.type, SUM(ae.count) AS mentions,
               COUNT(DISTINCT ae.article_id) AS article_count
        FROM article_entities ae
        JOIN entities e ON e.id = ae.entity_id
        JOIN articles a ON a.id = ae.article_id
        JOIN sources s ON s.id = a.source_id
        {where_sql}
        GROUP BY e.id, e.canonical_name, e.type
        ORDER BY mentions DESC
        LIMIT :limit
    """
    return _execute_rows(engine, sql, params, expanding)


def load_entity_detail(
    engine: Engine,
    entity_id: int,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    sources: Sequence[str] | None = None,
) -> dict[str, Any]:
    ent_rows = _execute_rows(
        engine,
        "SELECT id, canonical_name, type FROM entities WHERE id = :eid",
        {"eid": entity_id},
    )
    if not ent_rows:
        return {"entity": None, "timeline": [], "sentiment": [], "co_mentions": [], "articles": []}
    entity = ent_rows[0]

    clauses, params, expanding = _article_filters(
        start_date=start_date, end_date=end_date, sources=sources
    )
    clauses.append("ae.entity_id = :eid")
    params["eid"] = entity_id
    where_sql = f"WHERE {' AND '.join(clauses)}"

    timeline = _execute_rows(
        engine,
        f"""
        SELECT DATE(a.published_at) AS day, SUM(ae.count) AS mentions
        FROM article_entities ae
        JOIN articles a ON a.id = ae.article_id
        JOIN sources s ON s.id = a.source_id
        {where_sql} AND a.published_at IS NOT NULL
        GROUP BY DATE(a.published_at)
        ORDER BY day ASC
        """,
        params,
        expanding,
    )
    sentiment = _execute_rows(
        engine,
        f"""
        SELECT st.label AS label, COUNT(DISTINCT a.id) AS count
        FROM article_entities ae
        JOIN articles a ON a.id = ae.article_id
        JOIN sources s ON s.id = a.source_id
        JOIN article_sentiment st ON st.article_id = a.id
        {where_sql}
        GROUP BY st.label
        ORDER BY count DESC
        """,
        params,
        expanding,
    )
    co_mentions = _execute_rows(
        engine,
        f"""
        SELECT e2.canonical_name, e2.type, COUNT(DISTINCT ae2.article_id) AS shared_articles
        FROM article_entities ae
        JOIN articles a ON a.id = ae.article_id
        JOIN sources s ON s.id = a.source_id
        JOIN article_entities ae2 ON ae2.article_id = ae.article_id AND ae2.entity_id != ae.entity_id
        JOIN entities e2 ON e2.id = ae2.entity_id
        {where_sql}
        GROUP BY e2.id, e2.canonical_name, e2.type
        ORDER BY shared_articles DESC
        LIMIT 12
        """,
        params,
        expanding,
    )
    articles = _execute_rows(
        engine,
        f"""
        SELECT DISTINCT a.id, a.title, a.url, a.published_at, s.name AS portal,
               a.body, st.label AS sentiment_label
        FROM article_entities ae
        JOIN articles a ON a.id = ae.article_id
        JOIN sources s ON s.id = a.source_id
        LEFT JOIN article_sentiment st ON st.article_id = a.id
        {where_sql}
        ORDER BY a.published_at DESC
        LIMIT 20
        """,
        params,
        expanding,
    )
    for art in articles:
        art["snippet"] = _snippet(art.pop("body", None))

    return {
        "entity": entity,
        "timeline": timeline,
        "sentiment": sentiment,
        "co_mentions": co_mentions,
        "articles": articles,
    }


def load_alerts(
    engine: Engine,
    *,
    status: str = "all",
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: dict[str, Any] = {"limit": limit}
    if status == "unread":
        clauses.append("notified_at IS NULL")
    elif status == "acknowledged":
        clauses.append("notified_at IS NOT NULL")
    if start_date is not None:
        clauses.append("detected_at >= :a_start")
        params["a_start"] = datetime(start_date.year, start_date.month, start_date.day, tzinfo=UTC)
    if end_date is not None:
        clauses.append("detected_at < :a_end")
        end_next = end_date + timedelta(days=1)
        params["a_end"] = datetime(end_next.year, end_next.month, end_next.day, tzinfo=UTC)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT id, kind, subject_type, subject_id, detected_at, magnitude,
               baseline, details_json, notified_at
        FROM alerts
        {where_sql}
        ORDER BY (notified_at IS NULL) DESC, detected_at DESC, magnitude DESC
        LIMIT :limit
    """
    rows = _execute_rows(engine, sql, params)
    for row in rows:
        row["details_json"] = _parse_json(row.get("details_json"), {})
    return rows


def load_scraper_health(
    engine: Engine,
    *,
    sources: Sequence[str] | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: dict[str, Any] = {"limit": limit}
    expanding: list[Any] = []
    if sources is not None:
        if sources:
            clauses.append("s.name IN :sources")
            params["sources"] = list(sources)
            expanding.append(bindparam("sources", expanding=True))
        else:
            clauses.append("1 = 0")
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT cr.id, s.name AS portal, cr.status, cr.started_at, cr.finished_at,
               cr.pages_attempted, cr.pages_ok, cr.pages_failed,
               cr.selector_failures, cr.avg_latency_ms, cr.error_summary
        FROM crawl_runs cr
        JOIN sources s ON s.id = cr.source_id
        {where_sql}
        ORDER BY cr.started_at DESC
        LIMIT :limit
    """
    return _execute_rows(engine, sql, params, expanding)


def load_source_health_summary(
    engine: Engine,
    *,
    sources: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: dict[str, Any] = {}
    expanding: list[Any] = []
    if sources is not None:
        if sources:
            clauses.append("s.name IN :sources")
            params["sources"] = list(sources)
            expanding.append(bindparam("sources", expanding=True))
        else:
            clauses.append("1 = 0")
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT s.name AS portal,
               COUNT(cr.id) AS total_runs,
               COALESCE(SUM(cr.pages_attempted), 0) AS pages_attempted,
               COALESCE(SUM(cr.pages_ok), 0) AS pages_ok,
               COALESCE(SUM(cr.pages_failed), 0) AS pages_failed,
               COALESCE(SUM(cr.selector_failures), 0) AS selector_failures,
               AVG(cr.avg_latency_ms) AS avg_latency_ms
        FROM sources s
        LEFT JOIN crawl_runs cr ON cr.source_id = s.id
        {where_sql}
        GROUP BY s.id, s.name
        ORDER BY s.name ASC
    """
    return _execute_rows(engine, sql, params, expanding)


def search_articles(
    engine: Engine,
    query_text: str,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    sources: Sequence[str] | None = None,
    sentiment: str | None = None,
    limit: int = 30,
) -> list[dict[str, Any]]:
    """Run PostgreSQL full-text search over articles.search_vector (GIN indexed)."""
    q = query_text.strip()
    if not q:
        return []
    clauses, params, expanding = _article_filters(
        start_date=start_date, end_date=end_date, sources=sources
    )
    clauses.append("a.search_vector @@ plainto_tsquery('simple', :q)")
    params["q"] = q
    params["limit"] = limit
    if sentiment and sentiment != "All":
        clauses.append("st.label = :sentiment")
        params["sentiment"] = sentiment
    where_sql = f"WHERE {' AND '.join(clauses)}"
    sql = f"""
        SELECT a.id, a.title, a.url, a.published_at, s.name AS portal,
               LEFT(a.body, 240) AS snippet, st.label AS sentiment_label
        FROM articles a
        JOIN sources s ON s.id = a.source_id
        LEFT JOIN article_sentiment st ON st.article_id = a.id
        {where_sql}
        ORDER BY a.published_at DESC
        LIMIT :limit
    """
    return _execute_rows(engine, sql, params, expanding)


def load_recent_articles(
    engine: Engine,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    sources: Sequence[str] | None = None,
    sentiment: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Return latest indexed articles (used when the search box is empty)."""
    clauses, params, expanding = _article_filters(
        start_date=start_date, end_date=end_date, sources=sources
    )
    params["limit"] = limit
    if sentiment and sentiment != "All":
        clauses.append("st.label = :sentiment")
        params["sentiment"] = sentiment
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT a.id, a.title, a.url, a.published_at, s.name AS portal,
               a.body, st.label AS sentiment_label
        FROM articles a
        JOIN sources s ON s.id = a.source_id
        LEFT JOIN article_sentiment st ON st.article_id = a.id
        {where_sql}
        ORDER BY a.published_at DESC
        LIMIT :limit
    """
    rows = _execute_rows(engine, sql, params, expanding)
    for row in rows:
        row["snippet"] = _snippet(row.pop("body", None))
    return rows


def load_article_detail(engine: Engine, article_id: int) -> dict[str, Any] | None:
    """Return article snippet metadata and entities for a detail expander."""
    sql = """
        SELECT a.id, a.title, a.url, a.canonical_url, a.author, a.published_at,
               a.body, s.name AS portal, st.label AS sentiment_label,
               st.score AS sentiment_score
        FROM articles a
        JOIN sources s ON s.id = a.source_id
        LEFT JOIN article_sentiment st ON st.article_id = a.id
        WHERE a.id = :article_id
    """
    rows = _execute_rows(engine, sql, {"article_id": article_id})
    if not rows:
        return None
    detail = rows[0]
    detail["snippet"] = _snippet(detail.pop("body", None))
    entity_sql = """
        SELECT e.canonical_name, e.type, ae.mention_text, ae.count
        FROM article_entities ae
        JOIN entities e ON e.id = ae.entity_id
        WHERE ae.article_id = :article_id
        ORDER BY ae.count DESC, e.canonical_name ASC
    """
    detail["entities"] = _execute_rows(engine, entity_sql, {"article_id": article_id})
    return detail
