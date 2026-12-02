"""Tests for the SQLAlchemy schema."""

from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from pipeline.models import Article, Base, Source


def test_create_tables_on_test_database(tmp_path: Path) -> None:
    """create_all builds every table and enforces unique content hashes."""
    database_url = f"sqlite+pysqlite:///{tmp_path / 'test.db'}"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)

    inspector = inspect(engine)
    assert {"sources", "articles", "crawl_runs"} <= set(
        inspector.get_table_names()
    )
    article_uniques = inspector.get_unique_constraints("articles")
    assert ["content_hash"] in [
        constraint["column_names"] for constraint in article_uniques
    ]

    session = sessionmaker(bind=engine)()
    try:
        source = Source(name="Example", base_url="https://example.com")
        session.add(source)
        session.flush()
        session.add(
            Article(
                source_id=source.id,
                url="https://example.com/a",
                content_hash="hash-1",
            )
        )
        session.commit()

        session.add(
            Article(
                source_id=source.id,
                url="https://example.com/b",
                content_hash="hash-1",
            )
        )
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
        else:
            raise AssertionError("duplicate content_hash was accepted")
    finally:
        session.close()
