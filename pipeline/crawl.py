"""Run one or all portal spiders and persist items with crawl-run tracking."""

from __future__ import annotations

import inspect
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from pipeline.models import Source
from pipeline.persist import (
    fail_crawl_run,
    finish_crawl_run,
    get_known_urls,
    get_or_create_source,
    persist_articles,
    start_crawl_run,
)
from spiders.config import PortalConfig
from spiders.portal import create_spider
from spiders.storage import clear_cache

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CrawlOutcome:
    """Summary of one portal run."""

    items_found: int
    items_new: int
    requests: int
    failed_requests: int
    robots_disallowed: int
    pages_attempted: int = 0
    pages_ok: int = 0
    pages_failed: int = 0
    selector_failures: int = 0
    avg_latency_ms: float | None = None


def _build_spider(
    spider_factory: Callable[..., Any],
    config: PortalConfig,
    known_urls: set[str],
) -> Any:
    params = inspect.signature(spider_factory).parameters
    if "known_urls" in params:
        return spider_factory(config, known_urls=known_urls)
    return spider_factory(config)


def run_portal(
    config: PortalConfig,
    session_factory: sessionmaker[Session],
    spider_factory: Callable[..., Any] = create_spider,
) -> CrawlOutcome:
    """Start a crawl run, execute the spider, then persist its items.

    A failed crawl is recorded before the exception is re-raised.
    """
    with session_factory() as session:
        source = get_or_create_source(session, config)
        source_id = source.id
        known_urls = get_known_urls(session, source_id)
        run = start_crawl_run(session, source)
        run_id = run.id
        session.commit()

    spider: Any = None
    try:
        spider = _build_spider(spider_factory, config, known_urls)
        result = spider.start()

        custom_stats = getattr(result.stats, "custom_stats", None) or {}
        pages_attempted = custom_stats.get(
            "pages_attempted",
            getattr(spider, "pages_attempted", result.stats.requests_count),
        )
        pages_ok = custom_stats.get(
            "pages_ok", getattr(spider, "pages_ok", len(result.items))
        )
        pages_failed = custom_stats.get(
            "pages_failed",
            getattr(spider, "pages_failed", result.stats.failed_requests_count),
        )
        selector_failures = custom_stats.get(
            "selector_failures", getattr(spider, "selector_failures", 0)
        )
        avg_latency_ms = custom_stats.get(
            "avg_latency_ms", getattr(spider, "avg_latency_ms", None)
        )
        error_summary = custom_stats.get(
            "error_summary", getattr(spider, "error_summary", None)
        )

        with session_factory() as session:
            source = session.get(Source, source_id)
            if source is None:
                raise RuntimeError(
                    f"source {config.name} disappeared during crawl"
                )
            persisted = persist_articles(session, source, result.items)
            finish_crawl_run(
                session,
                run_id,
                persisted.found,
                persisted.new,
                pages_attempted=pages_attempted,
                pages_ok=pages_ok,
                pages_failed=pages_failed,
                selector_failures=selector_failures,
                avg_latency_ms=avg_latency_ms,
                error_summary=error_summary,
            )
            session.commit()
    except Exception as error:
        with session_factory() as session:
            fail_crawl_run(
                session,
                run_id,
                str(error),
                pages_attempted=getattr(spider, "pages_attempted", 0),
                pages_ok=getattr(spider, "pages_ok", 0),
                pages_failed=getattr(spider, "pages_failed", 0),
                selector_failures=getattr(spider, "selector_failures", 0),
                avg_latency_ms=getattr(spider, "avg_latency_ms", None),
            )
            session.commit()
        raise
    finally:
        clear_cache()

    return CrawlOutcome(
        items_found=persisted.found,
        items_new=persisted.new,
        requests=result.stats.requests_count,
        failed_requests=result.stats.failed_requests_count,
        robots_disallowed=result.stats.robots_disallowed_count,
        pages_attempted=pages_attempted,
        pages_ok=pages_ok,
        pages_failed=pages_failed,
        selector_failures=selector_failures,
        avg_latency_ms=avg_latency_ms,
    )


def run_all_portals(
    configs: Iterable[PortalConfig],
    session_factory: sessionmaker[Session],
    spider_factory: Callable[..., Any] = create_spider,
) -> dict[str, CrawlOutcome | Exception]:
    """Run every portal config sequentially, isolating failures per portal."""
    outcomes: dict[str, CrawlOutcome | Exception] = {}
    for config in configs:
        try:
            outcomes[config.name] = run_portal(
                config, session_factory, spider_factory=spider_factory
            )
        except Exception as error:
            logger.exception("Portal crawl failed: %s", config.name)
            outcomes[config.name] = error
    return outcomes


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for ``python -m pipeline.crawl``."""
    import argparse

    from pipeline.db import get_engine, get_session_factory
    from spiders.config import load_all_configs

    parser = argparse.ArgumentParser(description="Run IsuRadar portal crawls.")
    parser.add_argument(
        "--portal",
        action="append",
        dest="portals",
        help="Portal name to crawl (repeatable). Default: all active portals.",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    configs = load_all_configs(active_only=args.portals is None)
    if args.portals:
        known = {config.name for config in load_all_configs()}
        unknown = sorted(set(args.portals) - known)
        if unknown:
            print(f"Unknown portal(s): {', '.join(unknown)}")
            return 2
        wanted = set(args.portals)
        configs = [config for config in load_all_configs() if config.name in wanted]

    if not configs:
        print("No portals selected.")
        return 0

    engine = get_engine()
    try:
        session_factory = get_session_factory(engine)
        outcomes = run_all_portals(configs, session_factory)
    finally:
        engine.dispose()

    failed = False
    for name, outcome in outcomes.items():
        if isinstance(outcome, Exception):
            failed = True
            print(f"{name}: FAILED - {outcome}")
            continue
        print(
            f"{name}: found={outcome.items_found} new={outcome.items_new} "
            f"pages_ok={outcome.pages_ok} pages_failed={outcome.pages_failed}"
        )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
