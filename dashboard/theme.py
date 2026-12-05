"""Newsroom Radar light editorial theme."""

from __future__ import annotations

import streamlit as st

PALETTE = {
    "bg": "#FAF8F5",
    "surface": "#FFFFFF",
    "primary": "#B91C1C",
    "accent": "#0F766E",
    "text": "#1C1917",
    "muted": "#78716C",
    "border": "#E7E5E4",
}


def apply_theme() -> None:
    st.markdown(
        f"""
        <style>
        .stApp {{ background-color: {PALETTE['bg']}; color: {PALETTE['text']}; }}
        .nr-card {{
            background: {PALETTE['surface']};
            border: 1px solid {PALETTE['border']};
            border-radius: 8px;
            padding: 1rem 1.25rem;
            margin-bottom: 0.75rem;
        }}
        .nr-hero {{
            background: {PALETTE['surface']};
            border-left: 5px solid {PALETTE['primary']};
            border-radius: 8px;
            padding: 1.25rem 1.5rem;
            margin-bottom: 1rem;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )
