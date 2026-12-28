"""Eksplorasi Topik: cluster topik dan Word Explorer per topik."""

from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from dashboard import ops
from dashboard.charts import daily_volume_chart, sentiment_chart
from dashboard.db import (
    get_dashboard_engine,
    load_topic_bodies,
    load_topic_detail,
    load_topics,
)
from dashboard.theme import (
    empty_state,
    get_active_filters,
    labeled_frame,
    page_banner,
    page_header,
    render_article_card,
    sentiment_label,
)
from dashboard.word_explore import (
    highlight_html,
    search_topic_articles,
    top_words,
)

page_header(
    "Topik harian",
    "Eksplorasi Topik",
    "Periksa cluster topik harian, tanda tangan kata kunci, dan liputan per portal.",
)
page_banner(
    "issues",
    "Eksplorasi Topik mengelompokkan artikel per topik. Pilih topik, lalu buka "
    "Word Explorer untuk mencari kata, melihat sorotan kemunculannya, dan membuka "
    "posisi kata di artikel asli.",
)

start_date, end_date, sources = get_active_filters()
engine = get_dashboard_engine()
topics = load_topics(engine, start_date=start_date, end_date=end_date)

if not topics:
    empty_state("Belum ada topik", "Belum ada cluster topik pada rentang tanggal aktif.")
    st.stop()

