"""Tests for article persistence, deduplication, and crawl-run orchestration."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from pipeline.crawl import CrawlOutcome, run_all_portals, run_portal
from pipeline.models import Article, Base, CrawlRun, Source
from pipeline.persist import (
    article_content_hash,
    get_known_urls,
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


def _item(
    url: str,
    body: str = "Isi berita.",
    title: str = "Judul berita",
    canonical_url: str | None = None,
) -> dict[str, str]:
    return {
        "url": url,
        "canonical_url": canonical_url or url,
        "title": title,
        "body": body,
        "author": "Tim Redaksi",
        "published_at": "2026-11-30T12:00:00+00:00",
        "scraped_at": "2026-11-30T12:05:00+00:00",
        "raw_html_ref": "data/raw/kompas/abc.html",
        "language": "id",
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


def test_content_hash_dedups_different_urls(
    session_factory: sessionmaker[Session],
) -> None:
    """Identical normalized title+body deduplicate even across different URLs."""
    config = load_config(CONFIG_DIR / "kompas.yaml")
    item_a = _item(
        "https://www.kompas.com/tren/read/2026/11/30/1/story-a",
        title="Harga Beras Naik",
        body="Pasokan berkurang di pasar induk.",
    )
    item_b = _item(
        "https://www.kompas.com/ekonomi/read/2026/11/30/2/story-b",
        title="  harga   beras naik ",
        body="Pasokan berkurang   di pasar induk.",
    )
    assert article_content_hash(item_a) == article_content_hash(item_b)

    with session_factory() as session:
        source = get_or_create_source(session, config)
        result = persist_articles(session, source, [item_a, item_b])
        session.commit()
        total = session.scalar(select(func.count()).select_from(Article))

    assert result.found == 2
    assert result.new == 1
    assert total == 1


def test_get_known_urls(session_factory: sessionmaker[Session]) -> None:
    """get_known_urls returns stored url and canonical_url for a source."""
    kompas = load_config(CONFIG_DIR / "kompas.yaml")
    detik = load_config(CONFIG_DIR / "detik.yaml")
    with session_factory() as session:
        s_kompas = get_or_create_source(session, kompas)
        s_detik = get_or_create_source(session, detik)
        persist_articles(
            session,
            s_kompas,
            [
                _item(
                    "https://www.kompas.com/a",
                    canonical_url="https://www.kompas.com/canonical-a",
                )
            ],
        )
        persist_articles(
            session,
            s_detik,
            [_item("https://news.detik.com/d-1/b", body="Berita lain.")],
        )
        session.commit()

        kompas_urls = get_known_urls(session, s_kompas.id)
        all_urls = get_known_urls(session)

    assert kompas_urls == {
        "https://www.kompas.com/a",
        "https://www.kompas.com/canonical-a",
    }
    assert "https://news.detik.com/d-1/b" in all_urls


def test_run_portal_records_success(
    session_factory: sessionmaker[Session],
) -> None:
    """A successful run stores items and closes the crawl run."""
    config = load_config(CONFIG_DIR / "kompas.yaml")
    stats = SimpleNamespace(
        requests_count=4,
        failed_requests_count=0,
        robots_disallowed_count=0,
        custom_stats={
            "pages_attempted": 1,
            "pages_ok": 1,
            "pages_failed": 0,
            "selector_failures": 0,
            "avg_latency_ms": 12.5,
            "error_summary": None,
        },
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
        article = session.scalar(select(Article))
        total = session.scalar(select(func.count()).select_from(Article))

    assert outcome.items_found == 1
    assert outcome.items_new == 1
    assert outcome.requests == 4
    assert outcome.avg_latency_ms == 12.5
    assert source is not None
    assert source.name == "kompas"
    assert source.is_active is True
    assert source.config_path is not None
    assert article is not None
    assert article.author == "Tim Redaksi"
    assert article.raw_html_ref == "data/raw/kompas/abc.html"
    assert article.language == "id"
    assert total == 1
    assert run is not None
    assert run.status == "success"
    assert run.articles_found == 1
    assert run.articles_new == 1
    assert run.pages_attempted == 1
    assert run.pages_ok == 1
    assert run.avg_latency_ms == 12.5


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
    assert run.error_summary == "fetch failed"


def test_run_all_portals_isolates_failures(
    session_factory: sessionmaker[Session],
) -> None:
    """One failing portal does not stop subsequent portals from running."""
    configs = [
        load_config(CONFIG_DIR / f"{name}.yaml")
        for name in ("kompas", "detik", "tempo")
    ]

    def fake_factory(config, known_urls=None):
        if config.name == "detik":
            class BadSpider:
                def start(self):
                    raise RuntimeError("detik timeout")
            return BadSpider()

        item = _item(
            f"{config.base_url}/berita/1",
            title=f"Judul {config.name}",
            body=f"Isi berita {config.name}.",
        )
        stats = SimpleNamespace(
            requests_count=2,
            failed_requests_count=0,
            robots_disallowed_count=0,
            custom_stats={},
        )

        class GoodSpider:
            def start(self):
                return SimpleNamespace(items=[item], stats=stats)

        return GoodSpider()

    results = run_all_portals(
        configs, session_factory, spider_factory=fake_factory
    )

    assert isinstance(results["kompas"], CrawlOutcome)
    assert isinstance(results["detik"], RuntimeError)
    assert isinstance(results["tempo"], CrawlOutcome)

    with session_factory() as session:
        runs = {
            run.source.name: run.status
            for run in session.scalars(select(CrawlRun)).all()
        }
        total_articles = session.scalar(select(func.count()).select_from(Article))

    assert runs == {"kompas": "success", "detik": "failed", "tempo": "success"}
    assert total_articles == 2
