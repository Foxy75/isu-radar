"""Spike Alerts page with trigger links and acknowledgment controls."""

from __future__ import annotations

import html

import streamlit as st

from dashboard.db import (
    acknowledge_alert,
    acknowledge_all_alerts,
    get_dashboard_engine,
    load_alerts,
    load_unread_alert_count,
)
from dashboard.theme import (
    empty_state,
    format_dt,
    get_active_filters,
    page_banner,
    page_header,
)

page_header(
    "Triase sinyal",
    "Lonjakan Isu",
    "Periksa lonjakan volume tidak wajar dan tandai sinyal yang sudah ditinjau.",
)
page_banner(
    "alerts",
    "Lonjakan Isu menunjukkan sinyal volume tidak wajar. Tandai sinyal yang sudah "
    "ditinjau agar tidak muncul lagi sebagai belum dibaca.",
)

start_date, end_date, _ = get_active_filters()
engine = get_dashboard_engine()
unread_total = load_unread_alert_count(engine)

col_status, _, col_ack_all = st.columns([1.2, 1.8, 1.0], vertical_alignment="bottom")
status_filter = col_status.selectbox(
    "Status sinyal",
    ["all", "unread", "acknowledged"],
    index=0,
    format_func=lambda s: {
        "all": "Semua",
        "unread": "Belum dibaca",
        "acknowledged": "Sudah ditinjau",
    }[s],
)
with col_ack_all:
    if st.button(
        "Tandai Semua Dibaca",
        type="primary",
        disabled=unread_total == 0,
        width="stretch",
    ):
        acknowledge_all_alerts(engine)
        st.session_state["last_toasted_unread"] = 0
        st.rerun()

alerts = load_alerts(
    engine, status=status_filter, start_date=start_date, end_date=end_date
)
if not alerts:
    empty_state(
        "Tidak ada lonjakan yang cocok",
        "Belum ada sinyal lonjakan untuk status dan rentang tanggal yang dipilih.",
    )
    st.stop()

for alert in alerts:
    details = alert.get("details_json") or {}
    name = html.escape(
        str(details.get("name") or f"{alert['subject_type']}#{alert['subject_id']}")
    )
    stype = html.escape(str(alert.get("subject_type") or "signal").upper())
    kind = html.escape(str(alert.get("kind") or "spike").upper())
    mag = float(alert.get("magnitude") or 0)
    base = float(alert.get("baseline") or 0)
    is_unread = alert.get("notified_at") is None
    status_cls = "cr-pill cr-pill-active" if is_unread else "cr-pill"
    status_lbl = "BELUM DIBACA" if is_unread else "SUDAH DITINJAU"

    triggers = details.get("top_articles") or []
    trigger_rows = []
    for art in triggers:
        a_title = html.escape(str(art.get("title") or "Artikel sumber"))
        a_url = html.escape(str(art.get("url") or "#"), quote=True)
        a_snip = html.escape(str(art.get("snippet") or ""))
        snip_html = f"<div class='cr-snippet'>{a_snip}</div>" if a_snip else ""
        trigger_rows.append(
            f"<li>"
            f"<a class='cr-link' href='{a_url}' target='_blank' "
            f"rel='noopener noreferrer'>{a_title}</a>{snip_html}</li>"
        )
    triggers_html = (
        "<ul class='cr-list'>" + "".join(trigger_rows) + "</ul>"
        if trigger_rows
        else "<div class='cr-meta'>Tautan artikel pemicu tidak tercatat.</div>"
    )

    st.markdown(
        f"<div class='cr-card'>"
        f"<div class='cr-eyebrow'>{stype} · {kind}</div>"
        f"<div class='cr-title'>{name}</div>"
        f"<div><span class='{status_cls}'>{status_lbl}</span></div>"
        f"<div class='cr-meta'>{mag:.0f} artikel, baseline {base:.1f} · "
        f"{html.escape(format_dt(alert.get('detected_at')))} UTC</div>"
        f"{triggers_html}</div>",
        unsafe_allow_html=True,
    )
    if is_unread and st.button(
        "Tandai dibaca",
        key=f"ack_{alert['id']}",
        type="secondary",
    ):
        acknowledge_alert(engine, int(alert["id"]))
        st.rerun()
