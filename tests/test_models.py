"""Tests for the SQLAlchemy schema and Alembic migrations."""

from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from alembic import command
from pipeline.models import Article, Base, Source

REPO_ROOT = Path(__file__).parents[1]


def test_create_tables_on_test_database(tmp_path: Path) -> None:
    """create_all builds every table and enforces unique url/content hashes."""
    database_url = f"sqlite+pysqlite:///{tmp_path / 'test.db'}"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)

    inspector = inspect(engine)
    assert {"sources", "articles", "crawl_runs"} <= set(
        inspector.get_table_names()
    )
    article_uniques = [
        constraint["column_names"]
        for constraint in inspector.get_unique_constraints("articles")
    ]
    assert ["content_hash"] in article_uniques
    assert ["canonical_url"] in article_uniques

    article_indexes = [
        idx["column_names"] for idx in inspector.get_indexes("articles")
    ]
    assert ["published_at"] in article_indexes

    session = sessionmaker(bind=engine)()
    try:
        source = Source(
            name="Example",
            base_url="https://example.com",
            config_path="spiders/configs/example.yaml",
            is_active=True,
        )
        session.add(source)
        session.flush()
        session.add(
            Article(
                source_id=source.id,
                url="https://example.com/a",
                canonical_url="https://example.com/a",
                author="Reporter",
                raw_html_ref="data/raw/example/a.html",
                content_hash="hash-1",
            )
        )
        session.commit()

        session.add(
            Article(
                source_id=source.id,
                url="https://example.com/b",
                canonical_url="https://example.com/b",
                content_hash="hash-1",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        session.add(
            Article(
                source_id=source.id,
                url="https://example.com/a?dup=1",
                canonical_url="https://example.com/a",
                content_hash="hash-2",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    finally:
        session.close()


def test_alembic_upgrade_head_smoke(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Alembic migration 0001 creates the Phase 1 schema cleanly."""
    db_path = tmp_path / "alembic_smoke.db"
    db_url = f"sqlite+pysqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    alembic_cfg = Config(str(REPO_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(alembic_cfg, "head")

    engine = create_engine(db_url)
    inspector = inspect(engine)
    assert {"sources", "articles", "crawl_runs"} <= set(
        inspector.get_table_names()
    )
    source_cols = {col["name"] for col in inspector.get_columns("sources")}
    assert {"is_active", "config_path"} <= source_cols

    article_cols = {col["name"] for col in inspector.get_columns("articles")}
    assert {"author", "raw_html_ref", "language"} <= article_cols

    run_cols = {col["name"] for col in inspector.get_columns("crawl_runs")}
    assert {
        "pages_attempted",
        "pages_ok",
        "pages_failed",
        "selector_failures",
        "avg_latency_ms",
        "error_summary",
    } <= run_cols
