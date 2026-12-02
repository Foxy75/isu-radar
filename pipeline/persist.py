"""Persist spider items and track crawl runs."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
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


def article_content_hash(item: Mapping[str, Any]) -> str:
    """Hash the canonical identity of an article for deduplication."""
    identity = item.get("canonical_url") or item.get("url") or ""
    return sha256(str(identity).encode("utf-8")).hexdigest()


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
    """Return the source row for a portal, creating it on first use."""
    source = session.scalar(select(Source).where(Source.name == config.name))
    if source is None:
        source = Source(name=config.name, base_url=config.base_url)
        session.add(source)
        session.flush()
    elif source.base_url != config.base_url:
        source.base_url = config.base_url
    return source


def start_crawl_run(session: Session, source: Source) -> CrawlRun:
    """Create a running crawl record and flush it to get an id."""
    run = CrawlRun(source_id=source.id, status="running")
    session.add(run)
    session.flush()
    return run


def finish_crawl_run(
    session: Session, run_id: int, found: int, new: int
) -> None:
    """Mark a crawl run successful and record its counts."""
    run = session.get(CrawlRun, run_id)
    if run is None:
        return
    run.status = "success"
    run.finished_at = datetime.now(timezone.utc)
    run.articles_found = found
    run.articles_new = new
    run.error = None


def fail_crawl_run(session: Session, run_id: int, error: str) -> None:
    """Mark a crawl run failed and keep the error message."""
    run = session.get(CrawlRun, run_id)
    if run is None:
        return
    run.status = "failed"
    run.finished_at = datetime.now(timezone.utc)
    run.error = error[:4000]


def persist_articles(
    session: Session, source: Source, items: Iterable[Mapping[str, Any]]
) -> PersistResult:
    """Insert new articles and skip rows whose content hash already exists."""
    pending = list(items)
    hashes = [article_content_hash(item) for item in pending]

    existing: set[str] = set()
    if hashes:
        existing = set(
            session.scalars(
                select(Article.content_hash).where(
                    Article.content_hash.in_(hashes)
                )
            ).all()
        )

    inserted = 0
    for item, content_hash in zip(pending, hashes):
        if content_hash in existing:
            continue
        session.add(
            Article(
                source_id=source.id,
                url=str(item.get("url") or ""),
                canonical_url=(
                    str(item["canonical_url"])
                    if item.get("canonical_url")
                    else None
                ),
                title=(
                    str(item["title"]) if item.get("title") else None
                ),
                body=str(item["body"]) if item.get("body") else None,
                published_at=_parse_datetime(item.get("published_at")),
                scraped_at=(
                    _parse_datetime(item.get("scraped_at"))
                    or datetime.now(timezone.utc)
                ),
                content_hash=content_hash,
            )
        )
        existing.add(content_hash)
        inserted += 1

    session.flush()
    return PersistResult(found=len(pending), new=inserted)
