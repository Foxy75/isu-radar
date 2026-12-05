"""Alerts page."""

from __future__ import annotations

import streamlit as st

from dashboard.db import get_dashboard_engine, load_alerts

st.title("Spike Alerts")
engine = get_dashboard_engine()
st.dataframe(load_alerts(engine), use_container_width=True)
