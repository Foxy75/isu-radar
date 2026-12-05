"""Scraper Health page."""

from __future__ import annotations

import streamlit as st

from dashboard.db import get_dashboard_engine, load_scraper_health

st.title("Scraper Health")
engine = get_dashboard_engine()
st.dataframe(load_scraper_health(engine), use_container_width=True)
