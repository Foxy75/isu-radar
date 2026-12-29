"""Tests for configuration, extraction, adaptive parsing, storage, and CLI."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from scrapling.parser import Selector

from spiders.config import (
    DEFAULT_USER_AGENT,
    DiscoveryConfig,
    load_all_configs,
    load_config,
)
from spiders.extract import (
    extract_links,
    extract_rss_links,
    extract_sitemap_links,
    parse_article,
)
from spiders.portal import build_spider
from spiders.storage import clear_cache, get_cache_dir, save_raw_html

CONFIG_DIR = Path(__file__).parents[1] / "spiders" / "configs"
FIXTURES_DIR = Path(__file__).parent / "fixtures"


def test_portal_configs_load() -> None:
    """All four portal YAML files validate."""
    configs = {
        config.name: config for config in load_all_configs(CONFIG_DIR)
    }

    assert {"kompas", "detik", "tempo", "antara"} <= set(configs)
    assert configs["kompas"].source_name == "Kompas.com"
    assert configs["detik"].source_name == "Detik.com"
    assert configs["tempo"].json_ld is not None
    assert configs["tempo"].json_ld.body == "articleBody"
    assert all(config.max_articles > 0 for config in configs.values())
    assert all(config.user_agent == DEFAULT_USER_AGENT for config in configs.values())
    assert all(config.adaptive is True for config in configs.values())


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
    base_url = config.base_url
    page = Selector(listing)

    assert extract_links(page, config, base_url) == expected


def test_extract_rss_and_sitemap_links() -> None:
    """RSS and sitemap link extractors filter by domain and regex."""
    kompas = load_config(CONFIG_DIR / "kompas.yaml")
    rss_xml = (FIXTURES_DIR / "kompas_rss.xml").read_text(encoding="utf-8")
    assert extract_rss_links(rss_xml, kompas, kompas.start_urls[0]) == [
        "https://www.kompas.com/tren/read/2026/11/30/190000965/story",
        "https://www.kompas.com/tren/read/2026/11/29/100000001/old-story",
    ]

    sitemap_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://www.kompas.com/tren/read/2026/11/30/190000965/story</loc></url>
      <url><loc>https://www.kompas.com/tag/politik</loc></url>
    </urlset>"""
    assert extract_sitemap_links(sitemap_xml, kompas, kompas.base_url) == [
        "https://www.kompas.com/tren/read/2026/11/30/190000965/story",
    ]


KOMPAS_HTML = """
<html><head>
<link rel="canonical" href="https://www.kompas.com/tren/read/2026/11/30/190000965/story">
</head><body>
<h1 class="read__title">Media Asing Soroti Pidato</h1>
<div class="read__author">Budi Santoso</div>
<div class="read__time"><a href="https://www.kompas.com">Kompas.com</a>, 30 November 2026, 19:00 WIB</div>
<div class="read__content"><p>Paragraf satu.</p><p>Paragraf dua.</p></div>
</body></html>
"""

DETIK_HTML = """
<html><head>
<link rel="canonical" href="https://news.detik.com/berita/d-8777040/story">
</head><body>
<h1 class="detail__title">Penampakan Listyo Sigit</h1>
<div class="detail__author">Andi Wijaya</div>
<div class="detail__date">Senin, 30 Nov 2026 18:16 WIB</div>
<div class="detail__body-text"><p>Paragraf satu.</p><p>SCROLL TO CONTINUE WITH CONTENT</p><p>Paragraf dua.</p></div>
</body></html>
"""

TEMPO_HTML = """
<html><head>
<link rel="canonical" href="https://www.tempo.co/politik/gaji-guru-tak-layak-2307180">
<script type="application/ld+json">
{"@type":"NewsArticle","headline":"Cerita Guru",
 "author":{"@type":"Person","name":"Dewi Lestari"},
 "datePublished":"2026-11-30T13:15:00+07:00",
 "articleBody":"DALAM peringatan Hari Guru Nasional. Isi artikel."}
</script>
</head><body><h1>Cerita Guru Ambil Pekerjaan Sampingan</h1></body></html>
"""


