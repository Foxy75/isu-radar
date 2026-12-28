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
from dashboard.theme import (
    empty_state,
    format_dt,
    get_active_filters,
    page_banner,
    page_header,
)

page_header(
    "Ringkasan media",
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
    ratio = f"{mag / base:.1f} kali baseline" if base > 0 else "lonjakan baru"
    is_unread = spike.get("notified_at") is None
    status_cls = "cr-pill cr-pill-active" if is_unread else "cr-pill"
    status_lbl = "BELUM DIBACA" if is_unread else "SUDAH DITINJAU"

    top_articles = details.get("top_articles") or []
    links_html = ""
    if top_articles:
        items = []
        for art in top_articles[:3]:
            a_title = html.escape(str(art.get("title") or "Lihat sumber"))
            a_url = html.escape(str(art.get("url") or "#"), quote=True)
            items.append(
                f"<li><a class='cr-link' href='{a_url}' target='_blank' "
                f"rel='noopener noreferrer'>{a_title}</a></li>"
            )
        links_html = (
            "<div class='cr-rule'></div>"
            "<div class='cr-eyebrow'>SINYAL PEMICU</div>"
            f"<ul class='cr-list'>{''.join(items)}</ul>"
        )

    st.markdown(
        f"<div class='cr-hero'>"
        f"<div class='cr-eyebrow'>LONJAKAN AKTIF #1 · {stype}</div>"
        f"<div class='cr-hero-title'>{name}</div>"
        f"<div class='cr-meta'>"
        f"<span class='{status_cls}'>{status_lbl}</span>"
        f"{mag:.0f} artikel ({ratio}) · baseline {base:.1f} · "
        f"{html.escape(format_dt(spike.get('detected_at')))} UTC</div>"
        f"{links_html}</div>",
        unsafe_allow_html=True,
    )
else:
    empty_state(
        "Belum ada lonjakan aktif",
        "Belum ada topik atau entitas yang volumenya melonjak di luar kewajaran.",
    )

k1, k2, k3, k4 = st.columns(4)
k1.metric("Artikel", f"{metrics['articles']:,}")
k2.metric("Portal Aktif", metrics["active_sources"])
k3.metric("Topik", metrics["topics"])
k4.metric("Lonjakan Baru", metrics["unread_alerts"], help=f"{metrics['alerts']} total")

col_vol, col_sent = st.columns([1.5, 1.0])
with col_vol:
    st.subheader("Tren Volume Harian")
    vol_rows = load_daily_volume(
        engine, start_date=start_date, end_date=end_date, sources=sources
    )
    if vol_rows:
        st.plotly_chart(daily_volume_chart(vol_rows), width="stretch")
    else:
        empty_state(
            "Belum ada data volume",
            "Ubah rentang waktu di sidebar atau longgarkan filter portal.",
        )

with col_sent:
    st.subheader("Rincian Sentimen")
    sent_rows = load_sentiment_breakdown(
        engine, start_date=start_date, end_date=end_date, sources=sources
    )
    if sent_rows:
        st.plotly_chart(sentiment_chart(sent_rows), width="stretch")
    else:
        empty_state(
            "Belum ada label sentimen",
            "Belum ada artikel yang sudah diberi skor sentimen pada jendela filter ini.",
        )

st.subheader("Liputan Topik x Portal")
matrix = load_topic_portal_matrix(
    engine, start_date=start_date, end_date=end_date, sources=sources
)
if matrix:
    st.plotly_chart(topic_portal_heatmap(matrix), width="stretch")
else:
    empty_state(
        "Belum ada matriks topik",
        "Tidak ada pasangan topik dan portal untuk filter yang dipilih.",
    )
