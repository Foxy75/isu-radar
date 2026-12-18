"""LangChain Quiet Control Room theme and shared UI primitives."""

from __future__ import annotations

import html
from datetime import date
from typing import Any

import streamlit as st

PALETTE: dict[str, str] = {
    "canvas": "#030710",
    "canvas_alt": "#05070b",
    "navy": "#0d1322",
    "slate": "#161f34",
    "input_navy": "#0e1628",
    "chip": "#0b1018",
    "ink": "#cce9ff",
    "ice": "#f2faff",
    "sky": "#7fc8ff",
    "sky_stroke": "#99d3ff",
    "azure": "#006ddd",
    "primary_fill": "#e5f4ff",
    "ghost_border": "#2f4b68",
    "hairline": "#262c36",
    "hairline_soft": "#1a2231",
    "muted": "#9a9c9f",
    "subtle": "#8b96a8",
    # Compatibility aliases
    "bg": "#030710",
    "surface": "#0d1322",
    "primary": "#006ddd",
    "accent": "#7fc8ff",
    "text": "#cce9ff",
    "border": "#262c36",
}

_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@200;300;400;500&family=JetBrains+Mono:wght@400;500&display=swap');

:root {{
    --cr-canvas: {PALETTE['canvas']};
    --cr-canvas-alt: {PALETTE['canvas_alt']};
    --cr-navy: {PALETTE['navy']};
    --cr-slate: {PALETTE['slate']};
    --cr-input: {PALETTE['input_navy']};
    --cr-chip: {PALETTE['chip']};
    --cr-ink: {PALETTE['ink']};
    --cr-ice: {PALETTE['ice']};
    --cr-sky: {PALETTE['sky']};
    --cr-sky-stroke: {PALETTE['sky_stroke']};
    --cr-azure: {PALETTE['azure']};
    --cr-hairline: {PALETTE['hairline']};
    --cr-hairline-soft: {PALETTE['hairline_soft']};
    --cr-muted: {PALETTE['muted']};
    --cr-subtle: {PALETTE['subtle']};
    --cr-font-sans: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    --cr-font-mono: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace;
}}

html, body, .stApp {{
    background-color: var(--cr-canvas);
    background-image: radial-gradient(
        ellipse 75% 40% at 50% -8%,
        rgba(0, 109, 221, 0.14),
        transparent 70%
    );
    color: var(--cr-ink);
    font-family: var(--cr-font-sans);
}}

[data-testid="stHeader"] {{
    background: rgba(3, 7, 16, 0.72);
    backdrop-filter: blur(12px);
    border-bottom: 1px solid var(--cr-hairline-soft);
}}

[data-testid="stSidebar"] {{
    background-color: var(--cr-canvas-alt);
    border-right: 1px solid var(--cr-hairline-soft);
}}

[data-testid="stSidebar"] label,
[data-testid="stSidebarNavLink"] {{
    font-family: var(--cr-font-mono) !important;
}}

[data-testid="stSidebarNavLink"] {{
    border-radius: 6.75px;
    color: var(--cr-subtle);
    font-size: 0.82rem;
    letter-spacing: 0.02em;
    padding: 0.45rem 0.75rem;
    border-left: 2px solid transparent;
}}

[data-testid="stSidebarNavLink"]:hover {{
    background: var(--cr-navy);
    color: var(--cr-ink);
}}

[data-testid="stSidebarNavLink"][aria-current="page"] {{
    background: var(--cr-slate);
    color: var(--cr-ice);
    border-left: 2px solid var(--cr-azure);
}}

h1, h2, h3 {{
    font-family: var(--cr-font-sans) !important;
    font-weight: 200 !important;
    letter-spacing: -0.03em !important;
    color: var(--cr-sky) !important;
}}

[data-testid="stMetric"] {{
    background: var(--cr-navy);
    border: 1px solid var(--cr-hairline-soft);
    border-radius: 18px;
    padding: 1rem 1.2rem;
}}

