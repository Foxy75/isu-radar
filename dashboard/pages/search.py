"""Full-text Search page powered by PostgreSQL tsvector."""

from __future__ import annotations

import streamlit as st
from sqlalchemy.exc import DBAPIError

from dashboard.db import (
    get_dashboard_engine,
    load_article_detail,
    load_recent_articles,
    search_articles,
)
from dashboard.theme import (
    empty_state,
    format_dt,
    get_active_filters,
    page_banner,
    page_header,
    render_article_card,
)

page_header(
    "INDEKS ARSIP // POSTGRESQL TSVECTOR",
    "Cari Artikel",
    "Pencarian full-text pada judul dan isi artikel lengkap dengan sumber portal.",
)
page_banner(
    "search",
    "Cari Artikel mencari kata di seluruh judul dan isi artikel memakai indeks "
    "full-text PostgreSQL.",
)

start_date, end_date, sources = get_active_filters()

col_q, col_sent = st.columns([3.0, 1.0])
query = col_q.text_input(
    "Kata kunci pencarian",
    placeholder="Masukkan kata kunci (mis. subsidi energi, inflasi pangan)...",
)
sentiment = col_sent.selectbox(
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

engine = get_dashboard_engine()
try:
    if query.strip():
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
        "Database unavailable",
        f"{str(error)[:200]} — Start the database from Setup & Verify.",
    )
    if st.button("Open Setup & Verify", key="search_db_setup"):
        st.switch_page("pages/setup.py")
    st.stop()

if not results:
    if query.strip():
        empty_state(
            "No matching articles",
            "Try broader keywords, another spelling, or relax the sidebar date "
            "window and portal filter. You can also crawl fresh articles from Control.",
        )
    else:
        empty_state(
            "No articles indexed yet",
            "Open Control and run Crawl Now to fetch articles, then run NLP for "
            "sentiment and entities.",
        )
    if st.button("Open Control — Crawl Now", key="search_to_control"):
        st.switch_page("pages/control.py")
    st.stop()

st.markdown(
    f"<div class='cr-eyebrow' style='margin-bottom:0.75rem;'>{heading}</div>",
    unsafe_allow_html=True,
)
for art in results:
    render_article_card(art)
    detail = load_article_detail(engine, int(art["id"]))
    if detail is None:
        continue
    with st.expander("Detail artikel"):
        st.markdown(f"**{detail.get('title') or 'Untitled'}**")
        meta = [
            str(detail.get("portal") or "unknown"),
            f"{format_dt(detail.get('published_at'))} UTC",
        ]
        if detail.get("sentiment_label"):
            score = detail.get("sentiment_score")
            score_txt = f" ({float(score):.2f})" if score is not None else ""
            meta.append(f"sentiment {detail['sentiment_label']!s}{score_txt}")
        st.caption(" · ".join(meta))
        if detail.get("snippet"):
            st.write(detail["snippet"])
        entities = detail.get("entities") or []
        if entities:
            names = ", ".join(
                f"{item.get('canonical_name')} ({item.get('type')})"
                for item in entities
            )
            st.caption(f"Entities: {names}")
        article_url = str(detail.get("url") or art.get("url") or "")
        if article_url:
            st.link_button("Buka artikel asli", article_url)
