"""Setup & Verify page: ordered local prerequisites with one-click actions."""

from __future__ import annotations

import streamlit as st

from dashboard import ops
from dashboard.theme import page_banner, page_header, status_pill
from dashboard.ui_ops import python_args, run_action, show_last_log

_STATUS_LABEL = {"ok": "OK", "warn": "ATTENTION", "bad": "NOT READY"}


def _check_header(index: int, title: str, probe: ops.Probe) -> None:
    label = _STATUS_LABEL.get(probe.status, "CHECK")
    st.markdown(
        f"**{index}. {title}** &nbsp; {status_pill(label, probe.status, probe.detail)}",
        unsafe_allow_html=True,
    )
    st.markdown(probe.detail)
    if probe.fix and probe.status != "ok":
        st.caption(f"Fix: {probe.fix}")


def _flash(kind: str, message: str) -> None:
    st.session_state["ops_flash"] = (kind, message)


page_header(
    "OPERASIONAL LOKAL // PENGATURAN AWAL",
    "Pengaturan Awal",
    "Periksa seluruh prasyarat berurutan, jalankan Docker dan database dari sini, "
    "lalu crawl dan cari berita tanpa menyentuh baris perintah.",
)
page_banner(
    "setup",
    "Pengaturan Awal memeriksa prasyarat berurutan: Docker, database, migrasi, "
    "portal, model ONNX, dan artikel, dengan tombol perbaikan langsung.",
)

flash = st.session_state.pop("ops_flash", None)
if flash:
    kind, message = flash
    getattr(st, kind, st.info)(message)

top_left, top_right = st.columns([4, 1])
with top_left:
    st.caption(
        "Green = ready · Yellow = action recommended · Red = blocking problem. "
        "Run the checks top to bottom."
    )
with top_right:
    if st.button("Refresh checks", use_container_width=True):
        st.rerun()

show_last_log()

docker_cli = ops.probe_docker_cli()
docker_daemon = ops.probe_docker()
env_probe = ops.probe_env()
container_probe = ops.probe_db_container()
db_probe = ops.probe_db()
migration_probe = ops.probe_alembic()
portal_probe = ops.probe_portals()
model_probe = ops.probe_model()
articles_probe = ops.probe_articles()

job_running = bool(st.session_state.get("ops_job_running"))

with st.container(border=True):
    _check_header(1, "Docker CLI detected", docker_cli)
    if not docker_cli.ok:
        st.markdown(
            "Install [Docker Desktop](https://www.docker.com/products/docker-desktop/), "
            "then close and reopen this dashboard with `start.bat`."
        )

with st.container(border=True):
    _check_header(2, "Docker daemon running", docker_daemon)
    if not docker_daemon.ok and docker_cli.ok:
        if st.button("Start Docker Desktop", disabled=job_running):
            ok, message = ops.start_docker_desktop()
            _flash("success" if ok else "warning", message)
            st.rerun()
        st.caption("Docker Desktop can take 30-60 seconds to become ready.")

with st.container(border=True):
    _check_header(3, ".env exists and DATABASE_URL is valid", env_probe)
    col_a, col_b = st.columns(2)
    with col_a:
        if not ops.ENV_PATH.exists() and st.button("Create .env from template"):
            try:
                ops.ensure_env_file()
                _flash("success", ".env created from .env.example.")
            except Exception as error:  # noqa: BLE001
                _flash("error", f"Could not create .env: {error}")
            st.rerun()
    with col_b:
        if st.button("Open Settings"):
            st.switch_page("pages/control.py")

with st.container(border=True):
    _check_header(4, "Database container isu-radar-db healthy", container_probe)
    if not container_probe.ok and docker_daemon.ok:
        if st.button("Start Stack (db only)", disabled=job_running):
            run_action(
                "Start Stack",
                [*ops.docker_compose_args(), "up", "-d", "--wait", "db"],
            )
        st.caption(
            "Starts only the database container; the local dashboard already uses "
            "port 8501."
        )

with st.container(border=True):
    _check_header(5, "Alembic migrations at head", migration_probe)
    if (
        not migration_probe.ok
        and db_probe.ok
        and st.button("Run Migrations", disabled=job_running)
    ):
        run_action("Run Migrations", python_args("alembic", "upgrade", "head"))

with st.container(border=True):
    _check_header(6, "Portal configs valid", portal_probe)
    if not portal_probe.ok and st.button("Open Portals"):
        st.switch_page("pages/control.py")

with st.container(border=True):
    _check_header(7, "ONNX model available", model_probe)
    if not model_probe.ok:
        model_check = (
            "from nlp.embeddings import DEFAULT_MODEL_NAME, _resolve_model_files; "
            "print(_resolve_model_files(DEFAULT_MODEL_NAME))"
        )
        if st.button("Test Model / Download", disabled=job_running):
            run_action("Test Model", python_args("-c", model_check))
        st.caption(
            "Downloads the ONNX embedding model on first use (needs internet), "
            "or set EMBED_MODEL_DIR to a local model folder in Settings."
        )

with st.container(border=True):
    _check_header(8, "Articles indexed in database", articles_probe)
    if not articles_probe.ok and db_probe.ok and migration_probe.ok:
        if st.button("Crawl Now", disabled=job_running):
            run_action("Crawl Now", python_args("pipeline.crawl"))
        st.caption(
            "After crawling, open Control to run NLP (NER, sentiment, embeddings), "
            "topics, and alerts."
        )

st.markdown("### Troubleshooting")
st.caption(
    "Error patterns detected in the last action output are also shown automatically. "
    "Search the reference below for other problems."
)
query = st.text_input(
    "Find a problem",
    placeholder="e.g. docker daemon, password, port, model, robots",
).strip().lower()
for item in ops.troubleshooting_reference():
    haystack = f"{item['cause']} {item['fix']}".lower()
    if query and query not in haystack:
        continue
    with st.expander(item["cause"]):
        st.markdown(item["fix"])