[data-testid="stMetricLabel"] {{
    font-family: var(--cr-font-mono) !important;
    font-size: 0.72rem !important;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--cr-subtle) !important;
}}

[data-testid="stMetricValue"] {{
    font-family: var(--cr-font-sans) !important;
    font-weight: 300 !important;
    letter-spacing: -0.03em;
    color: var(--cr-ice) !important;
}}

[data-testid="stBaseButton-primary"] button,
button[kind="primary"] {{
    background-color: {PALETTE['primary_fill']} !important;
    color: {PALETTE['canvas']} !important;
    border: 1px solid {PALETTE['primary_fill']} !important;
    border-radius: 6.75px !important;
    font-family: var(--cr-font-mono) !important;
    font-size: 0.8rem !important;
    box-shadow: none !important;
}}

[data-testid="stBaseButton-primary"] button:hover,
button[kind="primary"]:hover {{
    background-color: var(--cr-sky) !important;
    border-color: var(--cr-sky) !important;
}}

[data-testid="stBaseButton-secondary"] button,
button[kind="secondary"] {{
    background-color: transparent !important;
    color: var(--cr-ink) !important;
    border: 1px solid {PALETTE['ghost_border']} !important;
    border-radius: 6.75px !important;
    font-family: var(--cr-font-mono) !important;
    font-size: 0.8rem !important;
    box-shadow: none !important;
}}

[data-testid="stBaseButton-secondary"] button:hover,
button[kind="secondary"]:hover {{
    background-color: var(--cr-slate) !important;
    border-color: var(--cr-sky-stroke) !important;
}}

[data-testid="stTextInput"] input,
[data-testid="stDateInput"] input,
[data-baseweb="select"] > div {{
    background-color: var(--cr-input) !important;
    color: var(--cr-ink) !important;
    border: 1px solid var(--cr-hairline) !important;
    border-radius: 6.75px !important;
    font-family: var(--cr-font-mono) !important;
}}

[data-baseweb="tag"] {{
    background-color: var(--cr-chip) !important;
    border: 1px solid {PALETTE['ghost_border']} !important;
    border-radius: 9999px !important;
    color: var(--cr-ink) !important;
    font-family: var(--cr-font-mono) !important;
}}

[data-testid="stWidgetLabel"] p {{
    font-family: var(--cr-font-mono) !important;
    font-size: 0.76rem !important;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    color: var(--cr-subtle) !important;
}}

[data-testid="stDataFrame"] {{
    border: 1px solid var(--cr-hairline);
    border-radius: 12px;
    overflow: hidden;
}}

.cr-eyebrow {{
    font-family: var(--cr-font-mono);
    font-size: 0.72rem;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: var(--cr-azure);
    margin-bottom: 0.35rem;
}}

.cr-page-title {{
    font-family: var(--cr-font-sans);
    font-weight: 200;
    font-size: 2.15rem;
    line-height: 1.12;
    letter-spacing: -0.03em;
    color: var(--cr-sky);
    margin: 0 0 0.35rem 0;
}}

.cr-page-sub {{
    color: var(--cr-subtle);
    font-size: 0.94rem;
    margin-bottom: 1.25rem;
}}

.cr-hero {{
    background: linear-gradient(145deg, {PALETTE['navy']}, {PALETTE['slate']});
    border: 1px solid rgba(153, 211, 255, 0.32);
    border-radius: 18px;
    padding: 1.4rem 1.65rem;
    margin-bottom: 1.15rem;
}}

.cr-hero-title {{
    font-family: var(--cr-font-sans);
    font-weight: 200;
    font-size: 1.85rem;
    line-height: 1.15;
    letter-spacing: -0.03em;
    color: var(--cr-ice);
    margin: 0.25rem 0 0.65rem 0;
}}

.cr-card {{
    background: var(--cr-navy);
    border: 1px solid var(--cr-hairline-soft);
    border-radius: 18px;
    padding: 1.1rem 1.3rem;
    margin-bottom: 0.75rem;
}}

