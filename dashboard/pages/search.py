"""Full-text Search page powered by PostgreSQL tsvector."""

from __future__ import annotations

import streamlit as st
from sqlalchemy.exc import DBAPIError

from dashboard.db import (
    get_dashboard_engine,
    load_recent_articles,
    search_articles,
)
from dashboard.theme import (
    empty_state,
    page_banner,
    page_header,
    render_article_card,
)
from dashboard.ui_ops import render_portal_popover

page_header(
    "Arsip artikel",
    "Cari Artikel",
    "Pencarian full-text pada judul dan isi artikel lengkap dengan sumber portal.",
)
page_banner(
    "search",
    "Cari Artikel mencari kata di seluruh judul dan isi artikel memakai indeks "
    "full-text PostgreSQL.",
)

engine = get_dashboard_engine()
query = str(st.session_state.get("search_query", ""))
hero = not query.strip()

with st.form("search_form", clear_on_submit=False, border=False):
    col_q, col_btn = st.columns([6, 1], vertical_alignment="bottom")
    col_q.text_input(
        "Kata kunci pencarian",
        key="search_query",
        label_visibility="collapsed" if hero else "visible",
        placeholder="Masukkan kata kunci (mis. subsidi energi, inflasi pangan)...",
    )
    col_btn.form_submit_button("Cari", use_container_width=True, type="primary")
query = str(st.session_state.get("search_query", ""))
has_query = bool(query.strip())

col_portal, col_sent = st.columns([3.0, 1.0])
with col_portal:
    sources = render_portal_popover(engine, key_prefix="search")
with col_sent:
    sentiment = st.selectbox(
        "Sentimen",
        ["All", "positive", "neutral", "negative"],
        index=0,
        format_func=lambda s: {
            "All": "Semua",
            "positive": "Positif",
            "neutral": "Netral",
            "negative": "Negatif",
        }[s],
    )
start_date = st.session_state.get("start_date")
end_date = st.session_state.get("end_date")

try:
    if has_query:
        results = search_articles(
            engine,
            query,
            start_date=start_date,
            end_date=end_date,
            sources=sources,
            sentiment=sentiment,
        )
        heading = f"{len(results)} HASIL COCOK"
    else:
        results = load_recent_articles(
            engine,
            start_date=start_date,
            end_date=end_date,
            sources=sources,
            sentiment=sentiment,
            limit=20,
        )
        heading = f"{len(results)} ARTIKEL TERBARU"
except DBAPIError as error:
    empty_state(
        "Database tidak tersedia",
        f"{str(error)[:200]}. Jalankan database dari Pengaturan Awal.",
    )
    if st.button("Buka Pengaturan Awal", key="search_db_setup"):
        st.switch_page("pages/setup.py")
    st.stop()

if not results:
    if has_query:
        empty_state(
            "Tidak ada artikel yang cocok",
            "Coba kata kunci yang lebih umum, ejaan lain, atau longgarkan rentang "
            "tanggal dan filter portal. Anda juga bisa crawl artikel baru dari "
            "Pusat Kontrol.",
        )
    else:
        empty_state(
            "Belum ada artikel terindeks",
            "Buka Pusat Kontrol dan jalankan Crawl Sekarang untuk mengambil artikel, "
            "lalu jalankan NLP untuk sentimen dan entitas.",
        )
    if st.button("Buka Pusat Kontrol", key="search_to_control"):
        st.switch_page("pages/control.py")
    st.stop()

st.markdown(
    f"<div class='cr-eyebrow'>{heading}</div>",
    unsafe_allow_html=True,
)
for art in results:
    render_article_card(art)