topic_options = {
    t["id"]: f"{t['label']} ({t['article_count']} · {t['created_for_date']})"
    for t in topics
}
selected_id = st.selectbox(
    "Pilih cluster topik",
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
    empty_state("Topik tidak tersedia", "Cluster topik terpilih tidak dapat dimuat.")
    st.stop()

kw_list = topic.get("keywords") or []
kw_html = " · ".join(html.escape(str(kw)) for kw in kw_list[:10])
st.markdown(
    f"<div class='cr-card'>"
    f"<div class='cr-eyebrow'>CLUSTER #{topic['id']} · {topic['created_for_date']}</div>"
    f"<div class='cr-title-lg'>{html.escape(str(topic['label']))}</div>"
    f"<div class='cr-meta'>{topic['article_count']} artikel</div>"
    f"<div>{kw_html}</div>"
    f"</div>",
    unsafe_allow_html=True,
)


def _int_value(value: str | None, fallback: int) -> int:
    try:
        return int(value) if value not in (None, "") else fallback
    except ValueError:
        return fallback


env = ops.effective_env()
we_min_articles = _int_value(env.get("WE_MIN_ARTICLES"), 2)
we_min_word_len = _int_value(env.get("WE_MIN_WORD_LEN"), 4)
we_top_limit = _int_value(env.get("WE_TOP_WORDS_LIMIT"), 30)
we_max_excerpts = _int_value(env.get("WE_MAX_EXCERPTS"), 3)
we_context_chars = _int_value(env.get("WE_CONTEXT_CHARS"), 120)
we_whole_word = ops.as_bool(env.get("WE_WHOLE_WORD"))
we_sort_by = env.get("WE_SORT_BY") if env.get("WE_SORT_BY") in ("hits", "recent") else "hits"

st.subheader("Word Explorer")
st.caption(
    "Cari kata di seluruh artikel topik ini. Kata yang sering muncul tampil lebih "
    "dulu, dan setiap kecocokan disorot seperti Ctrl+F beserta tautan ke posisi kata."
)

with st.expander("Ambang & pengaturan pencarian (tersimpan di .env)", expanded=False):
    with st.form("word_explorer_thresholds"):
        c1, c2, c3 = st.columns(3)
        f_min_articles = c1.number_input(
            "Minimal artikel muncul",
            min_value=1,
            max_value=1000,
            value=we_min_articles,
            key="we_cfg_min_articles",
        )
        f_min_word_len = c2.number_input(
            "Minimal panjang kata",
            min_value=2,
            max_value=20,
            value=we_min_word_len,
            key="we_cfg_min_word_len",
        )
        f_top_limit = c3.number_input(
            "Batas daftar kata populer",
            min_value=1,
            max_value=200,
            value=we_top_limit,
            key="we_cfg_top_limit",
        )
        c4, c5, c6 = st.columns(3)
        f_max_excerpts = c4.number_input(
            "Maks. kutipan per artikel",
            min_value=1,
            max_value=20,
            value=we_max_excerpts,
            key="we_cfg_max_excerpts",
        )
        f_context_chars = c5.number_input(
            "Radius konteks (karakter)",
            min_value=10,
            max_value=1000,
            value=we_context_chars,
            key="we_cfg_context_chars",
        )
        f_whole_word = c6.checkbox(
            "Cocokkan kata utuh",
            value=we_whole_word,
            key="we_cfg_whole_word",
        )
        f_sort_by = st.selectbox(
            "Urutkan hasil",
            ["hits", "recent"],
            index=0 if we_sort_by == "hits" else 1,
            format_func=lambda v: (
                "Paling banyak kecocokan" if v == "hits" else "Terbaru"
            ),
            key="we_cfg_sort_by",
        )
        save_thresholds = st.form_submit_button("Simpan ambang ke .env")
    if save_thresholds:
        try:
            ops.save_env(
                {
                    "WE_MIN_ARTICLES": str(int(f_min_articles)),
                    "WE_MIN_WORD_LEN": str(int(f_min_word_len)),
                    "WE_TOP_WORDS_LIMIT": str(int(f_top_limit)),
                    "WE_MAX_EXCERPTS": str(int(f_max_excerpts)),
                    "WE_CONTEXT_CHARS": str(int(f_context_chars)),
                    "WE_WHOLE_WORD": "true" if f_whole_word else "false",
                    "WE_SORT_BY": str(f_sort_by),
                }
            )
        except ValueError as error:
            st.error(str(error))
        else:
            st.success("Ambang Word Explorer disimpan ke .env.")
            st.rerun()

bodies = load_topic_bodies(
    engine,
    int(selected_id),
    start_date=start_date,
    end_date=end_date,
    sources=sources,
)
if not bodies:
    empty_state(
        "Belum ada artikel",
        "Tidak ada artikel pada topik ini yang cocok dengan filter portal aktif.",
    )
else:
    words = top_words(
        bodies,
        min_articles=we_min_articles,
        min_word_len=we_min_word_len,
        limit=we_top_limit,
    )
    if words:
        st.caption("Kata yang muncul di banyak artikel (klik untuk langsung mencari):")
        for start in range(0, len(words), 5):
            cols = st.columns(5)
            for col, item in zip(cols, words[start : start + 5], strict=False):
                if col.button(
                    f"{item['word']} · {item['articles']}",
                    key=f"we_word_{item['word']}",
                    help=f"{item['articles']} artikel · {item['occurrences']} kemunculan",
                    use_container_width=True,
                ):
                    st.session_state["we_pending_query"] = item["word"]
                    st.rerun()
    else:
        empty_state(
            "Belum ada kata populer",
            "Turunkan ambang minimal artikel atau panjang kata di panel pengaturan.",
        )

    pending = st.session_state.pop("we_pending_query", None)
    if pending:
        st.session_state["we_query"] = pending

    query = st.text_input(
        "Cari kata di artikel topik ini",
        key="we_query",
        placeholder="Contoh: efisiensi, inflasi, subsidi...",
    )
    q = query.strip()
    history_map: dict[int, list[str]] = st.session_state.setdefault("word_history", {})
    history = history_map.setdefault(int(selected_id), [])
    if q:
        if q in history:
            history.remove(q)
        history.insert(0, q)
        del history[10:]
        if history:
            st.caption("Riwayat pencarian topik ini:")
            hcols = st.columns(min(6, len(history)))
            for col, past_q in zip(hcols, history, strict=False):
                if col.button(
                    str(past_q),
                    key=f"we_hist_{selected_id}_{past_q}",
                    use_container_width=True,
                ):
                    st.session_state["we_pending_query"] = past_q
                    st.rerun()

        outcome = search_topic_articles(
            bodies,
            q,
            whole_word=we_whole_word,
            max_excerpts=we_max_excerpts,
            context_chars=we_context_chars,
            sort_by=we_sort_by,
        )
        results = outcome["results"]
        if not results:
            empty_state(
                f"Tidak ada artikel memuat '{q}'",
                "Coba kata lain, mode kata utuh, atau perlebar filter di sidebar.",
            )
        else:
            st.markdown(
                f"<div class='cr-eyebrow'>"
                f"{outcome['article_count']} ARTIKEL DARI {outcome['portal_count']} PORTAL · "
                f"{outcome['total_hits']} KEMUNCULAN '{html.escape(q)}'</div>",
                unsafe_allow_html=True,
            )
            for item in results:
                title = html.escape(str(item.get("title") or "Tanpa judul"))
                url = html.escape(str(item.get("url") or "#"), quote=True)
                portal = html.escape(str(item.get("portal") or "unknown"))
                published = html.escape(
                    str(item.get("published_at") or "")[:16].replace("T", " ")
                )
                sentiment = item.get("sentiment_label")
                sent_cls = {
                    "positive": "cr-pill cr-pill-ok",
                    "neutral": "cr-pill cr-pill-mute",
                    "negative": "cr-pill cr-pill-bad",
                }.get(str(sentiment), "cr-pill cr-pill-mute")
                sent_html = (
                    f"<span class='{sent_cls}'>"
                    f"{html.escape(sentiment_label(sentiment))}</span> · "
                    if sentiment
                    else ""
                )
                meta_html = (
                    f"{portal} · {item['hits']} kecocokan · {sent_html}{published}"
                )
                excerpt_rows = []
                for excerpt in item.get("excerpts") or []:
                    highlighted = highlight_html(excerpt["text"], q, we_whole_word)
                    frag_url = html.escape(str(excerpt.get("url") or url), quote=True)
                    excerpt_rows.append(
                        "<div class='cr-rule'></div>"
                        f"<div class='cr-snippet'>{highlighted}</div>"
                        f"<div class='cr-meta'><a class='cr-link' href='{frag_url}' "
                        "target='_blank' rel='noopener noreferrer'>"
                        "Buka posisi kata di artikel asli</a></div>"
                    )
                st.markdown(
                    f"<div class='cr-card'>"
                    f"<a class='cr-link' href='{url}' target='_blank' "
                    f"rel='noopener noreferrer'>{title}</a>"
                    f"<div class='cr-meta'>{meta_html}</div>"
                    f"{''.join(excerpt_rows)}</div>",
                    unsafe_allow_html=True,
                )

col_tl, col_sent = st.columns([1.45, 1.0])
with col_tl:
    st.subheader("Linimasa Topik")
    timeline = detail.get("timeline") or []
    if timeline:
        st.plotly_chart(
            daily_volume_chart(timeline, y_col="articles"),
            width="stretch",
        )
    else:
        empty_state("Belum ada titik linimasa", "Tidak ada artikel bertanggal pada filter aktif.")

with col_sent:
    st.subheader("Komposisi Sentimen")
    sent = detail.get("sentiment") or []
    if sent:
        st.plotly_chart(sentiment_chart(sent), width="stretch")
    else:
        empty_state("Belum ada label sentimen", "Belum ada artikel berskor untuk cluster ini.")

st.subheader("Entitas Utama")
entities = detail.get("entities") or []
if entities:
    st.dataframe(labeled_frame(pd.DataFrame(entities)), width="stretch", hide_index=True)
else:
    empty_state("Belum ada entitas tertaut", "Tidak ada entitas terekstrak di jendela topik ini.")

st.subheader("Artikel Representatif")
articles = detail.get("articles") or []
if articles:
    for art in articles:
        render_article_card(art)
else:
    empty_state(
        "Belum ada artikel",
        "Tidak ada artikel representatif yang cocok dengan filter portal aktif.",
    )
