"""Entity Watch page."""

from __future__ import annotations

import streamlit as st

from dashboard.charts import entity_bar_chart
from dashboard.db import get_dashboard_engine, load_entities

st.title("Entity Watch")
engine = get_dashboard_engine()
df = load_entities(engine)
st.plotly_chart(entity_bar_chart(df), use_container_width=True)
st.dataframe(df, use_container_width=True)
