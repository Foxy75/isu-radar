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
    labeled_frame,
    page_banner,
    page_header,
    render_article_card,
)

page_header(
    "Daftar pantau",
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
_ENTITY_TYPES = {
    "Semua": None,
    "Tokoh": "PER",
    "Organisasi": "ORG",
    "Lokasi": "LOC",
    "Lainnya": "MISC",
}
entity_type = _ENTITY_TYPES[
    col_type.selectbox("Jenis entitas", list(_ENTITY_TYPES))
]
search_term = col_search.text_input(
    "Filter nama entitas", placeholder="mis. Pertamina, Prabowo"
)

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
        "Tidak ada entitas ditemukan",
        "Belum ada entitas bernama untuk jenis, kata kunci, atau filter portal aktif.",
    )
    st.stop()

st.subheader("Entitas Paling Banyak Disebut")
st.plotly_chart(entity_bar_chart(entities), width="stretch")

ent_options = {
    e["id"]: f"{e['canonical_name']} [{e['type']}] · {e['mentions']} sebutan"
    for e in entities
}
selected_eid = st.selectbox(
    "Periksa entitas",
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
    empty_state("Entitas tidak tersedia", "Entitas terpilih tidak dapat dimuat.")
    st.stop()

st.markdown(
    f"<div class='cr-card'>"
    f"<div class='cr-eyebrow'>DOSIER ENTITAS · {html.escape(str(ent['type']))}</div>"
    f"<div class='cr-title-lg'>{html.escape(str(ent['canonical_name']))}</div>"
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
        empty_state(
            "Belum ada data linimasa", "Tidak ada sebutan bertanggal pada filter aktif."
        )

with col_sent:
    st.subheader("Sikap Sentimen")
    sent = detail.get("sentiment") or []
    if sent:
        st.plotly_chart(sentiment_chart(sent), width="stretch")
    else:
        empty_state(
            "Belum ada data sentimen", "Belum ada artikel berskor sentimen untuk entitas ini."
        )

st.subheader("Entitas Disebut Bersamaan")
co_mentions = detail.get("co_mentions") or []
if co_mentions:
    st.dataframe(labeled_frame(pd.DataFrame(co_mentions)), width="stretch", hide_index=True)
else:
    empty_state(
        "Belum ada sebutan bersamaan", "Tidak ada entitas pendamping di jendela aktif."
    )

st.subheader("Liputan Terbaru")
articles = detail.get("articles") or []
if articles:
    for art in articles:
        render_article_card(art)
else:
    empty_state("Belum ada liputan", "Tidak ada artikel yang cocok dengan filter aktif.")
