"""Overview page with #1 Active Spike hero, KPIs, volume trend, and heatmap."""

from __future__ import annotations

import html

import streamlit as st

from dashboard.charts import (
    daily_volume_chart,
    sentiment_chart,
    topic_portal_heatmap,
)
from dashboard.db import (
    get_dashboard_engine,
    load_daily_volume,
    load_overview_metrics,
    load_sentiment_breakdown,
    load_topic_portal_matrix,
)
from dashboard.theme import empty_state, format_dt, get_active_filters, page_banner, page_header

page_header(
    "RUANG KONTROL // TELEMETRI",
    "Ringkasan",
    "Volume liputan media Indonesia, lonjakan aktif, dan sebaran portal.",
)
page_banner(
    "overview",
    "Ringkasan menampilkan lonjakan isu teratas, jumlah artikel, distribusi portal, "
    "tren volume harian, dan komposisi sentimen.",
)

start_date, end_date, sources = get_active_filters()
engine = get_dashboard_engine()
metrics = load_overview_metrics(
    engine, start_date=start_date, end_date=end_date, sources=sources
)

spike = metrics.get("top_spike")
if spike:
    details = spike.get("details_json") or {}
    name = html.escape(
        str(details.get("name") or f"{spike['subject_type']}#{spike['subject_id']}")
    )
    stype = html.escape(str(spike.get("subject_type") or "signal").upper())
    mag = float(spike.get("magnitude") or 0)
    base = float(spike.get("baseline") or 0)
    ratio = f"{mag / base:.1f}x baseline" if base > 0 else "emerging surge"
    is_unread = spike.get("notified_at") is None
    status_cls = "cr-pill cr-pill-active" if is_unread else "cr-pill"
    status_lbl = "UNREAD" if is_unread else "ACKNOWLEDGED"

    top_articles = details.get("top_articles") or []
    links_html = ""
    if top_articles:
        items = []
        for art in top_articles[:3]:
            a_title = html.escape(str(art.get("title") or "View source"))
            a_url = html.escape(str(art.get("url") or "#"), quote=True)
            items.append(
                f"<div style='margin-top:0.25rem;'>"
                f"<a class='cr-link' href='{a_url}' target='_blank' "
                f"rel='noopener noreferrer'>{a_title}</a></div>"
            )
        links_html = (
            "<div style='margin-top:0.75rem;border-top:1px solid #1a2231;"
            "padding-top:0.55rem;'>"
            "<div class='cr-eyebrow' style='margin-bottom:0.2rem;'>"
            "TRIGGER SIGNALS</div>" + "".join(items) + "</div>"
        )

    st.markdown(
        f"<div class='cr-hero'>"
        f"<div class='cr-eyebrow'>#1 ACTIVE SPIKE · {stype}</div>"
        f"<div class='cr-hero-title'>{name}</div>"
        f"<div>"
        f"<span class='{status_cls}'>{status_lbl}</span>"
        f"<span class='cr-pill'>{mag:.0f} ARTICLES ({ratio})</span>"
        f"<span class='cr-pill'>BASELINE {base:.1f}</span>"
        f"<span class='cr-pill'>{html.escape(format_dt(spike.get('detected_at')))} UTC</span>"
        f"</div>{links_html}</div>",
        unsafe_allow_html=True,
    )
else:
    empty_state(
        "No active spikes",
        "No anomalous topic or entity surges have been flagged yet.",
    )

k1, k2, k3, k4 = st.columns(4)
k1.metric("Articles", f"{metrics['articles']:,}")
k2.metric("Active Portals", metrics["active_sources"])
k3.metric("Topics", metrics["topics"])
k4.metric("Unread Alerts", metrics["unread_alerts"], help=f"{metrics['alerts']} total")

col_vol, col_sent = st.columns([1.5, 1.0])
with col_vol:
    st.subheader("Tren Volume Harian")
    vol_rows = load_daily_volume(
        engine, start_date=start_date, end_date=end_date, sources=sources
    )
    if vol_rows:
        st.plotly_chart(daily_volume_chart(vol_rows), width="stretch")
    else:
        empty_state("No volume data", "Adjust the sidebar date window or portal filter.")

with col_sent:
    st.subheader("Rincian Sentimen")
    sent_rows = load_sentiment_breakdown(
        engine, start_date=start_date, end_date=end_date, sources=sources
    )
    if sent_rows:
        st.plotly_chart(sentiment_chart(sent_rows), width="stretch")
    else:
        empty_state("No sentiment labels", "No scored articles in the active filter window.")

st.subheader("Liputan Topik x Portal")
matrix = load_topic_portal_matrix(
    engine, start_date=start_date, end_date=end_date, sources=sources
)
if matrix:
    st.plotly_chart(topic_portal_heatmap(matrix), width="stretch")
else:
    empty_state("No topic matrix", "No topic-portal pairs found for the selected filters.")
