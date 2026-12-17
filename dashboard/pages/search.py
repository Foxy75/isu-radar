"""Full-text Search page powered by PostgreSQL tsvector."""

from __future__ import annotations

import streamlit as st

from dashboard.db import get_dashboard_engine, search_articles
from dashboard.theme import (
    empty_state,
    get_active_filters,
    page_header,
    render_article_card,
)

page_header(
    "ARCHIVE INDEX // POSTGRESQL TSVECTOR",
    "Search",
    "Full-text search across article headlines and snippets with source attribution.",
)

start_date, end_date, sources = get_active_filters()

col_q, col_sent = st.columns([3.0, 1.0])
query = col_q.text_input(
    "Search query",
    placeholder="Enter keywords (e.g. subsidi energi, inflasi pangan)...",
)
sentiment = col_sent.selectbox(
    "Sentiment",
    ["All", "positive", "neutral", "negative"],
    index=0,
)

if not query.strip():
    empty_state(
        "Ready to search",
        "Enter a query above to search indexed headlines and 240-char snippets.",
    )
    st.stop()

engine = get_dashboard_engine()
results = search_articles(
    engine,
    query,
    start_date=start_date,
    end_date=end_date,
    sources=sources,
    sentiment=sentiment,
)

if not results:
    empty_state(
        "No matching articles",
        "Try broader terms or relax the sidebar date window and portal filter.",
    )
    st.stop()

st.markdown(
    f"<div class='cr-eyebrow' style='margin-bottom:0.75rem;'>"
    f"{len(results)} MATCHING RESULT(S)</div>",
    unsafe_allow_html=True,
)
for art in results:
    render_article_card(art)
