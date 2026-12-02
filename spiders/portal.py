"""Build a Scrapling spider from a validated portal configuration."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

from scrapling.spiders import Response, Spider

from spiders.config import PortalConfig
from spiders.extract import extract_links, parse_article as parse_article_page
from spiders.storage import save_raw_html


def build_spider(
    config: PortalConfig, raw_dir: Path | None = None
) -> type[Spider]:
    """Return a Spider subclass configured for one portal.

    The spider obeys robots.txt, throttles requests, saves raw HTML, and
    yields normalized article dictionaries.
    """
    target_dir = raw_dir or Path(
        os.getenv("RAW_HTML_DIR", "data/raw")
    )

    class PortalSpider(Spider):
        name = config.name
        start_urls = list(config.start_urls)
        allowed_domains = set(config.allowed_domains)
        robots_txt_obey = True
        download_delay = config.download_delay
        concurrent_requests_per_domain = config.concurrent_requests_per_domain
        autothrottle_enabled = True

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._queued = 0

        async def parse(self, response: Response):
            if response.status != 200:
                return
            for link in extract_links(response, config, response.url):
                if self._queued >= config.max_articles:
                    break
                self._queued += 1
                yield response.follow(link, callback=self.parse_article)

        async def parse_article(self, response: Response):
            if response.status != 200:
                return
            raw_path = save_raw_html(
                target_dir, config.name, response.url, response.body
            )
            item = parse_article_page(response, response.url, config)
            if item is None:
                self.logger.warning(
                    "Could not parse article: %s", response.url
                )
                return
            item["source"] = config.name
            item["raw_html_path"] = str(raw_path)
            item["scraped_at"] = datetime.now(timezone.utc).isoformat()
            yield item

    return PortalSpider


def create_spider(config: PortalConfig, raw_dir: Path | None = None) -> Spider:
    """Instantiate the configured spider for one portal."""
    return build_spider(config, raw_dir=raw_dir)()
