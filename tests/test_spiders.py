"""Tests for configuration, extraction, storage, and the spider factory."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from scrapling.parser import Selector

from spiders.config import load_config
from spiders.extract import extract_links, parse_article
from spiders.portal import build_spider
from spiders.storage import save_raw_html

CONFIG_DIR = Path(__file__).parents[1] / "spiders" / "configs"


def test_portal_configs_load() -> None:
    """All three portal YAML files validate."""
    configs = {
        name: load_config(CONFIG_DIR / f"{name}.yaml")
        for name in ("kompas", "detik", "tempo")
    }

    assert configs["kompas"].source_name == "Kompas.com"
    assert configs["detik"].source_name == "Detik.com"
    assert configs["tempo"].json_ld is not None
    assert configs["tempo"].json_ld.body == "articleBody"
    assert all(config.max_articles > 0 for config in configs.values())


@pytest.mark.parametrize(
    ("name", "listing", "expected"),
    [
        (
            "kompas",
            """
            <a href="https://www.kompas.com/tren/read/2026/11/30/1/story">ok</a>
            <a href="https://www.kompas.com/tren/read/2026/11/30/1/story?source=headline">dup</a>
            <a href="https://www.kompas.com/tag/listyo">tag</a>
            <a href="https://example.com/read/2026/11/30/1/story">external</a>
            """,
            ["https://www.kompas.com/tren/read/2026/11/30/1/story"],
        ),
        (
            "detik",
            """
            <a href="https://news.detik.com/berita/d-8777040/story">ok</a>
            <a href="https://news.detik.com/berita/d-8777040/story?source=home">dup</a>
            <a href="https://news.detik.com/berita">no-id</a>
            """,
            ["https://news.detik.com/berita/d-8777040/story"],
        ),
        (
            "tempo",
            """
            <article><a href="/politik/gaji-guru-tak-layak-2307180">ok</a></article>
            <article><a href="/foto/arsip/photo-2307308">photo</a></article>
            <article><a href="https://en.tempo.co/read/2124720/story">english</a></article>
            """,
            ["https://www.tempo.co/politik/gaji-guru-tak-layak-2307180"],
        ),
    ],
)
def test_extract_links_filters_duplicates(
    name: str, listing: str, expected: list[str]
) -> None:
    """Links are absolute, de-duplicated, and filtered per portal."""
    config = load_config(CONFIG_DIR / f"{name}.yaml")
    base_url = config.start_urls[0]
    page = Selector(listing)

    assert extract_links(page, config, base_url) == expected


KOMPAS_HTML = """
<html><head>
<link rel="canonical" href="https://www.kompas.com/tren/read/2026/11/30/190000965/story">
</head><body>
<h1 class="read__title">Media Asing Soroti Pidato</h1>
<div class="read__time"><a href="https://www.kompas.com">Kompas.com</a>, 30 November 2026, 19:00 WIB</div>
<div class="read__content"><p>Paragraf satu.</p><p>Paragraf dua.</p></div>
</body></html>
"""

DETIK_HTML = """
<html><head>
<link rel="canonical" href="https://news.detik.com/berita/d-8777040/story">
</head><body>
<h1 class="detail__title">Penampakan Listyo Sigit</h1>
<div class="detail__date">Senin, 30 Nov 2026 18:16 WIB</div>
<div class="detail__body-text"><p>Paragraf satu.</p><p>SCROLL TO CONTINUE WITH CONTENT</p><p>Paragraf dua.</p></div>
</body></html>
"""

TEMPO_HTML = """
<html><head>
<link rel="canonical" href="https://www.tempo.co/politik/gaji-guru-tak-layak-2307180">
<script type="application/ld+json">
{"@type":"NewsArticle","headline":"Cerita Guru",
 "datePublished":"2026-11-30T13:15:00+07:00",
 "articleBody":"DALAM peringatan Hari Guru Nasional. Isi artikel."}
</script>
</head><body><h1>Cerita Guru Ambil Pekerjaan Sampingan</h1></body></html>
"""


@pytest.mark.parametrize(
    ("name", "html", "url", "title", "published_at"),
    [
        (
            "kompas",
            KOMPAS_HTML,
            "https://www.kompas.com/tren/read/2026/11/30/190000965/story",
            "Media Asing Soroti Pidato",
            "2026-11-30T19:00:00+07:00",
        ),
        (
            "detik",
            DETIK_HTML,
            "https://news.detik.com/berita/d-8777040/story",
            "Penampakan Listyo Sigit",
            "2026-11-30T18:16:00+07:00",
        ),
        (
            "tempo",
            TEMPO_HTML,
            "https://www.tempo.co/politik/gaji-guru-tak-layak-2307180",
            "Cerita Guru Ambil Pekerjaan Sampingan",
            "2026-11-30T13:15:00+07:00",
        ),
    ],
)
def test_parse_article(
    name: str,
    html: str,
    url: str,
    title: str,
    published_at: str,
) -> None:
    """Each portal yields normalized article fields."""
    config = load_config(CONFIG_DIR / f"{name}.yaml")
    item = parse_article(Selector(html), url, config)

    assert item is not None
    assert item["title"] == title
    assert item["url"] == url
    assert item["canonical_url"] == url
    assert item["published_at"] == published_at
    body = item["body"]
    assert body is not None
    assert "Paragraf satu" in body or "Hari Guru" in body
    assert "SCROLL TO CONTINUE" not in body


def test_build_spider_uses_config() -> None:
    """The spider factory applies portal settings to the class."""
    config = load_config(CONFIG_DIR / "kompas.yaml")
    spider_class = build_spider(config, raw_dir=Path("/tmp/raw"))

    assert spider_class.name == "kompas"
    assert spider_class.start_urls == config.start_urls
    assert spider_class.allowed_domains == set(config.allowed_domains)
    assert spider_class.robots_txt_obey is True
    assert spider_class.download_delay == config.download_delay


def test_save_raw_html(tmp_path: Path) -> None:
    """Raw HTML is written under the source directory."""
    path = save_raw_html(
        tmp_path, "kompas", "https://www.kompas.com/a", b"<html>raw</html>"
    )

    assert path.exists()
    assert path.parent == tmp_path / "kompas"
    assert path.read_bytes() == b"<html>raw</html>"


def test_run_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    """The CLI loads one config and delegates to the crawl orchestrator."""
    from spiders import run

    outcome = SimpleNamespace(
        items_found=2,
        items_new=1,
        requests=3,
        failed_requests=0,
        robots_disallowed=0,
    )

    monkeypatch.setattr(
        run, "load_config", lambda path: SimpleNamespace(name="kompas")
    )
    monkeypatch.setattr(run, "get_engine", lambda: object())
    monkeypatch.setattr(run, "create_all", lambda engine: None)
    monkeypatch.setattr(run, "get_session_factory", lambda engine: object())
    monkeypatch.setattr(
        run, "run_portal", lambda config, session_factory: outcome
    )
    monkeypatch.setattr(sys, "argv", ["run.py", "kompas"])

    assert run.main() == 0
