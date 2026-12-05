"""Full-text Search page (Postgres tsvector / SQLite FTS5)."""

from __future__ import annotations

import streamlit as st

from dashboard.db import get_dashboard_engine, search_articles

st.title("Search")
q = st.text_input("Search headlines & snippets")
if q:
    engine = get_dashboard_engine()
    st.dataframe(search_articles(engine, q), use_container_width=True)
