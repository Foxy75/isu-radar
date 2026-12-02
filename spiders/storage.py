"""Store raw HTML before it is parsed."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path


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
