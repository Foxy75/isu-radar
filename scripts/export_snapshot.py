"""Export a public-safe SQLite snapshot without full Article.body text."""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.engine import Engine

from pipeline.db import get_engine, get_session_factory
from pipeline.models import (
    Alert,
    Article,
    ArticleEntity,
    ArticleTopic,
    CrawlRun,
    Entity,
    Source,
    Topic,
)

MAX_SNIPPET_LEN = 240


def _snippet(body: str) -> str:
    clean = " ".join((body or "").split())
    return clean[:MAX_SNIPPET_LEN]


def export_snapshot(source_engine: Engine, output_path: Path) -> Path:
    """Write a public-safe SQLite snapshot with FTS5 and stripped article bodies."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()

    SessionLocal = get_session_factory(source_engine)
    conn = sqlite3.connect(output_path)
    try:
        conn.executescript(
            """
            CREATE TABLE sources (id INTEGER PRIMARY KEY, name TEXT, base_url TEXT);
            CREATE TABLE articles (
                id INTEGER PRIMARY KEY, source_id INTEGER, url TEXT,
                title TEXT, snippet TEXT, published_at TEXT
            );
            CREATE VIRTUAL TABLE articles_fts USING fts5(title, snippet);
            CREATE TABLE entities (id INTEGER PRIMARY KEY, canonical_name TEXT, type TEXT);
            CREATE TABLE article_entities (article_id INTEGER, entity_id INTEGER, count INTEGER);
            CREATE TABLE topics (
                id INTEGER PRIMARY KEY, label TEXT, keywords TEXT,
                created_for_date TEXT, article_count INTEGER
            );
            CREATE TABLE article_topics (article_id INTEGER, topic_id INTEGER, probability REAL);
            CREATE TABLE alerts (
                id INTEGER PRIMARY KEY, kind TEXT, subject_type TEXT, subject_id INTEGER,
                detected_at TEXT, magnitude REAL, baseline REAL,
                details_json TEXT, notified_at TEXT
            );
            CREATE TABLE crawl_runs (
                id INTEGER PRIMARY KEY, source_id INTEGER, status TEXT, started_at TEXT,
                pages_attempted INTEGER, pages_ok INTEGER, pages_failed INTEGER,
                selector_failures INTEGER, avg_latency_ms REAL
            );
            """
        )
        with SessionLocal() as db:
            for s in db.scalars(select(Source)):
                conn.execute(
                    "INSERT INTO sources (id, name, base_url) VALUES (?, ?, ?)",
                    (s.id, s.name, s.base_url),
                )
            for a in db.scalars(select(Article)):
                snip = _snippet(a.body)
                pub = a.published_at.isoformat() if a.published_at else None
                conn.execute(
                    "INSERT INTO articles (id, source_id, url, title, snippet, published_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (a.id, a.source_id, a.url, a.title, snip, pub),
                )
                conn.execute(
                    "INSERT INTO articles_fts (rowid, title, snippet) VALUES (?, ?, ?)",
                    (a.id, a.title, snip),
                )
            for e in db.scalars(select(Entity)):
                conn.execute(
                    "INSERT INTO entities (id, canonical_name, type) VALUES (?, ?, ?)",
                    (e.id, e.canonical_name, e.type),
                )
            for ae in db.scalars(select(ArticleEntity)):
                conn.execute(
                    "INSERT INTO article_entities (article_id, entity_id, count) VALUES (?, ?, ?)",
                    (ae.article_id, ae.entity_id, ae.count),
                )
            for t in db.scalars(select(Topic)):
                conn.execute(
                    "INSERT INTO topics (id, label, keywords, created_for_date, article_count) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (t.id, t.label, json.dumps(t.keywords), t.created_for_date.isoformat(), t.article_count),
                )
            for at in db.scalars(select(ArticleTopic)):
                conn.execute(
                    "INSERT INTO article_topics (article_id, topic_id, probability) VALUES (?, ?, ?)",
                    (at.article_id, at.topic_id, at.probability),
                )
            for al in db.scalars(select(Alert)):
                conn.execute(
                    "INSERT INTO alerts (id, kind, subject_type, subject_id, detected_at, "
                    "magnitude, baseline, details_json, notified_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        al.id, al.kind, al.subject_type, al.subject_id,
                        al.detected_at.isoformat(), al.magnitude, al.baseline,
                        json.dumps(al.details_json),
                        al.notified_at.isoformat() if al.notified_at else None,
                    ),
                )
            for cr in db.scalars(select(CrawlRun)):
                conn.execute(
                    "INSERT INTO crawl_runs (id, source_id, status, started_at, pages_attempted, "
                    "pages_ok, pages_failed, selector_failures, avg_latency_ms) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        cr.id, cr.source_id, cr.status, cr.started_at.isoformat(),
                        cr.pages_attempted, cr.pages_ok, cr.pages_failed,
                        cr.selector_failures, cr.avg_latency_ms,
                    ),
                )
        conn.commit()
    finally:
        conn.close()
    return output_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export public-safe SQLite snapshot.")
    parser.add_argument("--output", type=Path, default=Path("data/demo_snapshot.db"))
    args = parser.parse_args(argv)
    export_snapshot(get_engine(), args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