@pytest.mark.parametrize(
    ("name", "html", "url", "title", "author", "published_at"),
    [
        (
            "kompas",
            KOMPAS_HTML,
            "https://www.kompas.com/tren/read/2026/11/30/190000965/story",
            "Media Asing Soroti Pidato",
            "Budi Santoso",
            "2026-11-30T12:00:00+00:00",
        ),
        (
            "detik",
            DETIK_HTML,
            "https://news.detik.com/berita/d-8777040/story",
            "Penampakan Listyo Sigit",
            "Andi Wijaya",
            "2026-11-30T11:16:00+00:00",
        ),
        (
            "tempo",
            TEMPO_HTML,
            "https://www.tempo.co/politik/gaji-guru-tak-layak-2307180",
            "Cerita Guru Ambil Pekerjaan Sampingan",
            "Dewi Lestari",
            "2026-11-30T06:15:00+00:00",
        ),
    ],
)
def test_parse_article(
    name: str,
    html: str,
    url: str,
    title: str,
    author: str,
    published_at: str,
) -> None:
    """Each portal yields normalized UTC article fields including author."""
    config = load_config(CONFIG_DIR / f"{name}.yaml")
    item = parse_article(Selector(html), url, config)

    assert item is not None
    assert item["title"] == title
    assert item["author"] == author
    assert item["url"] == url
    assert item["canonical_url"] == url
    assert item["published_at"] == published_at
    body = item["body"]
    assert body is not None
    assert "Paragraf satu" in body or "Hari Guru" in body
    assert "SCROLL TO CONTINUE" not in body


def test_adaptive_layout_change(tmp_path: Path) -> None:
    """Scrapling adaptive mode relocates title and body after CSS class changes."""
    config = load_config(CONFIG_DIR / "kompas.yaml")
    storage_args = {
        "storage_file": str(tmp_path / "adaptive.db"),
        "url": config.base_url,
    }

    original_html = (FIXTURES_DIR / "kompas_article.html").read_text(encoding="utf-8")
    original_page = Selector(
        original_html,
        url=config.base_url,
        adaptive=True,
        storage_args=storage_args,
    )
    first = parse_article(
        original_page,
        "https://www.kompas.com/tren/read/2026/11/30/190000965/story",
        config,
    )
    assert first is not None
    assert first["title"] == "Media Asing Soroti Pidato Presiden di Jakarta"

    changed_html = (FIXTURES_DIR / "kompas_article_relocated.html").read_text(
        encoding="utf-8"
    )
    changed_page = Selector(
        changed_html,
        url=config.base_url,
        adaptive=True,
        storage_args=storage_args,
    )
    relocated = parse_article(
        changed_page,
        "https://www.kompas.com/tren/read/2026/12/01/080000123/update",
        config,
    )
    assert relocated is not None
    assert relocated["title"] == "Media Asing Soroti Pidato Ekonomi Baru"
    assert relocated["body"] is not None
    assert "kebijakan ekonomi terbaru" in relocated["body"]


def test_fourth_portal_yaml_only(tmp_path: Path) -> None:
    """Adding a 4th portal works via YAML config only without Python edits."""
    antara = load_config(CONFIG_DIR / "antara.yaml")
    rss_xml = (FIXTURES_DIR / "antara_rss.xml").read_text(encoding="utf-8")
    links = extract_rss_links(rss_xml, antara, antara.discovery.urls[0])
    assert links == ["https://www.antaranews.com/berita/4500123/inflasi-terkendali"]

    html = (FIXTURES_DIR / "antara_article.html").read_text(encoding="utf-8")
    item = parse_article(Selector(html), links[0], antara)
    assert item is not None
    assert item["title"] == "Inflasi Nasional Terkendali Sepanjang Kuartal"
    assert item["author"] == "Siti Rahma"
    assert item["published_at"] == "2026-11-30T07:30:00+00:00"

    spider_cls = build_spider(antara, raw_dir=tmp_path / "raw", adaptive_db=tmp_path / "el.db")
    assert spider_cls.name == "antara"


def test_incremental_skip_known_urls(tmp_path: Path) -> None:
    """Spider discovery skips URLs already known before queueing requests."""
    config = load_config(CONFIG_DIR / "kompas.yaml").model_copy(
        update={
            "discovery": DiscoveryConfig(
                type="rss", urls=["https://www.kompas.com/rss"]
            ),
            "discoveries": [],
            "start_urls": ["https://www.kompas.com/rss"],
        }
    )
    known = {"https://www.kompas.com/tren/read/2026/11/30/190000965/story"}
    spider_cls = build_spider(
        config,
        raw_dir=tmp_path / "raw",
        known_urls=known,
        adaptive_db=tmp_path / "el.db",
    )
    spider = spider_cls()

    rss_bytes = (FIXTURES_DIR / "kompas_rss.xml").read_bytes()
    followed: list[str] = []

    class FakeResponse:
        status = 200
        url = config.discovery.urls[0]
        body = rss_bytes

        def follow(self, url: str, callback=None):
            followed.append(url)
            return SimpleNamespace(url=url, callback=callback)

    async def collect():
        return [req async for req in spider.parse(FakeResponse())]

    requests = asyncio.run(collect())
    assert len(requests) == 1
    assert followed == [
        "https://www.kompas.com/tren/read/2026/11/29/100000001/old-story"
    ]


