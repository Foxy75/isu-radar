"""Tests for article persistence and crawl-run tracking."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from pipeline.crawl import run_portal
from pipeline.models import Article, Base, CrawlRun, Source
from pipeline.persist import (
    get_or_create_source,
    persist_articles,
    start_crawl_run,
)
from spiders.config import load_config

CONFIG_DIR = Path(__file__).parents[1] / "spiders" / "configs"


@pytest.fixture
def session_factory(tmp_path: Path) -> sessionmaker[Session]:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'pipeline.db'}")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)


def _item(url: str, body: str = "Isi berita.") -> dict[str, str]:
    return {
        "url": url,
        "canonical_url": url,
        "title": "Judul berita",
        "body": body,
        "published_at": "2026-11-30T19:00:00+07:00",
        "scraped_at": "2026-11-30T12:00:00+00:00",
    }


def test_persist_articles_deduplicates(
    session_factory: sessionmaker[Session],
) -> None:
    """Duplicate canonical URLs insert one article and count one new row."""
    config = load_config(CONFIG_DIR / "kompas.yaml")
    with session_factory() as session:
        source = get_or_create_source(session, config)
        start_crawl_run(session, source)
        session.commit()

        first = persist_articles(
            session,
            source,
            [
                _item("https://www.kompas.com/tren/read/2026/11/30/1/story"),
                _item("https://www.kompas.com/tren/read/2026/11/30/1/story"),
            ],
        )
        session.commit()

        second = persist_articles(
            session,
            source,
            [_item("https://www.kompas.com/tren/read/2026/11/30/1/story")],
        )
        session.commit()

        total = session.scalar(select(func.count()).select_from(Article))

    assert first.found == 2
    assert first.new == 1
    assert second.found == 1
    assert second.new == 0
    assert total == 1


def test_run_portal_records_success(
    session_factory: sessionmaker[Session],
) -> None:
    """A successful run stores items and closes the crawl run."""
    config = load_config(CONFIG_DIR / "kompas.yaml")
    stats = SimpleNamespace(
        requests_count=4,
        failed_requests_count=0,
        robots_disallowed_count=0,
    )
    item = _item("https://www.kompas.com/tren/read/2026/11/30/1/story")

    class FakeSpider:
        def start(self):
            return SimpleNamespace(items=[item], stats=stats)

    outcome = run_portal(
        config, session_factory, spider_factory=lambda config: FakeSpider()
    )

    with session_factory() as session:
        run = session.scalar(select(CrawlRun))
        source = session.scalar(select(Source))
        total = session.scalar(select(func.count()).select_from(Article))

    assert outcome.items_found == 1
    assert outcome.items_new == 1
    assert outcome.requests == 4
    assert source is not None
    assert source.name == "kompas"
    assert total == 1
    assert run is not None
    assert run.status == "success"
    assert run.articles_found == 1
    assert run.articles_new == 1


def test_run_portal_records_failure(
    session_factory: sessionmaker[Session],
) -> None:
    """A failing spider leaves a failed crawl run with the error text."""
    config = load_config(CONFIG_DIR / "kompas.yaml")

    class FailingSpider:
        def start(self):
            raise RuntimeError("fetch failed")

    with pytest.raises(RuntimeError, match="fetch failed"):
        run_portal(
            config,
            session_factory,
            spider_factory=lambda config: FailingSpider(),
        )

    with session_factory() as session:
        run = session.scalar(select(CrawlRun))

    assert run is not None
    assert run.status == "failed"
    assert run.error == "fetch failed"
