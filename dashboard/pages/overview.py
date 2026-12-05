"""Overview page with #1 Active Spike Hero and Topic x Portal heatmap."""

from __future__ import annotations

import json

import streamlit as st

from dashboard.charts import topic_portal_heatmap
from dashboard.db import (
    get_dashboard_engine,
    load_overview_metrics,
    load_topic_portal_matrix,
)

st.title("Newsroom Radar — Overview")
engine = get_dashboard_engine()
metrics = load_overview_metrics(engine)

c1, c2, c3 = st.columns(3)
c1.metric("Articles", metrics["articles"])
c2.metric("Topics", metrics["topics"])
c3.metric("Alerts", metrics["alerts"])

spike = metrics["top_spike"]
if spike:
    details = spike.get("details_json") or {}
    if isinstance(details, str):
        details = json.loads(details)
    name = details.get("name", f"{spike['subject_type']}#{spike['subject_id']}")
    st.markdown(
        f"<div class='nr-hero'><strong>#1 Active Spike:</strong> {name} "
        f"({spike['magnitude']:.0f} vs baseline {spike['baseline']:.1f})</div>",
        unsafe_allow_html=True,
    )
else:
    st.info("No active spikes recorded yet.")

st.subheader("Topic x Portal Coverage")
matrix = load_topic_portal_matrix(engine)
st.plotly_chart(topic_portal_heatmap(matrix), use_container_width=True)