def test_build_spider_uses_config(tmp_path: Path) -> None:
    """The spider factory applies portal settings and custom User-Agent."""
    config = load_config(CONFIG_DIR / "kompas.yaml")
    spider_class = build_spider(
        config, raw_dir=tmp_path / "raw", adaptive_db=tmp_path / "el.db"
    )

    assert spider_class.name == "kompas"
    assert spider_class.start_urls == config.start_urls
    assert spider_class.allowed_domains == set(config.allowed_domains)
    assert spider_class.robots_txt_obey is True
    assert spider_class.download_delay == config.download_delay
    assert spider_class.max_blocked_retries == config.max_retries


def test_portal_spider_preserves_url_and_records_latency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PortalSpider keeps article URLs intact and records latency in custom_stats."""
    from scrapling.spiders import Request, Response

    config = load_config(CONFIG_DIR / "kompas.yaml")
    spider_cls = build_spider(
        config, raw_dir=tmp_path / "raw", adaptive_db=tmp_path / "el.db"
    )
    spider = spider_cls()
    article_url = "https://www.kompas.com/tren/read/2026/11/30/190000965/story"
    html = (FIXTURES_DIR / "kompas_article.html").read_bytes()
    session = spider._session_manager.get("default")
    assert "adaptive_domain" not in session.selector_config

    async def fake_fetch(req: Request) -> Response:
        resp = Response(
            url=req.url,
            content=html,
            status=200,
            reason="OK",
            cookies={},
            headers={},
            request_headers={},
            **session.selector_config,
        )
        resp.request = req
        return resp

    async def run_check():
        spider._session_manager._sessions["default"]._is_alive = True
        monkeypatch.setattr(
            spider._session_manager._sessions["default"], "_client", object(), raising=False
        )
        req = Request(article_url, callback=spider.parse_article)
        resp = await fake_fetch(req)
        items = [item async for item in spider.parse_article(resp)]
        spider._latencies_ms.append(12.34)
        spider._engine = SimpleNamespace(
            stats=SimpleNamespace(custom_stats={})
        )
        await spider.on_close()
        return items, spider._engine.stats.custom_stats

    items, custom_stats = asyncio.run(run_check())
    assert len(items) == 1
    assert items[0]["url"] == article_url
    assert custom_stats["pages_attempted"] == 1
    assert custom_stats["pages_ok"] == 1
    assert custom_stats["avg_latency_ms"] == 12.34


def test_save_raw_html(tmp_path: Path) -> None:
    """Raw HTML is written under the source directory."""
    path = save_raw_html(
        tmp_path, "kompas", "https://www.kompas.com/a", b"<html>raw</html>"
    )

    assert path.exists()
    assert path.parent == tmp_path / "kompas"
    assert path.read_bytes() == b"<html>raw</html>"


def test_clear_cache_removes_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Clear cache removes the temporary crawl directory."""
    monkeypatch.setenv("ISURADAR_CACHE_DIR", str(tmp_path / "cache"))
    cache_dir = get_cache_dir()
    (cache_dir / "raw").mkdir(parents=True)
    (cache_dir / "raw" / "sample.html").write_text("x", encoding="utf-8")

    clear_cache()

    assert not cache_dir.exists()


def test_run_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    """The CLI loads one config or --all and delegates to crawl orchestrators."""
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
    monkeypatch.setattr(run, "get_session_factory", lambda engine: object())
    monkeypatch.setattr(
        run, "run_portal", lambda config, session_factory: outcome
    )
    monkeypatch.setattr(sys, "argv", ["run.py", "kompas"])
    assert run.main() == 0

    monkeypatch.setattr(
        run,
        "load_all_configs",
        lambda path: [SimpleNamespace(name="kompas")],
    )
    monkeypatch.setattr(
        run,
        "run_all_portals",
        lambda configs, session_factory: {"kompas": outcome},
    )
    monkeypatch.setattr(sys, "argv", ["run.py", "--all"])
    assert run.main() == 0
