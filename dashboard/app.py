"""IsuRadar — LangChain Quiet Control Room Streamlit entrypoint."""

from __future__ import annotations

import html
from datetime import UTC, date, datetime, timedelta

import streamlit as st
from sqlalchemy.exc import DBAPIError

from dashboard import ops
from dashboard.db import (
    get_dashboard_engine,
    load_sources,
    load_unread_alert_count,
    load_unread_alerts,
)
from dashboard.theme import apply_theme, empty_state, format_dt, status_pill

st.set_page_config(
    page_title="IsuRadar — Control Room",
    layout="wide",
    initial_sidebar_state="expanded",
)
apply_theme()

engine = None
db_ready = False
unread_count = 0
try:
    engine = get_dashboard_engine()
    unread_count = load_unread_alert_count(engine)
    db_ready = True
except Exception:  # noqa: BLE001 - dashboard must open even when DB is down
    db_ready = False

last_toasted = int(st.session_state.get("last_toasted_unread", 0))
if db_ready and unread_count > last_toasted:
    st.toast(f"{unread_count} unread spike alert(s) detected.")
if db_ready:
    st.session_state["last_toasted_unread"] = unread_count

docker_probe = ops.probe_docker()
db_probe = ops.probe_db()

with st.sidebar:
    st.markdown(
        "<div class='cr-eyebrow'>ISURADAR // MEDIA TELEMETRY</div>"
        "<div style='font-size:1.25rem;font-weight:300;letter-spacing:-0.03em;"
        "color:#f2faff;margin-bottom:0.55rem;'>Quiet Control Room</div>",
        unsafe_allow_html=True,
    )
    badge_cls = "cr-pill cr-pill-active" if unread_count > 0 else "cr-pill"
    badge_txt = f"{unread_count} SPIKE BELUM DIBACA" if unread_count else "0 BELUM DIBACA"
    st.markdown(
        f"<div style='margin-bottom:0.5rem;'><span class='{badge_cls}'>"
        f"{badge_txt}</span></div>"
        f"<div style='margin-bottom:1rem;'>"
        f"{status_pill('DOCKER', docker_probe.status, docker_probe.detail)}"
        f"{status_pill('DB', db_probe.status, db_probe.detail)}</div>",
        unsafe_allow_html=True,
    )
    if not docker_probe.ok:
        st.caption(docker_probe.fix)
    if not db_probe.ok:
        st.caption(db_probe.fix)

    window = st.selectbox(
        "Rentang waktu",
        ["Semua waktu", "7 hari terakhir", "14 hari terakhir", "30 hari terakhir", "Kustom"],
        index=0,
    )
    today = date.today()
    if window == "Semua waktu":
        st.session_state["start_date"] = None
        st.session_state["end_date"] = None
    elif window == "7 hari terakhir":
        st.session_state["start_date"] = today - timedelta(days=7)
        st.session_state["end_date"] = today
    elif window == "14 hari terakhir":
        st.session_state["start_date"] = today - timedelta(days=14)
        st.session_state["end_date"] = today
    elif window == "30 hari terakhir":
        st.session_state["start_date"] = today - timedelta(days=30)
        st.session_state["end_date"] = today
    else:
        default_start = st.session_state.get("start_date") or (
            today - timedelta(days=14)
        )
        default_end = st.session_state.get("end_date") or today
        picked = st.date_input("Rentang tanggal", value=(default_start, default_end))
        if isinstance(picked, tuple) and len(picked) == 2:
            st.session_state["start_date"] = picked[0]
            st.session_state["end_date"] = picked[1]

    available_sources: list[str] = []
    if db_ready and engine is not None:
        try:
            available_sources = load_sources(engine)
        except Exception:  # noqa: BLE001
            available_sources = []
    current_sources = [
        s for s in st.session_state.get("sources", []) if s in available_sources
    ]
    st.session_state["sources"] = st.multiselect(
        "Portal berita",
        options=available_sources,
        default=current_sources,
        placeholder="Semua portal aktif",
    )


