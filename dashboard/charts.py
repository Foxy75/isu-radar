"""Dark control-room Plotly chart helpers for Newsroom Radar."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from dashboard.theme import PALETTE, sentiment_label

_COLOR_SEQUENCE = [
    PALETTE["sky"],
    PALETTE["ok"],
    PALETTE["warn"],
    PALETTE["subtle"],
    PALETTE["sky_stroke"],
    PALETTE["bad"],
]

_Y_AXIS_TITLES = {
    "articles": "Artikel",
    "mentions": "Sebutan",
}


def _as_df(data: pd.DataFrame | Sequence[dict[str, Any]] | None) -> pd.DataFrame:
    if isinstance(data, pd.DataFrame):
        return data
    return pd.DataFrame(list(data) if data else [])


def _empty_figure(message: str = "Belum ada data pada jendela aktif") -> go.Figure:
    fig = go.Figure()
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        xaxis={"visible": False},
        yaxis={"visible": False},
        margin={"l": 16, "r": 16, "t": 24, "b": 16},
        height=260,
        annotations=[
            {
                "text": message,
                "xref": "paper",
                "yref": "paper",
                "x": 0.5,
                "y": 0.5,
                "showarrow": False,
                "font": {
                    "family": "JetBrains Mono, monospace",
                    "size": 12,
                    "color": PALETTE["subtle"],
                },
            }
        ],
    )
    return fig


def _apply_control_room_layout(fig: go.Figure, *, height: int = 320) -> go.Figure:
    axis_style = {
        "gridcolor": PALETTE["hairline"],
        "zerolinecolor": PALETTE["hairline"],
        "linecolor": PALETTE["hairline"],
        "tickfont": {
            "family": "JetBrains Mono, monospace",
            "size": 11,
            "color": PALETTE["subtle"],
        },
        "title_font": {
            "family": "JetBrains Mono, monospace",
            "size": 11,
            "color": PALETTE["subtle"],
        },
    }
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={
            "family": "Inter, sans-serif",
            "color": PALETTE["ink"],
            "size": 12,
        },
        xaxis=axis_style,
        yaxis=axis_style,
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "xanchor": "left",
            "x": 0,
            "font": {
                "family": "JetBrains Mono, monospace",
                "size": 11,
                "color": PALETTE["ink"],
            },
            "bgcolor": "rgba(0,0,0,0)",
        },
        margin={"l": 12, "r": 12, "t": 28, "b": 12},
        height=height,
    )
    return fig


def topic_portal_heatmap(
    data: pd.DataFrame | Sequence[dict[str, Any]] | None,
) -> go.Figure:
    """Render a Topic x Portal coverage heatmap."""
    df = _as_df(data)
    if df.empty:
        return _empty_figure("Belum ada data cakupan topik")
    piv = df.pivot(index="topic", columns="portal", values="articles").fillna(0)
    fig = px.imshow(
        piv,
        color_continuous_scale=[
            [0.0, PALETTE["navy"]],
            [0.45, PALETTE["sky_stroke"]],
            [1.0, PALETTE["sky"]],
        ],
        aspect="auto",
        labels={"color": "Artikel"},
    )
    _apply_control_room_layout(fig, height=max(300, min(560, 42 * len(piv) + 90)))
    fig.update_xaxes(title=None, showgrid=False)
    fig.update_yaxes(title=None, showgrid=False)
    fig.update_coloraxes(
        colorbar={
            "tickfont": {
                "family": "JetBrains Mono, monospace",
                "size": 10,
                "color": PALETTE["subtle"],
            },
            "title": {
                "font": {
                    "family": "JetBrains Mono, monospace",
                    "size": 10,
                    "color": PALETTE["subtle"],
                }
            },
        }
    )
    return fig


def entity_bar_chart(
    data: pd.DataFrame | Sequence[dict[str, Any]] | None,
) -> go.Figure:
    """Render horizontal bar chart of top mentioned entities."""
    df = _as_df(data)
    if df.empty:
        return _empty_figure("Belum ada penyebutan entitas")
    top = df.head(15)
    fig = px.bar(
        top,
        x="mentions",
        y="canonical_name",
        orientation="h",
        color="type" if "type" in top.columns else None,
        color_discrete_sequence=_COLOR_SEQUENCE,
    )
    _apply_control_room_layout(fig, height=max(280, 28 * len(top) + 90))
    fig.update_layout(yaxis={"categoryorder": "total ascending", "title": None})
    fig.update_xaxes(title="Penyebutan")
    return fig


def daily_volume_chart(
    data: pd.DataFrame | Sequence[dict[str, Any]] | None,
    *,
    y_col: str = "articles",
) -> go.Figure:
    """Render daily volume trend (grouped by portal when present)."""
    df = _as_df(data)
    if df.empty:
        return _empty_figure("Belum ada data volume harian")
    if "portal" in df.columns:
        fig = px.line(
            df,
            x="day",
            y=y_col,
            color="portal",
            markers=True,
            color_discrete_sequence=_COLOR_SEQUENCE,
        )
    else:
        fig = px.area(
            df,
            x="day",
            y=y_col,
            markers=True,
            color_discrete_sequence=[PALETTE["sky"]],
        )
        fig.update_traces(
            line={"color": PALETTE["sky"], "width": 2},
            fillcolor="rgba(76, 154, 255, 0.15)",
        )
    _apply_control_room_layout(fig, height=300)
    fig.update_xaxes(title=None)
    fig.update_yaxes(title=_Y_AXIS_TITLES.get(y_col, "Artikel"))
    return fig


def sentiment_chart(
    data: pd.DataFrame | Sequence[dict[str, Any]] | None,
) -> go.Figure:
    """Render sentiment breakdown bar chart."""
    df = _as_df(data)
    if df.empty:
        return _empty_figure("Belum ada data sentimen")
    color_map = {
        "positive": PALETTE["ok"],
        "neutral": PALETTE["muted"],
        "negative": PALETTE["bad"],
    }
    colors = [color_map.get(str(lbl).lower(), PALETTE["muted"]) for lbl in df["label"]]
    fig = go.Figure(
        data=[
            go.Bar(
                x=[sentiment_label(lbl) for lbl in df["label"]],
                y=df["count"],
                marker={"color": colors, "line": {"width": 0}},
            )
        ]
    )
    _apply_control_room_layout(fig, height=300)
    fig.update_xaxes(title=None, showgrid=False)
    fig.update_yaxes(title="Artikel")
    return fig
