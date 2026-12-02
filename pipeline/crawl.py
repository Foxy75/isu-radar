"""Run one portal spider and persist its items with crawl-run tracking."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from pipeline.models import Source
from pipeline.persist import (
    fail_crawl_run,
    finish_crawl_run,
    get_or_create_source,
    persist_articles,
    start_crawl_run,
)
from spiders.config import PortalConfig
from spiders.portal import create_spider


@dataclass(frozen=True)
class CrawlOutcome:
    """Summary of one portal run."""

    items_found: int
    items_new: int
    requests: int
    failed_requests: int
    robots_disallowed: int


def run_portal(
    config: PortalConfig,
    session_factory: sessionmaker[Session],
    spider_factory: Callable[[PortalConfig], Any] = create_spider,
) -> CrawlOutcome:
    """Start a crawl run, execute the spider, then persist its items.

    A failed crawl is recorded before the exception is re-raised.
    """
    with session_factory() as session:
        source = get_or_create_source(session, config)
        source_id = source.id
        run = start_crawl_run(session, source)
        run_id = run.id
        session.commit()

    try:
        spider = spider_factory(config)
        result = spider.start()

        with session_factory() as session:
            source = session.get(Source, source_id)
            if source is None:
                raise RuntimeError(
                    f"source {config.name} disappeared during crawl"
                )
            persisted = persist_articles(session, source, result.items)
            finish_crawl_run(
                session, run_id, persisted.found, persisted.new
            )
            session.commit()
    except Exception as error:
        with session_factory() as session:
            fail_crawl_run(session, run_id, str(error))
            session.commit()
        raise

    return CrawlOutcome(
        items_found=persisted.found,
        items_new=persisted.new,
        requests=result.stats.requests_count,
        failed_requests=result.stats.failed_requests_count,
        robots_disallowed=result.stats.robots_disallowed_count,
    )
