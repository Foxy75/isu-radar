"""Pure parsing helpers shared by every portal spider."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

from scrapling.parser import Selector, Selectors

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

_ATTR_PSEUDO_RE = re.compile(r"::attr\(([^)]+)\)$")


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


def _filter_links(
    raw_links: Iterable[str], config: PortalConfig, page_url: str
) -> list[str]:
    links: list[str] = []
    seen: set[str] = set()
    allow = re.compile(config.link_allow) if config.link_allow else None

    for href in raw_links:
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


def extract_links(
    page: Selector, config: PortalConfig, page_url: str
) -> list[str]:
    """Return absolute, allowed, de-duplicated article links on a listing page."""
    if not config.link_selector:
        return []
    hrefs = [str(href) for href in page.css(config.link_selector).getall()]
    return _filter_links(hrefs, config, page_url)


def _parse_xml(content: str | bytes) -> ET.Element | None:
    try:
        return ET.fromstring(content)
    except ET.ParseError:
        return None


def extract_rss_links(
    content: str | bytes, config: PortalConfig, feed_url: str
) -> list[str]:
    """Extract and filter article URLs from an RSS 2.0 or Atom feed."""
    root = _parse_xml(content)
    if root is None:
        return []
    raw_links: list[str] = []
    for link_el in root.findall(".//{*}item/{*}link"):
        if link_el.text:
            raw_links.append(link_el.text)
    for link_el in root.findall(".//{*}entry/{*}link"):
        rel = link_el.attrib.get("rel", "alternate")
        href = link_el.attrib.get("href") or link_el.text
        if rel == "alternate" and href:
            raw_links.append(href)
    return _filter_links(raw_links, config, feed_url)


def _rss_child_text(element: ET.Element, names: set[str]) -> str | None:
    for child in element:
        tag = child.tag.rsplit("}", 1)[-1].lower()
        if tag in names and child.text:
            return child.text
    return None


def _html_to_text(value: str) -> str:
    if not value.strip():
        return ""
    return " ".join(Selector(value).get_all_text().split())


def _rss_published_at(value: str | None, date: DateConfig) -> str | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value.strip())
    except (TypeError, ValueError, OverflowError):
        return parse_published_at(value, date)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo(date.timezone))
    return parsed.astimezone(UTC).isoformat()


def extract_rss_items(
    content: str | bytes, config: PortalConfig, feed_url: str
) -> list[dict[str, str | None]]:
    """Extract normalized article items directly from an RSS/Atom feed.

    Used when portal article pages are blocked (``fetch_articles: false``).
    """
    root = _parse_xml(content)
    if root is None:
        return []
    items: list[dict[str, str | None]] = []
    seen: set[str] = set()
    for entry in [*root.findall(".//{*}item"), *root.findall(".//{*}entry")]:
        link = _rss_child_text(entry, {"link"})
        if not link:
            link_el = entry.find("{*}link")
            if link_el is not None:
                link = link_el.attrib.get("href") or link_el.text
        if not link:
            continue
        absolute = urljoin(feed_url, link.strip())
        if not _host_allowed(urlsplit(absolute).netloc, config.allowed_domains):
            continue
        normalized = normalize_url(absolute)
        if normalized in seen:
            continue
        seen.add(normalized)
        title = _html_to_text(_rss_child_text(entry, {"title"}) or "")
        description = _rss_child_text(
            entry, {"description", "summary", "content", "encoded"}
        )
        body = _html_to_text(description or "")
        if not title:
            continue
        items.append(
            {
                "url": normalized,
                "canonical_url": normalized,
                "title": title,
                "body": body or title,
                "author": None,
                "published_at": _rss_published_at(
                    _rss_child_text(
                        entry, {"pubdate", "published", "updated", "date"}
                    ),
                    config.date,
                ),
                "language": config.language,
            }
        )
    return items


def extract_sitemap_links(
    content: str | bytes, config: PortalConfig, sitemap_url: str
) -> list[str]:
    """Extract and filter article URLs from an XML sitemap."""
    root = _parse_xml(content)
    if root is None:
        return []
    raw_links = [
        loc.text
        for loc in root.findall(".//{*}url/{*}loc")
        if loc.text
    ]
    return _filter_links(raw_links, config, sitemap_url)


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


def _json_ld_value(page: Selector, field: str | None) -> str | None:
    if not field:
        return None
    for node in iter_json_ld(page):
        value = node.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _json_ld_author(page: Selector, field: str = "author") -> str | None:
    for node in iter_json_ld(page):
        raw = node.get(field)
        if isinstance(raw, str) and raw.strip():
            return clean_text([raw])
        if isinstance(raw, dict):
            name = raw.get("name")
            if isinstance(name, str) and name.strip():
                return clean_text([name])
        if isinstance(raw, list):
            names = [
                item.get("name") if isinstance(item, dict) else item
                for item in raw
            ]
            joined = clean_text([n for n in names if isinstance(n, str)])
            if joined:
                return joined
    return None


def _normalize_month_names(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        word = match.group(0)
        return _INDONESIAN_MONTHS.get(word.lower(), word)

    return re.sub(r"[A-Za-z]+", replace, value)


def parse_published_at(
    value: str | None, date: DateConfig
) -> str | None:
    """Convert a portal date string into a UTC ISO 8601 timestamp."""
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
    return parsed.astimezone(UTC).isoformat()


def _select_css(
    page: Selector,
    selector: str,
    *,
    identifier: str,
    adaptive: bool,
) -> Selectors:
    use_adaptive = adaptive and getattr(page, "_storage", None) is not None
    if use_adaptive:
        return page.css(
            selector,
            identifier=identifier,
            adaptive=True,
            auto_save=True,
        )
    return page.css(selector)


def _extract_attr_or_text(
    page: Selector,
    selector: str,
    *,
    identifier: str,
    adaptive: bool,
) -> str | None:
    matches = _select_css(
        page, selector, identifier=identifier, adaptive=adaptive
    )
    if not matches:
        return None
    first = matches[0]
    attr_match = _ATTR_PSEUDO_RE.search(selector)
    if attr_match is not None and first.tag != "#text":
        attr_name = attr_match.group(1).strip()
        value = first.attrib.get(attr_name)
        return str(value).strip() if value else None
    if first.tag == "#text":
        return str(first).strip() or None
    text = clean_text([first])
    return text or None


def parse_article(
    page: Selector, url: str, config: PortalConfig
) -> dict[str, str | None] | None:
    """Extract one normalized article from a detail page."""
    title = clean_text(
        _select_css(
            page,
            config.selectors.title,
            identifier=f"{config.name}:title",
            adaptive=config.adaptive,
        )
    )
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
            for fragment in _select_css(
                page,
                config.selectors.body,
                identifier=f"{config.name}:body",
                adaptive=config.adaptive,
            )
            if clean_text([fragment]) not in config.body_ignore
        ]
        body = clean_body(fragments)
    if not body:
        return None

    published_raw: str | None = None
    if config.json_ld is not None and config.json_ld.published_at:
        published_raw = _json_ld_value(page, config.json_ld.published_at)
    if not published_raw and config.selectors.published_at:
        published_raw = clean_text(
            _select_css(
                page,
                config.selectors.published_at,
                identifier=f"{config.name}:published_at",
                adaptive=config.adaptive,
            )
        )
    published_at = parse_published_at(published_raw, config.date)

    author: str | None = None
    if config.selectors.author:
        author = (
            clean_text(
                _select_css(
                    page,
                    config.selectors.author,
                    identifier=f"{config.name}:author",
                    adaptive=config.adaptive,
                )
            )
            or None
        )
    if author and len(author) > 255:
        author = None
    if not author and config.json_ld is not None:
        author = _json_ld_author(page, config.json_ld.author or "author")

    canonical_url = url
    if config.selectors.canonical_url:
        canonical = _extract_attr_or_text(
            page,
            config.selectors.canonical_url,
            identifier=f"{config.name}:canonical_url",
            adaptive=config.adaptive,
        )
        if canonical:
            canonical_url = urljoin(url, canonical)
    canonical_url = normalize_url(canonical_url)

    return {
        "url": normalize_url(url),
        "canonical_url": canonical_url,
        "title": title,
        "body": body,
        "author": author,
        "published_at": published_at,
        "language": config.language,
    }
