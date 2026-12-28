"""Offline tests for dashboard/ops.py, control helpers, and article detail."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from dashboard import ops
from dashboard.db import load_article_detail, load_recent_articles
from pipeline.models import Article, ArticleEntity, Base, Entity, Source


def test_env_read_validate_and_save(tmp_path: Path) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text(
        "POSTGRES_USER=isu_radar\nPOSTGRES_PASSWORD=change-me\n",
        encoding="utf-8",
    )
    assert ops.read_env(env_path)["POSTGRES_USER"] == "isu_radar"

    ops.save_env(
        {
            "POSTGRES_PORT": "5433",
            "DATABASE_URL": "postgresql+psycopg://u:p@localhost:5433/db",
            "CRAWL_INTERVAL_MINUTES": "30",
        },
        path=env_path,
    )
    env = ops.read_env(env_path)
    assert env["POSTGRES_PORT"] == "5433"
    assert env["CRAWL_INTERVAL_MINUTES"] == "30"
    assert env["POSTGRES_USER"] == "isu_radar"

    with pytest.raises(ValueError, match="tidak dapat diedit"):
        ops.save_env({"SECRET_KEY": "x"}, path=env_path)
    with pytest.raises(ValueError, match="antara"):
        ops.save_env({"POSTGRES_PORT": "70000"}, path=env_path)
    with pytest.raises(ValueError, match="postgresql"):
        ops.save_env({"DATABASE_URL": "mysql://bad"}, path=env_path)
    with pytest.raises(ValueError, match="satu baris"):
        ops.save_env({"POSTGRES_PASSWORD": "a\nb"}, path=env_path)

    ops.save_env(
        {
            "ALERT_K_STD": "2.5",
            "ALERT_METHOD": "ewma",
            "WE_WHOLE_WORD": "TRUE",
            "SENTIMENT_BACKEND": "tfidf",
        },
        path=env_path,
    )
    assert ops.read_env(env_path)["ALERT_K_STD"] == "2.5"
    assert ops.read_env(env_path)["WE_WHOLE_WORD"] == "true"
    assert ops.read_env(env_path)["ALERT_METHOD"] == "ewma"
    with pytest.raises(ValueError, match="antara"):
        ops.save_env({"ALERT_EWMA_ALPHA": "1.5"}, path=env_path)
    with pytest.raises(ValueError, match="salah satu dari"):
        ops.save_env({"ALERT_METHOD": "median"}, path=env_path)
    with pytest.raises(ValueError, match="true atau false"):
        ops.save_env({"WE_WHOLE_WORD": "maybe"}, path=env_path)


def test_all_settings_editable_and_env_example_in_sync() -> None:
    example_keys = set(ops.read_env(ops.ENV_EXAMPLE_PATH).keys())
    assert set(ops.EDITABLE_ENV_KEYS) <= example_keys
    assert set(ops.ENV_DEFAULTS) == set(ops.EDITABLE_ENV_KEYS)
    groups_keys = {k for _title, keys in ops.SETTING_GROUPS for k in keys}
    assert groups_keys == set(ops.EDITABLE_ENV_KEYS)
    for key in ops.EDITABLE_ENV_KEYS:
        assert ops.validate_env_value(key, ops.ENV_DEFAULTS[key]) is not None


def test_probe_env_and_ensure_env_file(tmp_path: Path) -> None:
    missing = tmp_path / ".env"
    assert ops.probe_env(missing).status == "bad"
    created = ops.ensure_env_file(missing)
    assert created is True
    assert ops.ensure_env_file(missing) is False
    env = ops.read_env(missing)
    assert ops.probe_env(missing).ok
    assert env["DATABASE_URL"].startswith("postgresql+psycopg://")


def _portal_text(name: str = "contoh") -> str:
    return f"""
name: {name}
source_name: Contoh
base_url: https://contoh.test
discovery:
  type: rss
  urls:
    - https://contoh.test/rss
allowed_domains:
  - contoh.test
max_articles: 5
download_delay: 1.5
selectors:
  title: h1
  body: article
