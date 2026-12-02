"""Pure parsing helpers shared by every portal spider."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator
from datetime import datetime
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from scrapling.parser import Selector

from spiders.config import DateConfig, PortalConfig

_INDONESIAN_MONTHS = {
    "januari": "January",
    "februari": "February",
    "maret": "March",
    "april": "April",
    "mei": "May",
    "juni": "June",
    "juli": "July",
    "agustus": "August",
    "september": "September",
    "oktober": "October",
    "november": "November",
    "desember": "December",
    "jan": "Jan",
    "feb": "Feb",
    "mar": "Mar",
    "apr": "Apr",
    "jun": "Jun",
    "jul": "Jul",
    "agu": "Aug",
    "agt": "Aug",
    "aug": "Aug",
    "sep": "Sep",
    "okt": "Oct",
    "nov": "Nov",
    "des": "Dec",
}


def _to_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    get_all_text = getattr(value, "get_all_text", None)
    if callable(get_all_text):
        return str(get_all_text())
    return str(value)


def clean_text(values: Iterable[Any]) -> str:
    """Collapse whitespace and join a list of text fragments."""
    parts = [
        " ".join(_to_text(value).split()) for value in values if value
    ]
    return " ".join(part for part in parts if part)


def clean_body(values: Iterable[Any]) -> str:
    """Collapse whitespace per paragraph and join paragraphs with blank lines."""
    parts = [
        " ".join(_to_text(value).split()) for value in values if value
    ]
    return "\n\n".join(part for part in parts if part)


def normalize_url(url: str, *, drop_query: bool = True) -> str:
    """Drop fragments (and optionally the query) from a URL."""
    parts = urlsplit(url)
    query = "" if drop_query else parts.query
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, query, "")
    )


def _host_allowed(host: str, domains: Iterable[str]) -> bool:
    host = host.lower().split(":")[0]
    return any(host == domain or host.endswith(f".{domain}") for domain in domains)


def extract_links(
    page: Selector, config: PortalConfig, page_url: str
) -> list[str]:
    """Return absolute, allowed, de-duplicated article links on a page."""
    links: list[str] = []
    seen: set[str] = set()
    allow = re.compile(config.link_allow) if config.link_allow else None

    for href in page.css(config.link_selector).getall():
        if not isinstance(href, str) or not href.strip():
            continue
        absolute = urljoin(page_url, href.strip())
        if not _host_allowed(urlsplit(absolute).netloc, config.allowed_domains):
            continue
        if allow is not None and allow.search(absolute) is None:
            continue
        normalized = normalize_url(absolute)
        if normalized in seen:
            continue
        seen.add(normalized)
        links.append(normalized)

    return links


def _walk_json_ld(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_json_ld(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_json_ld(child)


def iter_json_ld(page: Selector) -> Iterator[dict[str, Any]]:
    """Yield every JSON object found in JSON-LD script blocks."""
    for raw in page.css('script[type="application/ld+json"]::text').getall():
        try:
            data = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            continue
        yield from _walk_json_ld(data)


def _json_ld_value(
    page: Selector, field: str | None
) -> str | None:
    if not field:
        return None
    for node in iter_json_ld(page):
        value = node.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _normalize_month_names(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        word = match.group(0)
        return _INDONESIAN_MONTHS.get(word.lower(), word)

    return re.sub(r"[A-Za-z]+", replace, value)


def parse_published_at(
    value: str | None, date: DateConfig
) -> str | None:
    """Convert a portal date string into an ISO 8601 timestamp."""
    if not value:
        return None

    candidate = value.strip()
    if date.regex:
        match = re.search(date.regex, candidate)
        if match is None:
            return None
        candidate = match.group(1) if match.groups() else match.group(0)

    if date.format is None:
        try:
            parsed = datetime.fromisoformat(candidate)
        except ValueError:
            return None
    else:
        try:
            parsed = datetime.strptime(
                _normalize_month_names(candidate), date.format
            )
        except ValueError:
            return None

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo(date.timezone))
    return parsed.isoformat()


def parse_article(
    page: Selector, url: str, config: PortalConfig
) -> dict[str, str | None] | None:
    """Extract one normalized article from a detail page."""
    title = clean_text(page.css(config.selectors.title))
    if not title and config.json_ld is not None:
        title = _json_ld_value(page, "headline") or ""
    if not title:
        return None

    body = ""
    if config.json_ld is not None and config.json_ld.body:
        body = " ".join(
            (_json_ld_value(page, config.json_ld.body) or "").split()
        )
    if not body and config.selectors.body:
        fragments = [
            fragment
            for fragment in page.css(config.selectors.body)
            if clean_text([fragment]) not in config.body_ignore
        ]
        body = clean_body(fragments)
    if not body:
        return None

    if config.json_ld is not None and config.json_ld.published_at:
        published_raw = _json_ld_value(page, config.json_ld.published_at)
    elif config.selectors.published_at:
        published_raw = clean_text(
            page.css(config.selectors.published_at)
        )
    else:
        published_raw = None
    published_at = parse_published_at(published_raw, config.date)

    canonical_url = url
    if config.selectors.canonical_url:
        canonical = page.css(config.selectors.canonical_url).get()
        if isinstance(canonical, str) and canonical.strip():
            canonical_url = urljoin(url, canonical.strip())
    canonical_url = normalize_url(canonical_url)

    return {
        "url": normalize_url(url),
        "canonical_url": canonical_url,
        "title": title,
        "body": body,
        "published_at": published_at,
    }