@st.fragment(run_every=60)
def alert_status_bar() -> None:
    """Lightweight 60-second health + spike alert status strip."""
    live_docker = ops.probe_docker()
    live_db = ops.probe_db()
    live_unread = 0
    if live_db.ok:
        try:
            live_engine = get_dashboard_engine()
            live_unread = load_unread_alert_count(live_engine)
        except Exception as error:  # noqa: BLE001
            live_db = ops.Probe("bad", f"DB: {str(error)[:120]}", live_db.fix)

    prev_toasted = int(st.session_state.get("last_toasted_unread", 0))
    if live_db.ok and live_unread > prev_toasted:
        st.toast(f"{live_unread} unread spike alert(s) detected.")
    if live_db.ok:
        st.session_state["last_toasted_unread"] = live_unread

    if live_unread > 0:
        top = load_unread_alerts(get_dashboard_engine(), limit=1)
        lead = ""
        if top:
            item = top[0]
            details = item.get("details_json") or {}
            name = html.escape(
                str(details.get("name") or f"{item['subject_type']}#{item['subject_id']}")
            )
            mag = float(item.get("magnitude") or 0)
            lead = f" · TOP: {name} ({mag:.0f}) at {format_dt(item.get('detected_at'))}"
        status_html = (
            f"<span><span class='cr-dot'></span>"
            f"<strong style='color:#f2faff;'>{live_unread} UNREAD SPIKE(S)</strong>"
            f"{lead}</span>"
        )
    else:
        status_html = (
            "<span><span class='cr-dot' style='background:#2f4b68;'></span>"
            "SPIKE MONITOR · ALL CLEAR</span>"
        )

    health_html = (
        status_pill("DOCKER", live_docker.status, live_docker.detail)
        + status_pill("DB", live_db.status, live_db.detail)
    )
    stamp = datetime.now(UTC).strftime("%H:%M:%S UTC")
    st.markdown(
        f"<div class='cr-status-bar'>"
        f"<span style='display:flex;align-items:center;gap:0.25rem;"
        f"flex-wrap:wrap;'>{health_html}{status_html}</span>"
        f"<span>SYNC {stamp}</span></div>",
        unsafe_allow_html=True,
    )


alert_title = f"Lonjakan Isu ({unread_count})" if unread_count else "Lonjakan Isu"
pages = {
    "Pantau": [
        st.Page(
            "pages/overview.py",
            title="Ringkasan",
            icon=":material/radar:",
            default=True,
            url_path="overview",
        ),
        st.Page(
            "pages/alerts.py",
            title=alert_title,
            icon=":material/notifications_active:",
            url_path="alerts",
        ),
    ],
    "Eksplorasi": [
        st.Page(
            "pages/issue_explorer.py",
            title="Eksplorasi Topik",
            icon=":material/topic:",
            url_path="issues",
        ),
        st.Page(
            "pages/search.py",
            title="Cari Artikel",
            icon=":material/search:",
            url_path="search",
        ),
        st.Page(
            "pages/entity_watch.py",
            title="Pantau Entitas",
            icon=":material/hub:",
            url_path="entities",
        ),
    ],
    "Operasional": [
        st.Page(
            "pages/control.py",
            title="Pusat Kontrol",
            icon=":material/play_circle:",
            url_path="control",
        ),
        st.Page(
            "pages/scraper_health.py",
            title="Kesehatan Scraper",
            icon=":material/monitor_heart:",
            url_path="health",
        ),
        st.Page(
            "pages/setup.py",
            title="Pengaturan Awal",
            icon=":material/settings:",
            url_path="setup",
        ),
    ],
}

nav = st.navigation(pages)
alert_status_bar()
try:
    nav.run()
except DBAPIError as error:
    empty_state(
        "Database tidak tersedia",
        f"{str(error)[:200]} — Jalankan Docker dan database dari Pengaturan Awal.",
    )
    if st.button("Buka Pengaturan Awal"):
        st.switch_page("pages/setup.py")
