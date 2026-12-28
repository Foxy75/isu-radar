"""Local control-plane helpers for the Streamlit operations pages."""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import yaml
from dotenv import dotenv_values, set_key
from sqlalchemy import text

from pipeline.db import get_engine

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"
ENV_EXAMPLE_PATH = ROOT / ".env.example"
PORTAL_DIR = ROOT / "spiders" / "configs"

ProbeStatus = Literal["ok", "warn", "bad"]

SETTING_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "Database",
        (
            "POSTGRES_USER",
            "POSTGRES_PASSWORD",
            "POSTGRES_DB",
            "POSTGRES_HOST",
            "POSTGRES_PORT",
            "DATABASE_URL",
        ),
    ),
    (
        "Jadwal",
        (
            "CRAWL_INTERVAL_MINUTES",
            "NLP_INTERVAL_MINUTES",
            "TOPICS_CRON_HOUR",
            "TOPICS_CRON_MINUTE",
            "ALERTS_INTERVAL_MINUTES",
        ),
    ),
    (
        "Model NLP",
        (
            "EMBED_MODEL_DIR",
            "EMBED_ONNX_REPO",
            "EMBED_BATCH_SIZE",
            "NER_ONNX_REPO",
            "NER_MODEL_DIR",
            "SENTIMENT_ONNX_REPO",
            "SENTIMENT_MODEL_DIR",
            "SENTIMENT_BATCH_SIZE",
            "SENTIMENT_BACKEND",
        ),
    ),
    (
        "Topik",
        (
            "TOPICS_WINDOW_DAYS",
            "TOPICS_MIN_CLUSTER_SIZE",
            "TOPICS_N_COMPONENTS",
            "TOPICS_TOP_N_WORDS",
        ),
    ),
    (
        "Lonjakan Isu",
        (
            "ALERT_LOOKBACK_DAYS",
            "ALERT_K_STD",
            "ALERT_MIN_COUNT",
            "ALERT_COOLDOWN_HOURS",
            "ALERT_METHOD",
            "ALERT_EWMA_ALPHA",
        ),
    ),
    (
        "Word Explorer",
        (
            "WE_MIN_ARTICLES",
            "WE_MIN_WORD_LEN",
            "WE_TOP_WORDS_LIMIT",
            "WE_MAX_EXCERPTS",
            "WE_CONTEXT_CHARS",
            "WE_WHOLE_WORD",
            "WE_SORT_BY",
        ),
    ),
)
EDITABLE_ENV_KEYS: tuple[str, ...] = tuple(
    key for _group, keys in SETTING_GROUPS for key in keys
)

ENV_DEFAULTS: dict[str, str] = {
    "POSTGRES_USER": "isu_radar",
    "POSTGRES_PASSWORD": "change-me",
    "POSTGRES_DB": "isu_radar",
    "POSTGRES_HOST": "localhost",
    "POSTGRES_PORT": "5432",
    "DATABASE_URL": "postgresql+psycopg://isu_radar:change-me@localhost:5432/isu_radar",
    "CRAWL_INTERVAL_MINUTES": "60",
    "NLP_INTERVAL_MINUTES": "60",
    "TOPICS_CRON_HOUR": "2",
    "TOPICS_CRON_MINUTE": "0",
    "ALERTS_INTERVAL_MINUTES": "60",
    "EMBED_MODEL_DIR": "",
    "EMBED_ONNX_REPO": "",
    "EMBED_BATCH_SIZE": "16",
    "NER_ONNX_REPO": "",
    "NER_MODEL_DIR": "",
    "SENTIMENT_ONNX_REPO": "",
    "SENTIMENT_MODEL_DIR": "",
    "SENTIMENT_BATCH_SIZE": "32",
    "SENTIMENT_BACKEND": "onnx",
    "TOPICS_WINDOW_DAYS": "7",
    "TOPICS_MIN_CLUSTER_SIZE": "5",
    "TOPICS_N_COMPONENTS": "5",
    "TOPICS_TOP_N_WORDS": "5",
    "ALERT_LOOKBACK_DAYS": "14",
    "ALERT_K_STD": "2.0",
    "ALERT_MIN_COUNT": "5",
    "ALERT_COOLDOWN_HOURS": "24",
    "ALERT_METHOD": "zscore",
    "ALERT_EWMA_ALPHA": "0.3",
    "WE_MIN_ARTICLES": "2",
    "WE_MIN_WORD_LEN": "4",
    "WE_TOP_WORDS_LIMIT": "30",
    "WE_MAX_EXCERPTS": "3",
    "WE_CONTEXT_CHARS": "120",
    "WE_WHOLE_WORD": "false",
    "WE_SORT_BY": "hits",
}

