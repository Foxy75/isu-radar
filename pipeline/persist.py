"""Persist spider items and track crawl runs."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from pipeline.models import Article, CrawlRun, Source
from spiders.config import PortalConfig


@dataclass(frozen=True)
class PersistResult:
    """Counts from one persistence pass."""

    found: int
    new: int


def _normalize_hash_text(value: Any) -> str:
    return " ".join(str(value or "").split()).lower()


def article_content_hash(item: Mapping[str, Any]) -> str:
    """Hash normalized title and body with SHA-256 for content deduplication."""
    title = _normalize_hash_text(item.get("title"))
    body = _normalize_hash_text(item.get("body"))
    payload = f"{title}\n{body}"
    return sha256(payload.encode("utf-8")).hexdigest()


def _parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


def get_or_create_source(session: Session, config: PortalConfig) -> Source:
    """Return the source row for a portal, creating or updating it."""
    source = session.scalar(select(Source).where(Source.name == config.name))
    config_path = getattr(config, "config_path", None)
    is_active = getattr(config, "is_active", True)
    if source is None:
        source = Source(
            name=config.name,
            base_url=config.base_url,
            config_path=config_path,
            is_active=is_active,
        )
        session.add(source)
        session.flush()
    else:
        if source.base_url != config.base_url:
            source.base_url = config.base_url
        if config_path is not None and source.config_path != config_path:
            source.config_path = config_path
        if source.is_active != is_active:
            source.is_active = is_active
    return source


def get_known_urls(
    session: Session, source_id: int | None = None
) -> set[str]:
    """Return known article URLs and canonical URLs to skip before fetching."""
    stmt = select(Article.url, Article.canonical_url)
    if source_id is not None:
        stmt = stmt.where(Article.source_id == source_id)
    known: set[str] = set()
    for url, canonical_url in session.execute(stmt):
        if url:
            known.add(url)
        if canonical_url:
            known.add(canonical_url)
    return known


def start_crawl_run(session: Session, source: Source) -> CrawlRun:
    """Create a running crawl record and flush it to get an id."""
    run = CrawlRun(source_id=source.id, status="running")
    session.add(run)
    session.flush()
    return run


def finish_crawl_run(
    session: Session,
    run_id: int,
    found: int,
    new: int,
    *,
    pages_attempted: int = 0,
    pages_ok: int = 0,
    pages_failed: int = 0,
    selector_failures: int = 0,
    avg_latency_ms: float | None = None,
    error_summary: str | None = None,
) -> None:
    """Mark a crawl run successful and record its counts and metrics."""
    run = session.get(CrawlRun, run_id)
    if run is None:
        return
    run.status = "success"
    run.finished_at = datetime.now(UTC)
    run.articles_found = found
    run.articles_new = new
    run.pages_attempted = pages_attempted
    run.pages_ok = pages_ok
    run.pages_failed = pages_failed
    run.selector_failures = selector_failures
    run.avg_latency_ms = avg_latency_ms
    run.error = None
    run.error_summary = error_summary[:4000] if error_summary else None


def fail_crawl_run(
    session: Session,
    run_id: int,
    error: str,
    *,
    pages_attempted: int = 0,
    pages_ok: int = 0,
    pages_failed: int = 0,
    selector_failures: int = 0,
    avg_latency_ms: float | None = None,
) -> None:
    """Mark a crawl run failed and keep the error message."""
    run = session.get(CrawlRun, run_id)
    if run is None:
        return
    truncated = error[:4000]
    run.status = "failed"
    run.finished_at = datetime.now(UTC)
    run.pages_attempted = pages_attempted
    run.pages_ok = pages_ok
    run.pages_failed = pages_failed
    run.selector_failures = selector_failures
    run.avg_latency_ms = avg_latency_ms
    run.error = truncated
    run.error_summary = truncated


def persist_articles(
    session: Session, source: Source, items: Iterable[Mapping[str, Any]]
) -> PersistResult:
    """Insert new articles, deduplicating by canonical_url and content_hash."""
    pending = list(items)
    hashes = [article_content_hash(item) for item in pending]
    canonical_urls = [
        str(item["canonical_url"]).strip()
        for item in pending
        if item.get("canonical_url")
    ]

    existing_hashes: set[str] = set()
    if hashes:
        existing_hashes = set(
            session.scalars(
                select(Article.content_hash).where(
                    Article.content_hash.in_(hashes)
                )
            ).all()
        )

    existing_urls: set[str] = set()
    if canonical_urls:
        existing_urls = {
            value
            for value in session.scalars(
                select(Article.canonical_url).where(
                    Article.canonical_url.in_(canonical_urls)
                )
            ).all()
            if value
        }

    inserted = 0
    for item, content_hash in zip(pending, hashes):
        canonical_url = (
            str(item["canonical_url"]).strip()
            if item.get("canonical_url")
            else None
        )
        if content_hash in existing_hashes or (
            canonical_url is not None and canonical_url in existing_urls
        ):
            continue
        raw_html_ref = item.get("raw_html_ref") or item.get("raw_html_path")
        session.add(
            Article(
                source_id=source.id,
                url=str(item.get("url") or ""),
                canonical_url=canonical_url,
                title=str(item["title"]) if item.get("title") else None,
                body=str(item["body"]) if item.get("body") else None,
                author=str(item["author"])[:255] if item.get("author") else None,
                published_at=_parse_datetime(item.get("published_at")),
                scraped_at=(
                    _parse_datetime(item.get("scraped_at"))
                    or datetime.now(UTC)
                ),
                content_hash=content_hash,
                raw_html_ref=str(raw_html_ref) if raw_html_ref else None,
                language=str(item.get("language") or "id"),
            )
        )
        existing_hashes.add(content_hash)
        if canonical_url is not None:
            existing_urls.add(canonical_url)
        inserted += 1

    session.flush()
    return PersistResult(found=len(pending), new=inserted)
