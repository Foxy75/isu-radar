"""Ephemeral cache for raw HTML and adaptive selector state."""

from __future__ import annotations

import atexit
import gc
import os
import shutil
import tempfile
import time
from hashlib import sha256
from pathlib import Path


def get_cache_dir() -> Path:
    """Return the temporary cache directory used by crawlers."""
    return Path(
        os.getenv(
            "ISURADAR_CACHE_DIR",
            Path(tempfile.gettempdir()) / "isu-radar-cache",
        )
    )


def get_raw_html_dir() -> Path:
    """Return the cache directory for optional raw HTML snapshots."""
    return Path(os.getenv("RAW_HTML_DIR", get_cache_dir() / "raw"))


def get_adaptive_db_path() -> Path:
    """Return the SQLite path used by Scrapling adaptive selector storage."""
    return Path(os.getenv("ADAPTIVE_DB_PATH", get_cache_dir() / "elements.db"))


def clear_cache() -> None:
    """Remove the temporary crawl cache (raw HTML, adaptive selectors)."""
    try:
        from scrapling.core.storage import SQLiteStorageSystem

        for obj in gc.get_objects():
            if type(obj).__name__ == "SQLiteStorageSystem":
                try:
                    obj.close()
                    obj.close = lambda: None
                except Exception:
                    pass
        SQLiteStorageSystem.cache_clear()
    except (ImportError, AttributeError):
        pass
    cache_dir = get_cache_dir()
    for _ in range(5):
        gc.collect()
        if not cache_dir.exists():
            return
        try:
            shutil.rmtree(cache_dir)
            return
        except OSError:
            time.sleep(0.2)
    shutil.rmtree(cache_dir, ignore_errors=True)


atexit.register(clear_cache)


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
