"""IsuRadar — LangChain Quiet Control Room Streamlit entrypoint."""

from __future__ import annotations

import html
from datetime import UTC, date, datetime, timedelta

import streamlit as st

from dashboard.db import (
    get_dashboard_engine,
    load_sources,
    load_unread_alert_count,
    load_unread_alerts,
)
from dashboard.theme import apply_theme, format_dt

st.set_page_config(
    page_title="IsuRadar — Control Room",
    layout="wide",
    initial_sidebar_state="expanded",
)
apply_theme()

engine = get_dashboard_engine()
unread_count = load_unread_alert_count(engine)

last_toasted = int(st.session_state.get("last_toasted_unread", 0))
if unread_count > last_toasted:
    st.toast(f"{unread_count} unread spike alert(s) detected.")
st.session_state["last_toasted_unread"] = unread_count

with st.sidebar:
    st.markdown(
        "<div class='cr-eyebrow'>ISURADAR // MEDIA TELEMETRY</div>"
        "<div style='font-size:1.25rem;font-weight:300;letter-spacing:-0.03em;"
        "color:#f2faff;margin-bottom:0.55rem;'>Quiet Control Room</div>",
        unsafe_allow_html=True,
    )
    badge_cls = "cr-pill cr-pill-active" if unread_count > 0 else "cr-pill"
    badge_txt = f"{unread_count} UNREAD SPIKES" if unread_count else "0 UNREAD"
    st.markdown(
        f"<div style='margin-bottom:1rem;'><span class='{badge_cls}'>"
        f"{badge_txt}</span></div>",
        unsafe_allow_html=True,
    )

    window = st.selectbox(
        "Time window",
        ["All time", "Last 7 days", "Last 14 days", "Last 30 days", "Custom"],
        index=0,
    )
    today = date.today()
    if window == "All time":
        st.session_state["start_date"] = None
        st.session_state["end_date"] = None
    elif window == "Last 7 days":
        st.session_state["start_date"] = today - timedelta(days=7)
        st.session_state["end_date"] = today
    elif window == "Last 14 days":
        st.session_state["start_date"] = today - timedelta(days=14)
        st.session_state["end_date"] = today
    elif window == "Last 30 days":
        st.session_state["start_date"] = today - timedelta(days=30)
        st.session_state["end_date"] = today
    else:
        default_start = st.session_state.get("start_date") or (
            today - timedelta(days=14)
        )
        default_end = st.session_state.get("end_date") or today
        picked = st.date_input("Date range", value=(default_start, default_end))
        if isinstance(picked, tuple) and len(picked) == 2:
            st.session_state["start_date"] = picked[0]
            st.session_state["end_date"] = picked[1]

    available_sources = load_sources(engine)
    current_sources = [
        s for s in st.session_state.get("sources", []) if s in available_sources
    ]
    st.session_state["sources"] = st.multiselect(
        "Portals",
        options=available_sources,
        default=current_sources,
        placeholder="All active portals",
    )


@st.fragment(run_every=60)
def alert_status_bar() -> None:
    """Lightweight 60-second spike alert status strip."""
    live_engine = get_dashboard_engine()
    live_unread = load_unread_alert_count(live_engine)
    prev_toasted = int(st.session_state.get("last_toasted_unread", 0))
    if live_unread > prev_toasted:
        st.toast(f"{live_unread} unread spike alert(s) detected.")
    st.session_state["last_toasted_unread"] = live_unread

    if live_unread > 0:
        top = load_unread_alerts(live_engine, limit=1)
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

    stamp = datetime.now(UTC).strftime("%H:%M:%S UTC")
    st.markdown(
        f"<div class='cr-status-bar'>{status_html}<span>SYNC {stamp}</span></div>",
        unsafe_allow_html=True,
    )


alert_title = f"Alerts ({unread_count})" if unread_count else "Alerts"
pages = [
    st.Page("pages/overview.py", title="Overview", icon=":material/radar:", default=True, url_path="overview"),
    st.Page("pages/issue_explorer.py", title="Issue Explorer", icon=":material/topic:", url_path="issues"),
    st.Page("pages/entity_watch.py", title="Entity Watch", icon=":material/hub:", url_path="entities"),
    st.Page("pages/alerts.py", title=alert_title, icon=":material/notifications_active:", url_path="alerts"),
    st.Page("pages/scraper_health.py", title="Scraper Health", icon=":material/monitor_heart:", url_path="health"),
    st.Page("pages/search.py", title="Search", icon=":material/search:", url_path="search"),
]

nav = st.navigation(pages)
alert_status_bar()
nav.run()
