"""Plotly chart helpers for Newsroom Radar."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from dashboard.theme import PALETTE


def topic_portal_heatmap(df: pd.DataFrame) -> go.Figure:
    if df.empty:
        return go.Figure()
    piv = df.pivot(index="topic", columns="portal", values="articles").fillna(0)
    fig = px.imshow(
        piv,
        color_continuous_scale=[[0, PALETTE["bg"]], [1, PALETTE["primary"]]],
        aspect="auto",
        labels={"color": "Articles"},
    )
    fig.update_layout(margin={"l": 10, "r": 10, "t": 20, "b": 10}, paper_bgcolor=PALETTE["surface"])
    return fig


def entity_bar_chart(df: pd.DataFrame) -> go.Figure:
    if df.empty:
        return go.Figure()
    fig = px.bar(
        df.head(15),
        x="mentions",
        y="canonical_name",
        orientation="h",
        color_discrete_sequence=[PALETTE["accent"]],
    )
    fig.update_layout(
        yaxis={"categoryorder": "total ascending"},
        margin={"l": 10, "r": 10, "t": 20, "b": 10},
        paper_bgcolor=PALETTE["surface"],
    )
    return fig
