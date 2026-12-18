"""Scraper Health page for portal crawl diagnostics and run history."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard.db import (
    get_dashboard_engine,
    load_scraper_health,
    load_source_health_summary,
)
from dashboard.theme import empty_state, get_active_filters, page_banner, page_header

page_header(
    "TELEMETRI INGESTI // SCRAPLING",
    "Kesehatan Scraper",
    "Throughput crawl per portal, ketahanan selector, dan riwayat proses terakhir.",
)
page_banner(
    "health",
    "Kesehatan Scraper menampilkan ringkasan keberhasilan crawl per portal dan "
    "riwayat proses crawl terakhir.",
)

_, _, sources = get_active_filters()
engine = get_dashboard_engine()

summary = load_source_health_summary(engine, sources=sources)
runs = load_scraper_health(engine, sources=sources)

if not summary and not runs:
    empty_state("No crawl telemetry", "No portals or crawl runs recorded yet.")
    st.stop()

total_attempted = sum(int(r.get("pages_attempted") or 0) for r in summary)
total_ok = sum(int(r.get("pages_ok") or 0) for r in summary)
total_sel_fail = sum(int(r.get("selector_failures") or 0) for r in summary)
success_rate = (total_ok / total_attempted * 100.0) if total_attempted else 0.0

k1, k2, k3, k4 = st.columns(4)
k1.metric("Tracked Portals", len(summary))
k2.metric("Pages Attempted", f"{total_attempted:,}")
k3.metric("Fetch Success", f"{success_rate:.1f}%")
k4.metric("Selector Failures", total_sel_fail)

st.subheader("Ringkasan Kesehatan Portal")
if summary:
    sum_df = pd.DataFrame(summary)
    if "avg_latency_ms" in sum_df.columns:
        sum_df["avg_latency_ms"] = pd.to_numeric(
            sum_df["avg_latency_ms"], errors="coerce"
        ).round(1)
    st.dataframe(sum_df, width="stretch", hide_index=True)
else:
    empty_state("No portal summaries", "No sources match the active portal filter.")

st.subheader("Riwayat Crawl Terakhir")
if runs:
    runs_df = pd.DataFrame(runs)
    if "avg_latency_ms" in runs_df.columns:
        runs_df["avg_latency_ms"] = pd.to_numeric(
            runs_df["avg_latency_ms"], errors="coerce"
        ).round(1)
    st.dataframe(runs_df, width="stretch", hide_index=True)
else:
    empty_state("No recent crawl runs", "Crawl workers have not logged any runs yet.")
