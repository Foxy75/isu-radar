"""Setup & Verify page: ordered local prerequisites with one-click actions."""

from __future__ import annotations

import streamlit as st

from dashboard import ops
from dashboard.theme import page_banner, page_header, status_pill
from dashboard.ui_ops import python_args, run_action, show_last_log

_STATUS_LABEL = {"ok": "OK", "warn": "PERHATIAN", "bad": "BELUM SIAP"}


def _check_header(index: int, title: str, probe: ops.Probe) -> None:
    label = _STATUS_LABEL.get(probe.status, "CEK")
    st.markdown(
        f"**{index}. {title}** &nbsp; {status_pill(label, probe.status, probe.detail)}",
        unsafe_allow_html=True,
    )
    st.markdown(probe.detail)
    if probe.fix and probe.status != "ok":
        st.caption(f"Perbaikan: {probe.fix}")


def _flash(kind: str, message: str) -> None:
    st.session_state["ops_flash"] = (kind, message)


page_header(
    "Persiapan sistem",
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
        "Hijau = siap, kuning = sebaiknya ditindak, merah = masalah penghalang. "
        "Jalankan pemeriksaan dari atas ke bawah."
    )
with top_right:
    if st.button("Segarkan pemeriksaan", use_container_width=True):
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
    _check_header(1, "Docker CLI terdeteksi", docker_cli)
    if not docker_cli.ok:
        st.markdown(
            "Pasang [Docker Desktop](https://www.docker.com/products/docker-desktop/), "
            "lalu tutup dan buka lagi dasbor ini dengan `start.bat`."
        )

with st.container(border=True):
    _check_header(2, "Daemon Docker berjalan", docker_daemon)
    if not docker_daemon.ok and docker_cli.ok:
        if st.button("Mulai Docker Desktop", disabled=job_running):
            ok, message = ops.start_docker_desktop()
            _flash("success" if ok else "warning", message)
            st.rerun()
        st.caption("Docker Desktop bisa butuh 30-60 detik sampai siap.")

with st.container(border=True):
    _check_header(3, ".env ada dan DATABASE_URL valid", env_probe)
    col_a, col_b = st.columns(2)
    with col_a:
        if not ops.ENV_PATH.exists() and st.button("Buat .env dari templat"):
            try:
                ops.ensure_env_file()
                _flash("success", ".env dibuat dari .env.example.")
            except Exception as error:  # noqa: BLE001
                _flash("error", f"Gagal membuat .env: {error}")
            st.rerun()
    with col_b:
        if st.button("Buka Pengaturan"):
            st.switch_page("pages/control.py")

with st.container(border=True):
    _check_header(4, "Container database isu-radar-db sehat", container_probe)
    if not container_probe.ok and docker_daemon.ok:
        if st.button("Mulai Stack (db saja)", disabled=job_running):
            run_action(
                "Mulai Stack",
                [*ops.docker_compose_args(), "up", "-d", "--wait", "db"],
            )
        st.caption(
            "Hanya menyalakan container database; dasbor lokal sudah memakai port 8501."
        )

with st.container(border=True):
    _check_header(5, "Migrasi Alembic di head", migration_probe)
    if (
        not migration_probe.ok
        and db_probe.ok
        and st.button("Jalankan Migrasi", disabled=job_running)
    ):
        run_action("Jalankan Migrasi", python_args("alembic", "upgrade", "head"))

with st.container(border=True):
    _check_header(6, "Konfigurasi portal valid", portal_probe)
    if not portal_probe.ok and st.button("Buka Portal"):
        st.switch_page("pages/control.py")

with st.container(border=True):
    _check_header(7, "Model ONNX tersedia", model_probe)
    if not model_probe.ok:
        model_check = (
            "from nlp.embeddings import DEFAULT_MODEL_NAME, _resolve_model_files; "
            "print(_resolve_model_files(DEFAULT_MODEL_NAME))"
        )
        if st.button("Uji Model / Unduh", disabled=job_running):
            run_action("Uji Model", python_args("-c", model_check))
        st.caption(
            "Mengunduh model embedding ONNX saat pertama dipakai (butuh internet), "
            "atau arahkan EMBED_MODEL_DIR ke folder model lokal di Pengaturan."
        )

with st.container(border=True):
    _check_header(8, "Artikel terindeks di database", articles_probe)
    if not articles_probe.ok and db_probe.ok and migration_probe.ok:
        if st.button("Crawl Sekarang", disabled=job_running):
            run_action("Crawl Sekarang", python_args("pipeline.crawl"))
        st.caption(
            "Setelah crawl, buka Pusat Kontrol untuk menjalankan NLP (NER, "
            "sentimen, embedding), topik, dan lonjakan."
        )

st.markdown("### Pemecahan Masalah")
st.caption(
    "Pola error yang terdeteksi pada output aksi terakhir juga tampil otomatis. "
    "Cari referensi di bawah untuk masalah lain."
)
query = st.text_input(
    "Cari masalah",
    placeholder="mis. docker daemon, password, port, model, robots",
).strip().lower()
for item in ops.troubleshooting_reference():
    haystack = f"{item['cause']} {item['fix']}".lower()
    if query and query not in haystack:
        continue
    with st.expander(item["cause"]):
        st.markdown(item["fix"])
