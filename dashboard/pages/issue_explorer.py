"""Issue Explorer page."""

from __future__ import annotations

import streamlit as st

from dashboard.db import get_dashboard_engine, load_topics

st.title("Issue Explorer")
engine = get_dashboard_engine()
df = load_topics(engine)
st.dataframe(df, use_container_width=True)
