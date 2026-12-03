"""Tests for the SQLAlchemy schema and Alembic migrations."""

from datetime import date
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from alembic import command
from pipeline.models import (
    Alert,
    Article,
    ArticleEmbedding,
    ArticleEntity,
    ArticleSentiment,
    ArticleTopic,
    Base,
    Entity,
    EntityAlias,
    Source,
    Topic,
)

REPO_ROOT = Path(__file__).parents[1]

PHASE1_TABLES = {"sources", "articles", "crawl_runs"}
PHASE2_3_TABLES = {
    "entities",
    "entity_aliases",
    "article_entities",
    "article_sentiment",
    "article_embeddings",
    "topics",
    "article_topics",
    "alerts",
}


def test_create_tables_on_test_database(tmp_path: Path) -> None:
    """create_all builds Phase 1-3 tables and enforces uniqueness constraints."""
    database_url = f"sqlite+pysqlite:///{tmp_path / 'test.db'}"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)

    inspector = inspect(engine)
    assert (PHASE1_TABLES | PHASE2_3_TABLES) <= set(inspector.get_table_names())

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
    assert ["search_vector"] in article_indexes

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
        article = Article(
            source_id=source.id,
            url="https://example.com/a",
            canonical_url="https://example.com/a",
            author="Reporter",
            raw_html_ref="data/raw/example/a.html",
            content_hash="hash-1",
        )
        session.add(article)
        session.flush()

        entity = Entity(canonical_name="Bank Indonesia", type="ORG")
        session.add(entity)
        session.flush()
        session.add(EntityAlias(entity_id=entity.id, alias="BI"))
        session.add(
            ArticleEntity(
                article_id=article.id,
                entity_id=entity.id,
                mention_text="BI",
                count=2,
                model_name="cahya/bert-base-indonesian-NER",
                model_version="int8-v1",
            )
        )
        session.add(
            ArticleSentiment(
                article_id=article.id,
                label="neutral",
                score=0.88,
                model_name="indolem/indobert-base-uncased",
                model_version="int8-v1",
            )
        )
        session.add(
            ArticleEmbedding(
                article_id=article.id,
                vector=[0.01] * 384,
                model_name="paraphrase-multilingual-MiniLM-L12-v2",
                model_version="int8-v1",
            )
        )
        topic = Topic(
            label="Suku Bunga BI",
            keywords=["suku bunga", "bi", "inflasi"],
            created_for_date=date(2026, 12, 3),
            article_count=1,
        )
        session.add(topic)
        session.flush()
        session.add(
            ArticleTopic(article_id=article.id, topic_id=topic.id, probability=0.92)
        )
        session.add(
            Alert(
                kind="spike",
                subject_type="topic",
                subject_id=topic.id,
                magnitude=4.2,
                baseline=1.1,
                details_json={"count": 5},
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

        session.add(
            ArticleSentiment(
                article_id=article.id,
                label="positive",
                score=0.9,
                model_name="m",
                model_version="v1",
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
    """Alembic migrations 0001-0002 upgrade, downgrade, and re-upgrade cleanly."""
    db_path = tmp_path / "alembic_smoke.db"
    db_url = f"sqlite+pysqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    alembic_cfg = Config(str(REPO_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(alembic_cfg, "head")

    engine = create_engine(db_url)
    inspector = inspect(engine)
    assert (PHASE1_TABLES | PHASE2_3_TABLES) <= set(inspector.get_table_names())

    source_cols = {col["name"] for col in inspector.get_columns("sources")}
    assert {"is_active", "config_path"} <= source_cols

    article_cols = {col["name"] for col in inspector.get_columns("articles")}
    assert {"author", "raw_html_ref", "language", "search_vector"} <= article_cols

    run_cols = {col["name"] for col in inspector.get_columns("crawl_runs")}
    assert {
        "pages_attempted",
        "pages_ok",
        "pages_failed",
        "selector_failures",
        "avg_latency_ms",
        "error_summary",
    } <= run_cols

    embedding_cols = {
        col["name"] for col in inspector.get_columns("article_embeddings")
    }
    assert {"article_id", "vector", "model_name", "model_version"} <= embedding_cols

    command.downgrade(alembic_cfg, "0001_phase1_schema")
    inspector_down = inspect(engine)
    assert PHASE2_3_TABLES.isdisjoint(set(inspector_down.get_table_names()))
    assert "search_vector" not in {
        col["name"] for col in inspector_down.get_columns("articles")
    }

    command.upgrade(alembic_cfg, "head")
    assert PHASE2_3_TABLES <= set(inspect(engine).get_table_names())


def test_alembic_postgres_offline_ddl(capsys: pytest.CaptureFixture[str]) -> None:
    """Postgres migration emits pgvector, tsvector GIN, and omits HNSW."""
    alembic_cfg = Config(str(REPO_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    alembic_cfg.set_main_option(
        "sqlalchemy.url", "postgresql+psycopg://u:p@localhost:5432/db"
    )
    command.upgrade(alembic_cfg, "head", sql=True)
    ddl = capsys.readouterr().out.lower()
    assert "create extension if not exists vector" in ddl
    assert "vector(384)" in ddl
    assert "tsvector" in ddl
    assert "using gin" in ddl
    assert "hnsw" not in ddl
