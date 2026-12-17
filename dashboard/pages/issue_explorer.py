"""Issue Explorer page for clustered topics and representative articles."""

from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from dashboard.charts import daily_volume_chart, sentiment_chart
from dashboard.db import get_dashboard_engine, load_topic_detail, load_topics
from dashboard.theme import (
    empty_state,
    get_active_filters,
    page_header,
    render_article_card,
)

page_header(
    "TOPIC INTELLIGENCE // CLUSTERS",
    "Issue Explorer",
    "Inspect daily topic clusters, keyword signatures, and representative coverage.",
)

start_date, end_date, sources = get_active_filters()
engine = get_dashboard_engine()
topics = load_topics(engine, start_date=start_date, end_date=end_date)

if not topics:
    empty_state("No topics found", "No clustered topics exist for the active date window.")
    st.stop()

topic_options = {
    t["id"]: f"{t['label']} ({t['article_count']} · {t['created_for_date']})"
    for t in topics
}
selected_id = st.selectbox(
    "Select topic cluster",
    options=list(topic_options.keys()),
    format_func=lambda tid: topic_options[tid],
)

detail = load_topic_detail(
    engine,
    int(selected_id),
    start_date=start_date,
    end_date=end_date,
    sources=sources,
)
topic = detail.get("topic")
if not topic:
    empty_state("Topic unavailable", "Selected topic cluster could not be loaded.")
    st.stop()

kw_list = topic.get("keywords") or []
kw_html = "".join(
    f"<span class='cr-pill'>{html.escape(str(kw))}</span>" for kw in kw_list[:10]
)
st.markdown(
    f"<div class='cr-card'>"
    f"<div class='cr-eyebrow'>CLUSTER #{topic['id']} · {topic['created_for_date']}</div>"
    f"<div style='font-size:1.35rem;font-weight:300;color:#f2faff;"
    f"letter-spacing:-0.02em;margin-bottom:0.45rem;'>"
    f"{html.escape(str(topic['label']))}</div>"
    f"<div style='margin-bottom:0.45rem;'>"
    f"<span class='cr-pill cr-pill-active'>{topic['article_count']} ARTICLES</span>"
    f"{kw_html}</div></div>",
    unsafe_allow_html=True,
)

col_tl, col_sent = st.columns([1.45, 1.0])
with col_tl:
    st.subheader("Topic Timeline")
    timeline = detail.get("timeline") or []
    if timeline:
        st.plotly_chart(
            daily_volume_chart(timeline, y_col="articles"),
            width="stretch",
        )
    else:
        empty_state("No timeline points", "No dated articles match active filters.")

with col_sent:
    st.subheader("Sentiment Mix")
    sent = detail.get("sentiment") or []
    if sent:
        st.plotly_chart(sentiment_chart(sent), width="stretch")
    else:
        empty_state("No sentiment labels", "No scored articles for this cluster.")

st.subheader("Key Entities")
entities = detail.get("entities") or []
if entities:
    st.dataframe(pd.DataFrame(entities), width="stretch", hide_index=True)
else:
    empty_state("No linked entities", "No extracted entities in this topic window.")

st.subheader("Representative Articles")
articles = detail.get("articles") or []
if articles:
    for art in articles:
        render_article_card(art)
else:
    empty_state("No articles", "No representative articles match the active portal filter.")
