"""Newsroom Radar Streamlit entrypoint."""

from __future__ import annotations

import streamlit as st

from dashboard.theme import apply_theme

st.set_page_config(page_title="IsuRadar — Newsroom Radar", layout="wide")
apply_theme()

pages = [
    st.Page("pages/overview.py", title="Overview", default=True),
    st.Page("pages/issue_explorer.py", title="Issue Explorer"),
    st.Page("pages/entity_watch.py", title="Entity Watch"),
    st.Page("pages/alerts.py", title="Alerts"),
    st.Page("pages/scraper_health.py", title="Scraper Health"),
    st.Page("pages/search.py", title="Search"),
]
nav = st.navigation(pages)
nav.run()
