"""Build a Scrapling spider from a validated portal configuration."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import ClassVar

import scrapling.engines.static as _scrapling_static
from curl_cffi import CurlOpt
from scrapling.fetchers import FetcherSession
from scrapling.spiders import Request, Response, SessionManager, Spider

from spiders.config import PortalConfig
from spiders.extract import (
    extract_links,
    extract_rss_items,
    extract_rss_links,
    extract_sitemap_links,
    normalize_url,
)
from spiders.extract import (
    parse_article as parse_article_page,
)
from spiders.storage import (
    get_adaptive_db_path,
    get_raw_html_dir,
    save_raw_html,
)

# curl_cffi's async resolver can time out on some Windows hosts. IPv4 resolves
# reliably; apply it to every Scrapling async session.
_original_async_session = _scrapling_static.AsyncCurlSession
if not getattr(_original_async_session, "_isuradar_ipv4", False):

    def _ipv4_async_session(*args, **kwargs):
        kwargs.setdefault("curl_options", {CurlOpt.IPRESOLVE: 1})
        return _original_async_session(*args, **kwargs)

    _ipv4_async_session._isuradar_ipv4 = True  # type: ignore[attr-defined]
    _scrapling_static.AsyncCurlSession = _ipv4_async_session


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
    target_dir = raw_dir or get_raw_html_dir()
    save_raw = raw_dir is not None or os.getenv(
        "SAVE_RAW_HTML", ""
    ).strip().lower() in {"1", "true", "yes", "on"}
    known_set = {normalize_url(url) for url in (known_urls or set())}
    db_path = adaptive_db or get_adaptive_db_path()
    url_types: dict[str, str] = {}
    for url, discovery in config.iter_discovery_urls():
        url_types[url] = discovery.type
        url_types[normalize_url(url, drop_query=False)] = discovery.type

    class PortalSpider(Spider):
        name = config.name
        start_urls: ClassVar[list[str]] = list(config.start_urls)
        allowed_domains: ClassVar[set[str]] = set(config.allowed_domains)
        robots_txt_obey = True
        download_delay = config.download_delay
        concurrent_requests_per_domain = config.concurrent_requests_per_domain
        autothrottle_enabled = True
        max_blocked_retries = config.max_retries

        def __init__(self, *args, **kwargs):
            self._known_urls = known_set
            self._url_types = url_types
            self._queued = 0
            self.pages_attempted = 0
            self.pages_ok = 0
            self.pages_failed = 0
            self.selector_failures = 0
            self._latencies_ms: list[float] = []
            self._errors: list[str] = []
            super().__init__(*args, **kwargs)

        def configure_sessions(self, manager: SessionManager) -> None:
            selector_config: dict[str, object] = {"adaptive": config.adaptive}
            if config.adaptive:
                db_path.parent.mkdir(parents=True, exist_ok=True)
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
            orig_fetch = manager.fetch
            latencies = self._latencies_ms

            async def _timed_fetch(request: Request) -> Response:
                started = perf_counter()
                try:
                    return await orig_fetch(request)
                finally:
                    latencies.append((perf_counter() - started) * 1000.0)

            manager.fetch = _timed_fetch  # type: ignore[method-assign]
            manager.add("default", session)

        async def parse(self, response: Response):
            if response.status != 200:
                self._errors.append(
                    f"discovery HTTP {response.status}: {response.url}"
                )
                return

            discovery_type = self._url_types.get(response.url)
            if discovery_type is None:
                discovery_type = self._url_types.get(
                    normalize_url(response.url, drop_query=False)
                )
            if discovery_type is None:
                discovery_type = config.discovery.type

            if discovery_type == "rss" and not config.fetch_articles:
                for item in extract_rss_items(
                    response.body, config, response.url
                ):
                    if normalize_url(str(item["url"])) in self._known_urls:
                        continue
                    if self._queued >= config.max_articles:
                        break
                    self._queued += 1
                    item["source"] = config.name
                    item["language"] = config.language
                    item["scraped_at"] = datetime.now(UTC).isoformat()
                    yield item
                return

            if discovery_type == "rss":
                links = extract_rss_links(response.body, config, response.url)
            elif discovery_type == "sitemap":
                links = extract_sitemap_links(
                    response.body, config, response.url
                )
            else:
                links = extract_links(response, config, response.url)

            queued_here = 0
            for link in links:
                if normalize_url(link) in self._known_urls:
                    continue
                if self._queued >= config.max_articles:
                    break
                if (
                    config.max_links_per_page is not None
                    and queued_here >= config.max_links_per_page
                ):
                    break
                self._queued += 1
                queued_here += 1
                yield response.follow(link, callback=self.parse_article)

        async def parse_article(self, response: Response):
            self.pages_attempted += 1
            if response.status != 200:
                self.pages_failed += 1
                self._errors.append(f"HTTP {response.status}: {response.url}")
                return
            raw_path = (
                save_raw_html(
                    target_dir, config.name, response.url, response.body
                )
                if save_raw
                else None
            )
            item = parse_article_page(response, response.url, config)
            if item is None:
                self.selector_failures += 1
                self.pages_failed += 1
                self._errors.append(f"selector failure: {response.url}")
                self.logger.warning("Could not parse article: %s", response.url)
                return
            self.pages_ok += 1
            item["source"] = config.name
            if raw_path is not None:
                item["raw_html_ref"] = str(raw_path)
            item["language"] = config.language
            item["scraped_at"] = datetime.now(UTC).isoformat()
            yield item

        async def on_error(self, request: Request, error: Exception) -> None:
            self._errors.append(f"{request.url}: {error}")
            if getattr(request.callback, "__name__", None) == "parse_article":
                self.pages_attempted += 1
                self.pages_failed += 1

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
                        "pages_attempted": self.pages_attempted,
                        "pages_ok": self.pages_ok,
                        "pages_failed": self.pages_failed,
                        "selector_failures": self.selector_failures,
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
