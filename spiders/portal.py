"""Build a Scrapling spider from a validated portal configuration."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import ClassVar

from scrapling.fetchers import FetcherSession
from scrapling.spiders import Request, Response, SessionManager, Spider

from spiders.config import PortalConfig
from spiders.extract import (
    extract_links,
    extract_rss_links,
    extract_sitemap_links,
    normalize_url,
)
from spiders.extract import (
    parse_article as parse_article_page,
)
from spiders.storage import get_adaptive_db_path, save_raw_html


def build_spider(
    config: PortalConfig,
    raw_dir: Path | None = None,
    known_urls: set[str] | None = None,
    adaptive_db: Path | None = None,
) -> type[Spider]:
    """Return a Spider subclass configured for one portal.

    The spider obeys robots.txt, throttles requests, skips known URLs,
    saves raw HTML, and yields normalized article dictionaries.
    """
    target_dir = raw_dir or Path(os.getenv("RAW_HTML_DIR", "data/raw"))
    known_set = {normalize_url(url) for url in (known_urls or set())}
    db_path = adaptive_db or get_adaptive_db_path()

    class PortalSpider(Spider):
        name = config.name
        start_urls: ClassVar[list[str]] = list(
            config.discovery.urls or config.start_urls
        )
        allowed_domains: ClassVar[set[str]] = set(config.allowed_domains)
        robots_txt_obey = True
        download_delay = config.download_delay
        concurrent_requests_per_domain = config.concurrent_requests_per_domain
        autothrottle_enabled = True
        max_blocked_retries = config.max_retries

        def __init__(self, *args, **kwargs):
            self._known_urls = known_set
            self._queued = 0
            self._pages_attempted = 0
            self._pages_ok = 0
            self._pages_failed = 0
            self._selector_failures = 0
            self._latencies_ms: list[float] = []
            self._errors: list[str] = []
            super().__init__(*args, **kwargs)

        def configure_sessions(self, manager: SessionManager) -> None:
            selector_config: dict[str, object] = {"adaptive": config.adaptive}
            if config.adaptive:
                db_path.parent.mkdir(parents=True, exist_ok=True)
                selector_config["adaptive_domain"] = config.base_url
                selector_config["storage_args"] = {
                    "storage_file": str(db_path),
                    "url": config.base_url,
                }
            session = FetcherSession(
                headers={"User-Agent": config.user_agent},
                stealthy_headers=False,
                retries=config.max_retries,
                selector_config=selector_config,
            )
            client = getattr(session, "_client", None)
            make_request = getattr(client, "_make_request", None)
            if callable(make_request):
                latencies = self._latencies_ms

                async def _timed_make_request(*req_args, **req_kwargs):
                    started = perf_counter()
                    try:
                        return await make_request(*req_args, **req_kwargs)
                    finally:
                        latencies.append((perf_counter() - started) * 1000.0)

                client._make_request = _timed_make_request
            manager.add("default", session)

        async def parse(self, response: Response):
            if response.status != 200:
                self._errors.append(
                    f"discovery HTTP {response.status}: {response.url}"
                )
                return

            discovery_type = config.discovery.type
            if discovery_type == "rss":
                links = extract_rss_links(response.body, config, response.url)
            elif discovery_type == "sitemap":
                links = extract_sitemap_links(
                    response.body, config, response.url
                )
            else:
                links = extract_links(response, config, response.url)

            for link in links:
                if normalize_url(link) in self._known_urls:
                    continue
                if self._queued >= config.max_articles:
                    break
                self._queued += 1
                yield response.follow(link, callback=self.parse_article)

        async def parse_article(self, response: Response):
            self._pages_attempted += 1
            if response.status != 200:
                self._pages_failed += 1
                self._errors.append(f"HTTP {response.status}: {response.url}")
                return
            raw_path = save_raw_html(
                target_dir, config.name, response.url, response.body
            )
            item = parse_article_page(response, response.url, config)
            if item is None:
                self._selector_failures += 1
                self._pages_failed += 1
                self._errors.append(f"selector failure: {response.url}")
                self.logger.warning("Could not parse article: %s", response.url)
                return
            self._pages_ok += 1
            item["source"] = config.name
            item["raw_html_ref"] = str(raw_path)
            item["language"] = config.language
            item["scraped_at"] = datetime.now(UTC).isoformat()
            yield item

        async def on_error(self, request: Request, error: Exception) -> None:
            self._errors.append(f"{request.url}: {error}")
            if getattr(request.callback, "__name__", None) == "parse_article":
                self._pages_attempted += 1
                self._pages_failed += 1

        async def on_close(self) -> None:
            await super().on_close()
            if self._engine is not None:
                avg_latency = (
                    round(sum(self._latencies_ms) / len(self._latencies_ms), 2)
                    if self._latencies_ms
                    else None
                )
                self._engine.stats.custom_stats.update(
                    {
                        "pages_attempted": self._pages_attempted,
                        "pages_ok": self._pages_ok,
                        "pages_failed": self._pages_failed,
                        "selector_failures": self._selector_failures,
                        "avg_latency_ms": avg_latency,
                        "error_summary": (
                            "; ".join(self._errors[:10]) if self._errors else None
                        ),
                    }
                )

    return PortalSpider


def create_spider(
    config: PortalConfig,
    raw_dir: Path | None = None,
    known_urls: set[str] | None = None,
    adaptive_db: Path | None = None,
) -> Spider:
    """Instantiate the configured spider for one portal."""
    return build_spider(
        config, raw_dir=raw_dir, known_urls=known_urls, adaptive_db=adaptive_db
    )()
