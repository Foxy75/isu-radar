"""Store raw HTML and adaptive selector state."""

from __future__ import annotations

import os
from hashlib import sha256
from pathlib import Path


def get_adaptive_db_path() -> Path:
    """Return the SQLite path used by Scrapling adaptive selector storage."""
    return Path(os.getenv("ADAPTIVE_DB_PATH", ".scrapling_cache/elements.db"))


def save_raw_html(
    raw_dir: Path, source: str, url: str, body: bytes
) -> Path:
    """Write the raw response body and return its path.

    Files are keyed by the article URL so a re-crawl overwrites the same file.
    """
    digest = sha256(url.encode("utf-8")).hexdigest()[:16]
    path = raw_dir / source / f"{digest}.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return path