_REQUIRED_ENV = (
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_DB",
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "DATABASE_URL",
)
_INT_BOUNDS: dict[str, tuple[int, int]] = {
    "POSTGRES_PORT": (1, 65535),
    "CRAWL_INTERVAL_MINUTES": (1, 1440),
    "NLP_INTERVAL_MINUTES": (1, 1440),
    "TOPICS_CRON_HOUR": (0, 23),
    "TOPICS_CRON_MINUTE": (0, 59),
    "ALERTS_INTERVAL_MINUTES": (1, 1440),
    "EMBED_BATCH_SIZE": (1, 256),
    "SENTIMENT_BATCH_SIZE": (1, 256),
    "TOPICS_WINDOW_DAYS": (1, 90),
    "TOPICS_MIN_CLUSTER_SIZE": (2, 100),
    "TOPICS_N_COMPONENTS": (1, 64),
    "TOPICS_TOP_N_WORDS": (1, 50),
    "ALERT_LOOKBACK_DAYS": (1, 90),
    "ALERT_MIN_COUNT": (1, 100000),
    "ALERT_COOLDOWN_HOURS": (0, 720),
    "WE_MIN_ARTICLES": (1, 1000),
    "WE_MIN_WORD_LEN": (2, 20),
    "WE_TOP_WORDS_LIMIT": (1, 200),
    "WE_MAX_EXCERPTS": (1, 20),
    "WE_CONTEXT_CHARS": (10, 1000),
}
_FLOAT_BOUNDS: dict[str, tuple[float, float]] = {
    "ALERT_K_STD": (0.0, 10.0),
    "ALERT_EWMA_ALPHA": (0.01, 1.0),
}
_BOOL_KEYS = frozenset({"WE_WHOLE_WORD"})
_ENUM_VALUES: dict[str, tuple[str, ...]] = {
    "SENTIMENT_BACKEND": ("onnx", "tfidf"),
    "ALERT_METHOD": ("zscore", "ewma"),
    "WE_SORT_BY": ("hits", "recent"),
}
_PORTAL_NAME_RE = re.compile(r"^[a-z0-9_]+$")
_WINDOWS = sys.platform == "win32"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if _WINDOWS else 0


@dataclass(frozen=True)
class Probe:
    """Result of one prerequisite or health check."""

    status: ProbeStatus
    detail: str
    fix: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "ok"


# ---------------------------------------------------------------------------
# .env read / validate / write
# ---------------------------------------------------------------------------


def read_env(path: Path | None = None) -> dict[str, str]:
    """Read .env values as strings without touching process environment."""
    target = path or ENV_PATH
    if not target.exists():
        return {}
    return {k: v for k, v in dotenv_values(target).items() if v is not None}


def env_default(key: str) -> str:
    """Return the built-in default for a setting."""
    return ENV_DEFAULTS[key]


def int_bounds(key: str) -> tuple[int, int]:
    return _INT_BOUNDS[key]


def float_bounds(key: str) -> tuple[float, float]:
    return _FLOAT_BOUNDS[key]


def enum_options(key: str) -> tuple[str, ...]:
    return _ENUM_VALUES[key]


def setting_kind(key: str) -> str:
    """Return widget kind for a setting: int, float, bool, enum, or text."""
    if key in _INT_BOUNDS:
        return "int"
    if key in _FLOAT_BOUNDS:
        return "float"
    if key in _BOOL_KEYS:
        return "bool"
    if key in _ENUM_VALUES:
        return "enum"
    return "text"


def effective_env(path: Path | None = None) -> dict[str, str]:
    """Built-in defaults overlaid with values from .env."""
    return {**ENV_DEFAULTS, **read_env(path)}


def as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    lowered = str(value).strip().lower()
    if lowered in {"true", "1", "yes", "on"}:
        return True
    if lowered in {"false", "0", "no", "off", ""}:
        return False
    return default