"""


def test_portal_yaml_validate_toggle_and_add(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    portal_dir = tmp_path / "configs"
    portal_dir.mkdir()
    monkeypatch.setattr(ops, "PORTAL_DIR", portal_dir)

    valid = _portal_text("contoh")
    config = ops.save_portal_yaml("contoh", valid)
    assert config.name == "contoh"
    assert ops.list_portal_names() == ["contoh"]
    assert ops.save_portal_yaml("contoh", valid).is_active is True

    with pytest.raises(ValidationError):
        ops.save_portal_yaml("contoh", "name: contoh\nselectors:\n  title: h1\n")

    toggled = ops.toggle_portal_active("contoh", False)
    assert toggled.is_active is False
    with pytest.raises(ValueError, match="huruf kecil"):
        ops.portal_path("../evil")

    added = ops.add_portal(
        {
            "name": "baru",
            "source_name": "Baru",
            "base_url": "https://baru.test",
            "start_urls": ["https://baru.test/rss"],
            "discovery": {"type": "rss", "urls": ["https://baru.test/rss"]},
            "allowed_domains": ["baru.test"],
            "selectors": {"title": "h1", "body": "article"},
        }
    )
    assert added.name == "baru"
    assert (portal_dir / "baru.yaml").exists()
    with pytest.raises(ValueError, match="sudah ada"):
        ops.add_portal(dict(added.model_dump(), name="baru"))


def test_list_portal_entries_and_custom_rss(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    portal_dir = tmp_path / "configs"
    portal_dir.mkdir()
    monkeypatch.setattr(ops, "PORTAL_DIR", portal_dir)
    ops.save_portal_yaml("contoh", _portal_text("contoh"))
    (portal_dir / "rusak.yaml").write_text("name: [oops", encoding="utf-8")

    entries = {entry["name"]: entry for entry in ops.list_portal_entries()}
    assert entries["contoh"]["source_name"] == "Contoh"
    assert entries["contoh"]["is_active"] is True
    assert entries["rusak"]["name"] == "rusak"

    config = ops.add_custom_rss_portal("Jogja News", "https://jogjanews.com/feed")
    assert config.name == "jogja_news"
    assert config.base_url == "https://jogjanews.com"
    assert config.allowed_domains == ["jogjanews.com"]
    assert config.discovery.type == "rss"
    assert (portal_dir / "jogja_news.yaml").exists()

    with pytest.raises(ValueError, match="Nama portal"):
        ops.add_custom_rss_portal("   ", "https://jogjanews.com/feed")
    with pytest.raises(ValueError, match="http"):
        ops.add_custom_rss_portal("X", "not-a-url")


def test_docker_probes_with_mocked_subprocess(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ops, "find_docker_cli", lambda: None)
    assert ops.probe_docker_cli().status == "bad"
    assert ops.probe_docker().status == "bad"

    monkeypatch.setattr(ops, "find_docker_cli", lambda: "docker")
    monkeypatch.setattr(ops, "run_capture", lambda args, **kw: (0, "27.1.1"))
    assert ops.probe_docker().ok
    assert ops.probe_db_container().status == "bad"

    monkeypatch.setattr(ops, "run_capture", lambda args, **kw: (0, "running|healthy"))
    container = ops.probe_db_container()
    assert container.ok and "sehat" in container.detail

    monkeypatch.setattr(ops, "run_capture", lambda args, **kw: (0, "running|starting"))
    assert ops.probe_db_container().status == "warn"

    monkeypatch.setattr(
        ops, "run_capture", lambda args, **kw: (1, "Cannot connect to the Docker daemon")
    )
    daemon = ops.probe_docker()
    assert daemon.status == "bad"
    assert "DOCKER" in daemon.detail


def test_troubleshooting_map() -> None:
    assert ops.troubleshoot("") == []
    daemon = ops.troubleshoot("Cannot connect to the Docker daemon at npipe://")
    assert any("Docker Desktop" in hit["fix"] for hit in daemon)

    missing = ops.troubleshoot("'docker' is not recognized as an internal or external command")
    assert missing

    password = ops.troubleshoot("FATAL: password authentication failed for user")
    assert "data" in password[0]["fix"].lower()
    assert "volume" in password[0]["fix"].lower()

    port = ops.troubleshoot("Bind for 0.0.0.0:5432 failed: port is already allocated")
    assert port
    assert "POSTGRES_PORT" in port[0]["fix"]

    migration = ops.troubleshoot('psycopg.errors.UndefinedTable: relation "articles" does not exist')
    assert any("Jalankan Migrasi" in hit["fix"] for hit in migration)

    reference = ops.troubleshooting_reference()
    assert len(reference) >= 6
    assert all(item["cause"] and item["fix"] for item in reference)


def _article_db() -> Any:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal: sessionmaker[Session] = sessionmaker(bind=engine, expire_on_commit=False)
    with SessionLocal() as db:
        src = Source(name="kompas", base_url="https://kompas.com", is_active=True)
        db.add(src)
        db.flush()
        long_body = "Inflasi pangan " + ("x" * 300)
        old = Article(
            source_id=src.id,
            url="https://kompas.com/old",
            title="Old article",
            body="Berita lama.",
            published_at=datetime(2026, 12, 14, 10, 0, tzinfo=UTC),
            content_hash="hash-old",
        )
        new = Article(
            source_id=src.id,
            url="https://kompas.com/new",
            title="Inflasi dan Suku Bunga BI",
            body=long_body,
            published_at=datetime(2026, 12, 15, 10, 0, tzinfo=UTC),
            content_hash="hash-new",
        )
        db.add_all([old, new])
        db.flush()
        ent = Entity(canonical_name="Bank Indonesia", type="ORG")
        db.add(ent)
        db.flush()
        db.add(
            ArticleEntity(
                article_id=new.id,
                entity_id=ent.id,
                mention_text="BI",
                count=3,
            )
        )
        db.commit()
        return engine, new.id


def test_article_detail_and_recent_articles() -> None:
    engine, article_id = _article_db()

    recent = load_recent_articles(engine, limit=10)
    assert [row["title"] for row in recent] == [
        "Inflasi dan Suku Bunga BI",
        "Old article",
    ]
    assert len(recent[0]["snippet"]) <= 240
    assert recent[0]["snippet"].endswith("...")

    detail = load_article_detail(engine, article_id)
    assert detail is not None
    assert detail["portal"] == "kompas"
    assert detail["snippet"].startswith("Inflasi pangan")
    assert detail["entities"][0]["canonical_name"] == "Bank Indonesia"
    assert load_article_detail(engine, 99999) is None

    filtered = load_recent_articles(engine, sources=["kompas"], limit=1)
    assert len(filtered) == 1


def test_app_tolerates_db_down(monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.exc import OperationalError
    from streamlit.testing.v1 import AppTest

    import dashboard.db as dash_db

    monkeypatch.setattr(
        ops, "probe_docker", lambda: ops.Probe("bad", "DOCKER: daemon not running.")
    )
    monkeypatch.setattr(
        ops, "probe_db", lambda: ops.Probe("bad", "DB: connection refused.")
    )

    def _boom(database_url: str | None = None) -> Any:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    monkeypatch.setattr(dash_db, "get_dashboard_engine", _boom)
    app_path = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"
    at = AppTest.from_file(app_path, default_timeout=30)
    at.run()
    assert not at.exception