.cr-card:hover {{
    border-color: rgba(153, 211, 255, 0.35);
}}

.cr-status-bar {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    background: var(--cr-canvas-alt);
    border: 1px solid var(--cr-hairline-soft);
    border-radius: 12px;
    padding: 0.5rem 0.95rem;
    margin-bottom: 1rem;
    font-family: var(--cr-font-mono);
    font-size: 0.75rem;
    color: var(--cr-subtle);
}}

.cr-pill {{
    display: inline-block;
    background: var(--cr-chip);
    border: 1px solid {PALETTE['ghost_border']};
    border-radius: 9999px;
    padding: 0.15rem 0.6rem;
    font-family: var(--cr-font-mono);
    font-size: 0.7rem;
    letter-spacing: 0.04em;
    color: var(--cr-sky);
    margin-right: 0.35rem;
}}

.cr-pill-active {{
    background: rgba(0, 109, 221, 0.18);
    border-color: var(--cr-azure);
    color: var(--cr-ice);
}}

.cr-dot {{
    display: inline-block;
    width: 7px;
    height: 7px;
    border-radius: 9999px;
    background: var(--cr-azure);
    margin-right: 0.45rem;
}}

.cr-dot-ok {{ background: #2fd27d; }}
.cr-dot-warn {{ background: #f4c95d; }}
.cr-dot-bad {{ background: #ff5d6c; }}

.cr-pill-ok {{ border-color: #2b7a52; color: #7ff0b5; }}
.cr-pill-warn {{ border-color: #8a6d2f; color: #ffd98a; }}
.cr-pill-bad {{ border-color: #8a3540; color: #ff8a95; }}

.cr-check-row {{
    background: var(--cr-navy);
    border: 1px solid var(--cr-hairline-soft);
    border-radius: 14px;
    padding: 0.85rem 1rem;
    margin-bottom: 0.65rem;
}}

.cr-log {{
    background: var(--cr-canvas-alt);
    border: 1px solid var(--cr-hairline-soft);
    border-radius: 12px;
    padding: 0.75rem;
    font-family: var(--cr-font-mono);
    font-size: 0.75rem;
    color: var(--cr-muted);
    white-space: pre-wrap;
    max-height: 24rem;
    overflow-y: auto;
}}

.cr-link {{
    color: var(--cr-sky) !important;
    text-decoration: none;
    font-weight: 400;
}}

.cr-link:hover {{
    color: var(--cr-ice) !important;
    text-decoration: underline;
}}

.cr-snippet {{
    color: var(--cr-muted);
    font-size: 0.9rem;
    line-height: 1.5;
    margin: 0.45rem 0 0 0;
}}

.cr-meta {{
    font-family: var(--cr-font-mono);
    font-size: 0.72rem;
    color: var(--cr-subtle);
    margin-top: 0.35rem;
}}

.cr-empty {{
    background: var(--cr-canvas-alt);
    border: 1px dashed var(--cr-hairline);
    border-radius: 18px;
    padding: 1.6rem;
    text-align: center;
    margin: 0.75rem 0;
}}

.cr-empty-title {{
    font-family: var(--cr-font-mono);
    font-size: 0.8rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--cr-sky);
    margin-bottom: 0.3rem;
}}

.cr-empty-detail {{
    color: var(--cr-muted);
    font-size: 0.88rem;
}}

.cr-banner {{
    background: rgba(0, 109, 221, 0.12);
    border: 1px solid rgba(153, 211, 255, 0.32);
    border-radius: 12px;
    padding: 0.65rem 0.95rem;
    margin-bottom: 0.85rem;
    color: var(--cr-ice);
    font-size: 0.86rem;
    line-height: 1.45;
}}

mark.cr-hl {{
    background: #ffe066;
    color: #0b1220;
    padding: 0 0.15em;
    border-radius: 3px;
}}
</style>
"""


def apply_theme() -> None:
    """Inject the LangChain Quiet Control Room CSS into Streamlit."""
    st.markdown(_CSS, unsafe_allow_html=True)


def get_active_filters() -> tuple[date | None, date | None, list[str]]:
    """Read global sidebar filters stored in st.session_state."""
    start_date: date | None = st.session_state.get("start_date")
    end_date: date | None = st.session_state.get("end_date")
    sources: list[str] = list(st.session_state.get("sources", []) or [])
    return start_date, end_date, sources


def page_header(eyebrow: str, title: str, subtitle: str = "") -> None:
    """Render a minimal control-room page header."""
    sub_html = (
        f"<div class='cr-page-sub'>{html.escape(subtitle)}</div>"
        if subtitle
        else ""
    )
    st.markdown(
        f"<div class='cr-eyebrow'>{html.escape(eyebrow)}</div>"
        f"<div class='cr-page-title'>{html.escape(title)}</div>"
        f"{sub_html}",
        unsafe_allow_html=True,
    )


def page_banner(page_key: str, text: str) -> None:
    """Render a dismissible info banner; dismissal resets on browser refresh."""
    dismissed: list[str] = st.session_state.setdefault("dismissed_banners", [])
    if page_key in dismissed:
        return
    col_text, col_close = st.columns([24, 1], vertical_alignment="center")
    with col_text:
        st.markdown(
            f"<div class='cr-banner'>{html.escape(text)}</div>",
            unsafe_allow_html=True,
        )
    with col_close:
        if st.button(
            "✕",
            key=f"banner_close_{page_key}",
            help="Tutup pengumuman",
            use_container_width=True,
        ):
            dismissed.append(page_key)
            st.session_state["dismissed_banners"] = dismissed
            st.rerun()


def empty_state(title: str, detail: str) -> None:
    """Render a quiet empty-state card."""
    st.markdown(
        f"<div class='cr-empty'>"
        f"<div class='cr-empty-title'>{html.escape(title)}</div>"
        f"<div class='cr-empty-detail'>{html.escape(detail)}</div>"
        f"</div>",
        unsafe_allow_html=True,
    )


def status_pill(label: str, status: str, detail: str = "") -> str:
    """Return an HTML pill with green/yellow/red dot for a probe status."""
    css = status if status in {"ok", "warn", "bad"} else "warn"
    title = html.escape(detail, quote=True)
    return (
        f"<span class='cr-pill cr-pill-{css}' title='{title}'>"
        f"<span class='cr-dot cr-dot-{css}'></span>{html.escape(label)}</span>"
    )


def format_dt(value: Any) -> str:
    """Format datetime or date values cleanly for monospace metadata."""
    if value is None:
        return "—"
    text = str(value)
    return text[:16].replace("T", " ")


def render_article_card(article: dict[str, Any]) -> None:
    """Render an article card with snippet and URL link only (PRD §8)."""
    title = html.escape(str(article.get("title") or "Untitled"))
    url = html.escape(str(article.get("url") or "#"), quote=True)
    portal = html.escape(str(article.get("portal") or "unknown"))
    published = html.escape(format_dt(article.get("published_at")))
    sentiment = article.get("sentiment_label")
    snippet = html.escape(str(article.get("snippet") or ""))

    sent_pill = (
        f"<span class='cr-pill'>{html.escape(str(sentiment).upper())}</span>"
        if sentiment
        else ""
    )
    snippet_html = f"<p class='cr-snippet'>{snippet}</p>" if snippet else ""
    st.markdown(
        f"<div class='cr-card'>"
        f"<a class='cr-link' href='{url}' target='_blank' rel='noopener noreferrer'>"
        f"{title}</a>"
        f"<div class='cr-meta'>"
        f"<span class='cr-pill'>{portal}</span>{sent_pill}{published} UTC"
        f"</div>"
        f"{snippet_html}"
        f"</div>",
        unsafe_allow_html=True,
    )