def validate_env_value(key: str, value: str) -> str:
    """Validate one whitelisted setting and return the cleaned value."""
    if key not in EDITABLE_ENV_KEYS:
        raise ValueError(f"Pengaturan {key!r} tidak dapat diedit dari dasbor.")
    cleaned = str(value).strip()
    if "\n" in cleaned or "\r" in cleaned:
        raise ValueError(f"{key} harus satu baris.")
    if key in _INT_BOUNDS:
        low, high = _INT_BOUNDS[key]
        try:
            number = int(cleaned)
        except ValueError as error:
            raise ValueError(f"{key} harus bilangan bulat.") from error
        if not low <= number <= high:
            raise ValueError(f"{key} harus antara {low} dan {high}.")
        return str(number)
    if key in _FLOAT_BOUNDS:
        low_f, high_f = _FLOAT_BOUNDS[key]
        try:
            number_f = float(cleaned)
        except ValueError as error:
            raise ValueError(f"{key} harus angka.") from error
        if not math.isfinite(number_f) or not low_f <= number_f <= high_f:
            raise ValueError(f"{key} harus antara {low_f} dan {high_f}.")
        return str(number_f)
    if key in _BOOL_KEYS:
        if cleaned.lower() not in {"true", "false", "1", "0", "yes", "no", "on", "off"}:
            raise ValueError(f"{key} harus true atau false.")
        return "true" if as_bool(cleaned) else "false"
    if key in _ENUM_VALUES:
        lowered = cleaned.lower()
        if lowered not in _ENUM_VALUES[key]:
            choices = ", ".join(_ENUM_VALUES[key])
            raise ValueError(f"{key} harus salah satu dari: {choices}.")
        return lowered
    if key == "DATABASE_URL":
        if not cleaned.startswith("postgresql+psycopg://"):
            raise ValueError(
                "DATABASE_URL harus diawali postgresql+psycopg://"
            )
        if "@" not in cleaned:
            raise ValueError("DATABASE_URL harus memuat user@host.")
    if key in {"POSTGRES_USER", "POSTGRES_DB", "POSTGRES_HOST"} and not cleaned:
        raise ValueError(f"{key} tidak boleh kosong.")
    return cleaned


def save_env(values: Mapping[str, str], path: Path | None = None) -> dict[str, str]:
    """Validate whitelisted values, persist them to .env, and return them."""
    target = path or ENV_PATH
    cleaned: dict[str, str] = {}
    for key, value in values.items():
        cleaned[key] = validate_env_value(key, value)
    if not target.exists():
        ensure_env_file(target)
    for key, value in cleaned.items():
        set_key(str(target), key, value, quote_mode="auto")
    return cleaned


def ensure_env_file(path: Path | None = None) -> bool:
    """Create .env from .env.example when missing. Return True if created."""
    target = path or ENV_PATH
    if target.exists():
        return False
    example = ENV_EXAMPLE_PATH
    if not example.exists():
        raise FileNotFoundError(f"{example} tidak ditemukan")
    target.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
    return True


def env_with_file_overlay(path: Path | None = None) -> dict[str, str]:
    """Environment for child processes with the latest .env values applied."""
    env = os.environ.copy()
    env.update(read_env(path))
    return env


def database_url_from_env(path: Path | None = None) -> str | None:
    """Return DATABASE_URL from .env, falling back to process environment."""
    url = read_env(path).get("DATABASE_URL") or os.getenv("DATABASE_URL")
    return url or None


def probe_env(path: Path | None = None) -> Probe:
    """Check that .env exists and its required values are valid."""
    target = path or ENV_PATH
    if not target.exists():
        return Probe(
            "bad",
            ".env tidak ditemukan.",
            "Klik Buat .env dari templat, atau salin .env.example ke .env.",
        )
    values = read_env(target)
    missing = [key for key in _REQUIRED_ENV if not values.get(key)]
    if missing:
        return Probe(
            "bad",
            f".env kekurangan kunci wajib: {', '.join(missing)}.",
            "Buka Pengaturan dan isi POSTGRES_* + DATABASE_URL.",
        )
    try:
        for key in _REQUIRED_ENV:
            validate_env_value(key, values[key])
    except ValueError as error:
        return Probe(
            "bad",
            f".env tidak valid: {error}",
            "Buka Pengaturan dan perbaiki nilai yang ditandai.",
        )
    return Probe("ok", ".env ada; DATABASE_URL dan POSTGRES_* valid.")


# ---------------------------------------------------------------------------
# Docker / subprocess probes
# ---------------------------------------------------------------------------


