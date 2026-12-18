"""Entity Watch page for tracking people, organizations, and co-mentions."""

from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from dashboard.charts import daily_volume_chart, entity_bar_chart, sentiment_chart
from dashboard.db import get_dashboard_engine, load_entities, load_entity_detail
from dashboard.theme import (
    empty_state,
    get_active_filters,
    page_banner,
    page_header,
    render_article_card,
)

page_header(
    "ENTITAS BERNAMA // DAFTAR PANTAU",
    "Pantau Entitas",
    "Lacak kecepatan sebutan, sikap sentimen, dan entitas yang muncul bersamaan.",
)
page_banner(
    "entities",
    "Pantau Entitas melacak tokoh, organisasi, dan lokasi: tren sebutan, sentimen, "
    "entitas pendamping, dan artikel terkait.",
)

start_date, end_date, sources = get_active_filters()
engine = get_dashboard_engine()

col_type, col_search = st.columns([1.0, 2.2])
entity_type = col_type.selectbox("Entity type", ["All", "PER", "ORG", "LOC", "MISC"])
search_term = col_search.text_input("Filter entity name", placeholder="e.g. Pertamina, Prabowo")

entities = load_entities(
    engine,
    start_date=start_date,
    end_date=end_date,
    sources=sources,
    entity_type=entity_type,
    search=search_term,
)
if not entities:
    empty_state(
        "No entities found",
        "No named entities match the active type, search, or portal filters.",
    )
    st.stop()

st.subheader("Entitas Paling Banyak Disebut")
st.plotly_chart(entity_bar_chart(entities), width="stretch")

ent_options = {
    e["id"]: f"{e['canonical_name']} [{e['type']}] — {e['mentions']} mentions"
    for e in entities
}
selected_eid = st.selectbox(
    "Inspect entity",
    options=list(ent_options.keys()),
    format_func=lambda eid: ent_options[eid],
)

detail = load_entity_detail(
    engine,
    int(selected_eid),
    start_date=start_date,
    end_date=end_date,
    sources=sources,
)
ent = detail.get("entity")
if not ent:
    empty_state("Entity unavailable", "Selected entity could not be loaded.")
    st.stop()

st.markdown(
    f"<div class='cr-card'>"
    f"<div class='cr-eyebrow'>ENTITY DOSSIER · {html.escape(str(ent['type']))}</div>"
    f"<div style='font-size:1.35rem;font-weight:300;color:#f2faff;"
    f"letter-spacing:-0.02em;'>{html.escape(str(ent['canonical_name']))}</div>"
    f"</div>",
    unsafe_allow_html=True,
)

col_tl, col_sent = st.columns([1.45, 1.0])
with col_tl:
    st.subheader("Linimasa Sebutan")
    timeline = detail.get("timeline") or []
    if timeline:
        st.plotly_chart(
            daily_volume_chart(timeline, y_col="mentions"),
            width="stretch",
        )
    else:
        empty_state("No timeline data", "No dated mentions match active filters.")

with col_sent:
    st.subheader("Sikap Sentimen")
    sent = detail.get("sentiment") or []
    if sent:
        st.plotly_chart(sentiment_chart(sent), width="stretch")
    else:
        empty_state("No sentiment data", "No sentiment-scored articles for this entity.")

st.subheader("Entitas Disebut Bersamaan")
co_mentions = detail.get("co_mentions") or []
if co_mentions:
    st.dataframe(pd.DataFrame(co_mentions), width="stretch", hide_index=True)
else:
    empty_state("No co-mentions", "No co-occurring entities in the filtered window.")

st.subheader("Liputan Terbaru")
articles = detail.get("articles") or []
if articles:
    for art in articles:
        render_article_card(art)
else:
    empty_state("No coverage", "No articles match the active filters.")