def find_docker_cli() -> str | None:
    """Locate the docker executable in PATH or default Docker Desktop paths."""
    found = shutil.which("docker")
    if found:
        return found
    candidates: list[Path] = []
    program_files = os.environ.get("ProgramFiles")
    local_app = os.environ.get("LOCALAPPDATA")
    if program_files:
        candidates.append(
            Path(program_files) / "Docker" / "Docker" / "resources" / "bin" / "docker.exe"
        )
    if local_app:
        candidates.append(
            Path(local_app) / "Docker" / "resources" / "bin" / "docker.exe"
        )
        candidates.append(
            Path(local_app)
            / "Programs"
            / "DockerDesktop"
            / "resources"
            / "bin"
            / "docker.exe"
        )
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def find_docker_desktop() -> Path | None:
    """Locate Docker Desktop.exe for the Start Docker button."""
    candidates: list[Path] = []
    program_files = os.environ.get("ProgramFiles")
    local_app = os.environ.get("LOCALAPPDATA")
    if program_files:
        candidates.append(
            Path(program_files) / "Docker" / "Docker" / "Docker Desktop.exe"
        )
    if local_app:
        candidates.append(Path(local_app) / "Docker" / "Docker Desktop.exe")
    cli = find_docker_cli()
    if cli:
        cli_path = Path(cli)
        if cli_path.name.lower() == "docker.exe":
            # resources/bin/docker.exe -> resources/../Docker Desktop.exe
            candidates.append(cli_path.parent.parent.parent / "Docker Desktop.exe")
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def run_capture(
    args: list[str],
    *,
    timeout: int = 15,
    env: Mapping[str, str] | None = None,
) -> tuple[int, str]:
    """Run a command with list args and capture combined output."""
    try:
        proc = subprocess.run(
            args,
            cwd=str(ROOT),
            env=dict(env) if env is not None else env_with_file_overlay(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            creationflags=_NO_WINDOW,
        )
    except FileNotFoundError:
        return 127, f"Executable tidak ditemukan: {args[0] if args else '?'}"
    except subprocess.TimeoutExpired:
        return 124, f"Perintah melewati batas waktu {timeout}s: {' '.join(args)}"
    output = "\n".join(part for part in (proc.stdout, proc.stderr) if part)
    return proc.returncode, output.strip()


def start_process(
    args: list[str],
    *,
    env: Mapping[str, str] | None = None,
) -> subprocess.Popen[str]:
    """Start a streaming child process (stdout + stderr merged)."""
    return subprocess.Popen(
        args,
        cwd=str(ROOT),
        env=dict(env) if env is not None else env_with_file_overlay(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=_NO_WINDOW,
    )


def execute_stream(
    args: list[str],
    *,
    on_line: Callable[[str], None] | None = None,
) -> tuple[int, str]:
    """Run a child process and stream each output line to ``on_line``."""
    try:
        proc = start_process(args)
    except OSError as error:
        message = f"Gagal menjalankan {args[0]}: {error}"
        if on_line:
            on_line(message)
        return 127, message
    lines: list[str] = []
    if proc.stdout is not None:
        for raw_line in proc.stdout:
            line = raw_line.rstrip("\r\n")
            lines.append(line)
            if len(lines) > 4000:
                lines = lines[-4000:]
            if on_line:
                on_line(line)
    returncode = proc.wait()
    return returncode, "\n".join(lines)


def docker_compose_args() -> list[str]:
    """Base argv for `docker compose` using the detected CLI."""
    cli = find_docker_cli() or "docker"
    return [cli, "compose"]


def start_stack() -> tuple[int, str]:
    """Start only the database service (local dashboard owns port 8501)."""
    return execute_stream([*docker_compose_args(), "up", "-d", "--wait", "db"])


def compose_service_action(service: str, action: str) -> list[str]:
    """Return argv for a whitelisted compose service action."""
    if service not in {"db", "pipeline", "dashboard"}:
        raise ValueError(f"Unknown service: {service}")
    if action not in {"up", "restart", "stop"}:
        raise ValueError(f"Unknown action: {action}")
    if action == "up":
        return [*docker_compose_args(), "up", "-d", service]
    return [*docker_compose_args(), action, service]


def start_docker_desktop() -> tuple[bool, str]:
    """Launch Docker Desktop if its executable can be found."""
    exe = find_docker_desktop()
    if exe is None:
        return (
            False,
            (
                "Executable Docker Desktop tidak ditemukan. Buka Docker Desktop "
                "manual dari menu Start, lalu klik Segarkan pemeriksaan."
            ),
        )
    try:
        subprocess.Popen(
            [str(exe)],
            cwd=str(exe.parent),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=(
                getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                if _WINDOWS
                else 0
            ),
        )
    except OSError as error:
        return False, f"Gagal menjalankan Docker Desktop: {error}"
    return (
        True,
        (
            "Docker Desktop sedang mulai. Tunggu sampai berstatus berjalan, lalu "
            "klik Segarkan pemeriksaan."
        ),
    )


def probe_docker_cli() -> Probe:
    """Check whether the docker CLI is installed."""
    cli = find_docker_cli()
    if cli:
        return Probe("ok", f"CLI Docker ditemukan: {cli}")
    return Probe(
        "bad",
        "Perintah `docker` tidak ditemukan.",
        "Pasang Docker Desktop lalu buka ulang terminal / start.bat.",
    )


def probe_docker() -> Probe:
    """Check whether the Docker daemon responds."""
    cli = find_docker_cli()
    if cli is None:
        return Probe(
            "bad",
            "DOCKER: CLI tidak ditemukan.",
            "Pasang Docker Desktop, lalu klik Segarkan pemeriksaan.",
        )
    code, output = run_capture(
        [cli, "info", "--format", "{{.ServerVersion}}"], timeout=8
    )
    first = (output.splitlines() or ["no output"])[0].strip()
    if code == 0 and output.strip():
        version = output.strip().splitlines()[-1].strip()
        return Probe("ok", f"Daemon Docker siap (server {version}).")
    if "cannot connect" in output.lower() or "error during connect" in output.lower():
        detail = "DOCKER: daemon tidak berjalan."
    else:
        detail = f"DOCKER: {first[:140]}"
    return Probe(
        "bad",
        detail,
        "Mulai Docker Desktop (tombol di bawah), tunggu sampai siap, lalu Segarkan.",
    )


def _row_first(output: str) -> str:
    return (output.strip().splitlines() or [""])[0][:180]


def probe_db(path: Path | None = None) -> Probe:
    """Check PostgreSQL connectivity using DATABASE_URL from .env."""
    url = database_url_from_env(path)
    if not url:
        return Probe(
            "bad",
            "DB: DATABASE_URL belum diatur.",
            "Buat .env dan atur DATABASE_URL di Pusat Kontrol > Pengaturan.",
        )
    engine = None
    try:
        engine = get_engine(url)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as error:  # noqa: BLE001 - probe reports any driver error
        return Probe(
            "bad",
            f"DB: {_row_first(str(error))}",
            "Mulai stack DB atau periksa DATABASE_URL.",
        )
    finally:
        if engine is not None:
            engine.dispose()
    return Probe("ok", "PostgreSQL dapat dihubungi.")


_CONTAINER_STATES = {
    "running": "berjalan",
    "exited": "berhenti",
    "created": "dibuat",
    "restarting": "mulai ulang",
    "paused": "jeda",
    "dead": "mati",
}

_CONTAINER_HEALTH = {
    "healthy": "sehat",
    "unhealthy": "tidak sehat",
    "starting": "mulai",
}


def probe_db_container() -> Probe:
    """Check the isu-radar-db container health."""
    cli = find_docker_cli()
    if cli is None:
        return Probe(
            "bad",
            "Container belum diperiksa: CLI Docker tidak ada.",
            "Pasang Docker Desktop dulu.",
        )
    code, output = run_capture(
        [
            cli,
            "inspect",
            "--format",
            "{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}",
            "isu-radar-db",
        ],
        timeout=10,
    )
    if code != 0:
        return Probe(
            "bad",
            "Container `isu-radar-db` tidak ditemukan.",
            "Klik Mulai Stack di bawah (menjalankan `docker compose up -d --wait db`).",
        )
    parts = output.strip().split("|")
    state = parts[0] if parts else ""
    health = parts[1] if len(parts) > 1 else ""
    state_label = _CONTAINER_STATES.get(state, state)
    health_label = _CONTAINER_HEALTH.get(health, health)
    detail = f"isu-radar-db: {state_label}" + (
        f" / {health_label}" if health_label else ""
    )
    if state == "running" and health in {"", "healthy"}:
        return Probe("ok", detail + ".")
    if state == "running" and health == "starting":
        return Probe(
            "warn",
            detail + ".",
            "Postgres masih mulai; tunggu beberapa detik lalu Segarkan.",
        )
    return Probe(
        "bad",
        detail + ".",
        "Klik Mulai Stack. Jika tetap gagal, jalankan `docker compose logs db` di "
        "Container & Log.",
    )


def probe_alembic(path: Path | None = None) -> Probe:
    """Compare the DB alembic revision with the repository head."""
    from alembic.config import Config
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory

    cfg = Config(str(ROOT / "alembic.ini"))
    try:
        heads = set(ScriptDirectory.from_config(cfg).get_heads())
    except Exception as error:  # noqa: BLE001
        return Probe("bad", f"Kesalahan konfigurasi Alembic: {_row_first(str(error))}", "")
    if not heads:
        return Probe("bad", "Head Alembic tidak ditemukan.", "Periksa alembic/versions.")

    url = database_url_from_env(path)
    if not url:
        return Probe("bad", "URL DB belum diatur.", "Atur DATABASE_URL di Pengaturan.")
    engine = None
    try:
        engine = get_engine(url)
        with engine.connect() as conn:
            current = set(MigrationContext.configure(conn).get_current_heads())
    except Exception as error:  # noqa: BLE001
        return Probe(
            "bad",
            f"Migrasi: {_row_first(str(error))}",
            "Mulai database dulu, lalu klik Jalankan Migrasi.",
        )
    finally:
        if engine is not None:
            engine.dispose()
    if current == heads:
        return Probe("ok", f"Skema di head: {', '.join(sorted(heads))}.")
    shown = ", ".join(sorted(current)) or "kosong"
    return Probe(
        "bad",
        f"Revisi database {shown}; head adalah {', '.join(sorted(heads))}.",
        "Klik Jalankan Migrasi (`alembic upgrade head`).",
    )


def probe_portals() -> Probe:
    """Validate every portal YAML file."""
    from spiders.config import load_config

    files = sorted(PORTAL_DIR.glob("*.yaml")) if PORTAL_DIR.exists() else []
    if not files:
        return Probe(
            "bad",
            "Tidak ada file YAML portal.",
            "Tambah portal di Pusat Kontrol > Portal.",
        )
    errors: list[str] = []
    active = 0
    for path in files:
        try:
            config = load_config(path)
            active += int(config.is_active)
        except Exception as error:  # noqa: BLE001
            errors.append(f"{path.name}: {_row_first(str(error))}")
    if errors:
        return Probe(
            "bad",
            f"{len(errors)} konfigurasi portal tidak valid: " + " | ".join(errors)[:220],
            "Perbaiki YAML di Pusat Kontrol > Portal.",
        )
    detail = f"{len(files)} konfigurasi portal valid ({active} aktif)."
    if active == 0:
        return Probe("warn", detail, "Aktifkan minimal satu portal di Pusat Kontrol > Portal.")
    return Probe("ok", detail)


def probe_model() -> Probe:
    """Check model files are available locally or in the Hugging Face cache."""
    local_dir = os.getenv("EMBED_MODEL_DIR") or read_env().get("EMBED_MODEL_DIR")
    tokenizer_candidates = ["tokenizer.json"]
    onnx_candidates = [
        "model_quantized.onnx",
        "onnx/model_quantized.onnx",
        "model.onnx",
        "onnx/model.onnx",
    ]
    if local_dir:
        base = Path(local_dir)
        has_tok = any((base / name).exists() for name in tokenizer_candidates)
        has_model = any((base / name).exists() for name in onnx_candidates)
        if has_tok and has_model:
            return Probe("ok", f"Model lokal siap: {base}.")
        return Probe(
            "bad",
            f"EMBED_MODEL_DIR diatur ke {base} tetapi file tokenizer/model tidak ada.",
            "Arahkan EMBED_MODEL_DIR ke folder berisi tokenizer.json dan file ONNX, "
            "atau kosongkan untuk memakai cache Hugging Face.",
        )
    repo = (
        os.getenv("EMBED_ONNX_REPO")
        or read_env().get("EMBED_ONNX_REPO")
        or "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    )
    try:
        from huggingface_hub import try_to_load_from_cache

        def _cached(name: str) -> bool:
            result = try_to_load_from_cache(repo, name)
            return isinstance(result, str) and bool(result)

        has_tok = _cached("tokenizer.json")
        has_model = _cached("onnx/model_quantized.onnx") or _cached(
            "onnx/model.onnx"
        )
    except Exception as error:  # noqa: BLE001
        return Probe(
            "warn",
            f"Pemeriksaan cache model tidak tersedia: {_row_first(str(error))}",
            "Klik Uji Model untuk mengambil/mengunduh model ONNX.",
        )
    if has_tok and has_model:
        return Probe("ok", f"Model tersimpan di cache: {repo}.")
    return Probe(
        "warn",
        f"Model belum ada di cache: {repo}.",
        "Klik Uji Model (butuh internet) atau atur EMBED_MODEL_DIR ke model lokal.",
    )


def probe_articles(path: Path | None = None) -> Probe:
    """Check whether the articles table has any indexed rows."""
    url = database_url_from_env(path)
    if not url:
        return Probe("bad", "URL DB belum diatur.", "Atur DATABASE_URL di Pengaturan.")
    engine = None
    try:
        engine = get_engine(url)
        with engine.connect() as conn:
            count = int(conn.execute(text("SELECT COUNT(*) FROM articles")).scalar() or 0)
    except Exception as error:  # noqa: BLE001
        return Probe(
            "bad",
            f"Artikel: {_row_first(str(error))}",
            "Selesaikan penyiapan DB dan migrasi dulu.",
        )
    finally:
        if engine is not None:
            engine.dispose()
    if count > 0:
        return Probe("ok", f"{count} artikel terindeks.")
    return Probe(
        "warn",
        "Belum ada artikel terindeks.",
        "Klik Crawl Sekarang, lalu jalankan NLP untuk sentimen/topik.",
    )


# ---------------------------------------------------------------------------
# Portal YAML management
# ---------------------------------------------------------------------------


def list_portal_names() -> list[str]:
    """Return portal config names (YAML stems) sorted."""
    if not PORTAL_DIR.exists():
        return []
    return [path.stem for path in sorted(PORTAL_DIR.glob("*.yaml"))]


def list_portal_entries() -> list[dict[str, Any]]:
    """Return every portal YAML with display name and active flag."""
    from spiders.config import load_config

    entries: list[dict[str, Any]] = []
    if not PORTAL_DIR.exists():
        return entries
    for path in sorted(PORTAL_DIR.glob("*.yaml")):
        try:
            config = load_config(path)
        except Exception:  # noqa: BLE001 - one broken YAML must not hide the rest
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            except Exception:  # noqa: BLE001 - unparsable YAML still lists its stem
                data = {}
            entries.append(
                {
                    "name": path.stem,
                    "source_name": str(data.get("source_name") or path.stem),
                    "is_active": bool(data.get("is_active", True)),
                }
            )
            continue
        entries.append(
            {
                "name": config.name,
                "source_name": config.source_name,
                "is_active": config.is_active,
            }
        )
    return entries


def portal_path(name: str) -> Path:
    """Resolve a portal YAML path with name validation."""
    if not _PORTAL_NAME_RE.match(name):
        raise ValueError("Nama portal harus huruf kecil, angka, dan garis bawah.")
    return PORTAL_DIR / f"{name}.yaml"


def read_portal_text(name: str) -> str:
    """Read raw YAML text for one portal."""
    return portal_path(name).read_text(encoding="utf-8")


def _validated_portal_data(text: str, path: Path) -> tuple[dict[str, Any], Any]:
    from spiders.config import PortalConfig

    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise TypeError("YAML harus berupa mapping (kunci: nilai).")
    model_data = dict(data)
    model_data.setdefault("config_path", path.as_posix())
    config = PortalConfig.model_validate(model_data)
    return data, config


def save_portal_yaml(name: str, text: str) -> Any:
    """Validate raw YAML text and save it verbatim (keeps comments/format)."""
    path = portal_path(name)
    _data, config = _validated_portal_data(text, path)
    path.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
    return config


def toggle_portal_active(name: str, active: bool) -> Any:
    """Flip is_active for a portal and persist the validated YAML."""
    path = portal_path(name)
    data, _config = _validated_portal_data(path.read_text(encoding="utf-8"), path)
    data["is_active"] = bool(active)
    model_data = dict(data)
    model_data.setdefault("config_path", path.as_posix())
    from spiders.config import PortalConfig

    config = PortalConfig.model_validate(model_data)
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return config


def add_portal(data: Mapping[str, Any]) -> Any:
    """Create a new portal YAML after validation."""
    from spiders.config import PortalConfig

    name = str(data.get("name") or "")
    path = portal_path(name)
    if path.exists():
        raise ValueError(f"Portal {name} sudah ada.")
    model_data = dict(data)
    model_data["config_path"] = path.as_posix()
    config = PortalConfig.model_validate(model_data)
    raw = {k: v for k, v in model_data.items() if k != "config_path"}
    PORTAL_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(raw, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return config


def add_custom_rss_portal(
    source_name: str,
    rss_url: str,
    title_selector: str = "h1",
    body_selector: str = "article p, p",
) -> Any:
    """Create an RSS portal config from a display name and feed URL."""
    label = source_name.strip()
    url = rss_url.strip()
    if not label:
        raise ValueError("Nama portal wajib diisi.")
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("URL RSS harus diawali http:// atau https://.")
    name = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
    if not name:
        raise ValueError("Nama portal harus mengandung huruf atau angka.")
    base_url = f"{parsed.scheme}://{parsed.netloc}"
    return add_portal(
        {
            "name": name,
            "source_name": label,
            "base_url": base_url,
            "start_urls": [url],
            "discovery": {"type": "rss", "urls": [url]},
            "allowed_domains": [parsed.netloc.lower().lstrip(".")],
            "selectors": {
                "title": title_selector.strip() or "h1",
                "body": body_selector.strip() or "article p, p",
            },
        }
    )


# ---------------------------------------------------------------------------
# Troubleshooting map
# ---------------------------------------------------------------------------

_TROUBLESHOOTING: list[tuple[tuple[str, ...], str, str]] = [
    (
        (
            "cannot connect to the docker daemon",
            "error during connect",
            "is the docker daemon running",
            "docker daemon not running",
        ),
        "Daemon Docker tidak berjalan.",
        (
            "Klik Mulai Docker Desktop di Pengaturan Awal. Tunggu Docker siap, "
            "lalu klik Segarkan pemeriksaan."
        ),
    ),
    (
        (
            "port is already allocated",
            "address already in use",
            "bind for 0.0.0.0",
            "ports are not available",
        ),
        "Port sudah dipakai proses lain.",
        (
            "Ubah POSTGRES_PORT di Pusat Kontrol > Pengaturan (mis. 5433) dan "
            "sesuaikan port DATABASE_URL, lalu Mulai Stack. Untuk 8501, tutup "
            "proses Streamlit lain."
        ),
    ),
    (
        ("password authentication failed",),
        "Password database tidak cocok.",
        (
            "Volume postgres_data yang ada dibuat dengan password lain. Samakan "
            "POSTGRES_PASSWORD/DATABASE_URL dengan password itu, atau reset volume "
            "dengan `docker compose down -v` (PERINGATAN: menghapus semua data lokal)."
        ),
    ),
    (
        (
            "connection refused",
            "could not connect to server",
            "server closed the connection",
            "connection to server",
        ),
        "PostgreSQL belum menerima koneksi.",
        (
            "Tunggu container db sehat (Mulai Stack), periksa Container & Log untuk "
            "`isu-radar-db`, dan pastikan POSTGRES_PORT di DATABASE_URL."
        ),
    ),
    (
        ("does not exist", "undefinedtable", "relation"),
        "Skema database belum ada atau migrasi salah.",
        "Klik Jalankan Migrasi di Pengaturan Awal, lalu Segarkan pemeriksaan.",
    ),
    (
        (
            "huggingface",
            "couldn't reach",
            "max retries exceeded",
            "unable to download",
            "certificate verify failed",
            "connectionerror",
        ),
        "Unduhan model gagal (jaringan/proxy).",
        (
            "Periksa akses internet dan ulangi Uji Model, atau unduh model ONNX + "
            "tokenizer.json manual lalu atur EMBED_MODEL_DIR di Pengaturan."
        ),
    ),
    (
        (
            "robots.txt",
            "disallowed by robots",
            "403 forbidden",
            "http 403",
            "status 403",
        ),
        "Portal menolak akses otomatis / robots.txt melarangnya.",
        (
            "Naikkan download_delay di Pusat Kontrol > Portal, pilih portal lain, "
            "atau nonaktifkan portal. Jangan lewati robots.txt."
        ),
    ),
    (
        (
            "not recognized as an internal or external command",
            "docker: command not found",
            "no such file or directory: 'docker'",
            "executable not found",
        ),
        "CLI Docker belum terpasang atau tidak ada di PATH.",
        "Pasang Docker Desktop, buka ulang terminal / start.bat, lalu coba lagi.",
    ),
    (
        ("no module named", "modulenotfounderror"),
        "Dependensi Python tidak ada di lingkungan aktif.",
        (
            "Jalankan `uv sync --extra dev` di folder proyek (langkah developer), "
            "lalu mulai ulang start.bat."
        ),
    ),
]


def troubleshoot(log_text: str) -> list[dict[str, str]]:
    """Match error output against the troubleshooting reference."""
    lowered = (log_text or "").lower()
    if not lowered.strip():
        return []
    hits: list[dict[str, str]] = []
    for patterns, cause, fix in _TROUBLESHOOTING:
        if any(pattern in lowered for pattern in patterns):
            hits.append({"cause": cause, "fix": fix})
    return hits


def troubleshooting_reference() -> list[dict[str, str]]:
    """Return the full troubleshooting reference for the UI."""
    return [{"cause": cause, "fix": fix} for _patterns, cause, fix in _TROUBLESHOOTING]
