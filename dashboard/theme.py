"""Quiet Control Room theme and shared UI primitives for IsuRadar.

Design tokens live in PALETTE and are mirrored as CSS custom properties in
_CSS. Two radii only: 8px for surfaces, 9999px for pills. One accent
(--cr-accent). Fonts: Inter for UI, JetBrains Mono for data readouts.
"""

from __future__ import annotations

import html
from datetime import date
from typing import Any

import streamlit as st

PALETTE: dict[str, str] = {
    "canvas": "#0b1018",
    "canvas_alt": "#0d1220",
    "navy": "#131a26",
    "slate": "#1a2333",
    "input_navy": "#0f1522",
    "chip": "#101827",
    "ink": "#e8edf4",
    "ice": "#f4f7fb",
    "sky": "#4c9aff",
    "sky_stroke": "#7db6ff",
    "azure": "#4c9aff",
    "primary_fill": "#4c9aff",
    "ghost_border": "#33415a",
    "hairline": "#263041",
    "hairline_soft": "#1c2432",
    "muted": "#94a0b0",
    "subtle": "#7c8798",
    "ok": "#3dd68c",
    "warn": "#f5c144",
    "bad": "#ff6b6b",
    # Compatibility aliases
    "bg": "#0b1018",
    "surface": "#131a26",
    "primary": "#4c9aff",
    "accent": "#4c9aff",
    "text": "#e8edf4",
    "border": "#263041",
}

_CSS = f"""
<style>
:root {{
    --cr-bg: {PALETTE['canvas']};
    --cr-bg-alt: {PALETTE['canvas_alt']};
    --cr-surface: {PALETTE['navy']};
    --cr-surface-hover: {PALETTE['slate']};
    --cr-input: {PALETTE['input_navy']};
    --cr-chip: {PALETTE['chip']};
    --cr-text: {PALETTE['ink']};
    --cr-text-bright: {PALETTE['ice']};
    --cr-accent: {PALETTE['sky']};
    --cr-accent-soft: {PALETTE['sky_stroke']};
    --cr-border: {PALETTE['hairline']};
    --cr-border-soft: {PALETTE['hairline_soft']};
    --cr-muted: {PALETTE['muted']};
    --cr-subtle: {PALETTE['subtle']};
    --cr-ok: {PALETTE['ok']};
    --cr-warn: {PALETTE['warn']};
    --cr-bad: {PALETTE['bad']};
    --cr-radius: 8px;
    --cr-ghost: #33415a;
    --cr-font-sans: 'Inter', 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif;
    --cr-font-mono: 'JetBrains Mono', ui-monospace, 'Cascadia Code', Consolas, monospace;
}}

html, body, .stApp {{
    background-color: var(--cr-bg);
    background-image: radial-gradient(
        ellipse 70% 35% at 50% -10%,
        rgba(76, 154, 255, 0.08),
        transparent 70%
    );
    color: var(--cr-text);
    font-family: var(--cr-font-sans);
}}

:focus-visible {{
    outline: 2px solid var(--cr-accent);
    outline-offset: 2px;
}}

::-webkit-scrollbar {{ width: 10px; height: 10px; }}
::-webkit-scrollbar-track {{ background: var(--cr-bg); }}
::-webkit-scrollbar-thumb {{
    background: var(--cr-border);
    border-radius: 9999px;
    border: 2px solid var(--cr-bg);
}}
::-webkit-scrollbar-thumb:hover {{ background: var(--cr-ghost, #33415a); }}

[data-testid="stHeader"] {{
    background: rgba(11, 16, 24, 0.78);
    backdrop-filter: blur(12px);
    border-bottom: 1px solid var(--cr-border-soft);
}}

[data-testid="stSidebar"] {{
    background-color: var(--cr-bg-alt);
    border-right: 1px solid var(--cr-border-soft);
}}

[data-testid="stSidebarNavLink"],
[data-testid="stSidebarNav"] a {{
    border-radius: var(--cr-radius);
    color: var(--cr-muted);
    font-size: 0.86rem;
    padding: 0.45rem 0.75rem;
    border-left: 2px solid transparent;
}}

[data-testid="stSidebarNavLink"]:hover,
[data-testid="stSidebarNav"] a:hover {{
    background: var(--cr-surface);
    color: var(--cr-text);
}}

[data-testid="stSidebarNavLink"][aria-current="page"],
[data-testid="stSidebarNav"] a[aria-current="page"] {{
    background: var(--cr-surface);
    color: var(--cr-text-bright);
    border-left: 2px solid var(--cr-accent);
}}

h1, h2, h3 {{
    font-family: var(--cr-font-sans) !important;
    font-weight: 600 !important;
    letter-spacing: -0.02em !important;
    color: var(--cr-text) !important;
}}

[data-testid="stMetric"] {{
    background: var(--cr-surface);
    border: 1px solid var(--cr-border-soft);
    border-radius: var(--cr-radius);
    padding: 1rem 1.2rem;
}}

[data-testid="stMetricLabel"] {{
    font-family: var(--cr-font-mono) !important;
    font-size: 0.8rem !important;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--cr-subtle) !important;
}}

[data-testid="stMetricValue"] {{
    font-family: var(--cr-font-sans) !important;
    font-weight: 600 !important;
    letter-spacing: -0.02em;
    color: var(--cr-text-bright) !important;
}}

[data-testid="stBaseButton-primary"] button,
button[kind="primary"] {{
    background-color: var(--cr-accent) !important;
    color: var(--cr-bg) !important;
    border: 1px solid var(--cr-accent) !important;
    border-radius: var(--cr-radius) !important;
    font-family: var(--cr-font-sans) !important;
    font-weight: 600 !important;
    font-size: 0.875rem !important;
    min-height: 2.5rem;
    box-shadow: none !important;
    transition: background-color 0.2s ease, border-color 0.2s ease;
}}

[data-testid="stBaseButton-primary"] button:hover,
button[kind="primary"]:hover {{
    background-color: var(--cr-accent-soft) !important;
    border-color: var(--cr-accent-soft) !important;
}}

[data-testid="stBaseButton-primary"] button:active,
button[kind="primary"]:active {{
    transform: translateY(1px);
}}

[data-testid="stBaseButton-secondary"] button,
button[kind="secondary"] {{
    background-color: transparent !important;
    color: var(--cr-text) !important;
    border: 1px solid var(--cr-ghost, #33415a) !important;
    border-radius: var(--cr-radius) !important;
    font-family: var(--cr-font-sans) !important;
    font-weight: 500 !important;
    font-size: 0.875rem !important;
    min-height: 2.5rem;
    box-shadow: none !important;
    transition: background-color 0.2s ease, border-color 0.2s ease;
}}

[data-testid="stBaseButton-secondary"] button:hover,
button[kind="secondary"]:hover {{
    background-color: var(--cr-surface) !important;
    border-color: var(--cr-accent) !important;
}}

[data-testid="stTextInput"] input,
[data-testid="stDateInput"] input,
[data-testid="stNumberInput"] input,
[data-baseweb="select"] > div {{
    background-color: var(--cr-input) !important;
    color: var(--cr-text) !important;
    border: 1px solid var(--cr-border) !important;
    border-radius: var(--cr-radius) !important;
    font-family: var(--cr-font-sans) !important;
}}

[data-baseweb="tag"] {{
    background-color: var(--cr-chip) !important;
    border: 1px solid var(--cr-border) !important;
    border-radius: 9999px !important;
    color: var(--cr-text) !important;
    font-family: var(--cr-font-sans) !important;
}}

[data-testid="stWidgetLabel"] p {{
    font-family: var(--cr-font-sans) !important;
    font-size: 0.82rem !important;
    font-weight: 500;
    color: var(--cr-muted) !important;
}}

[data-testid="stDataFrame"] {{
    border: 1px solid var(--cr-border);
    border-radius: var(--cr-radius);
    overflow: hidden;
}}

.cr-eyebrow {{
    font-family: var(--cr-font-mono);
    font-size: 0.8rem;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: var(--cr-accent);
    margin-bottom: 0.35rem;
}}

.cr-page-title {{
    font-family: var(--cr-font-sans);
    font-weight: 600;
    font-size: 1.9rem;
    line-height: 1.15;
    letter-spacing: -0.02em;
    color: var(--cr-text-bright);
    margin: 0 0 0.35rem 0;
}}

.cr-page-sub {{
    color: var(--cr-muted);
    font-size: 0.94rem;
    margin-bottom: 1.25rem;
    max-width: 65ch;
}}

.cr-title {{
    font-family: var(--cr-font-sans);
    font-weight: 600;
    font-size: 1.05rem;
    line-height: 1.3;
    letter-spacing: -0.01em;
    color: var(--cr-text-bright);
    margin: 0;
}}

.cr-title-lg {{
    font-family: var(--cr-font-sans);
    font-weight: 600;
    font-size: 1.45rem;
    line-height: 1.2;
    letter-spacing: -0.02em;
    color: var(--cr-text-bright);
    margin: 0;
}}

.cr-hero {{
    background: linear-gradient(145deg, var(--cr-surface), var(--cr-surface-hover));
    border: 1px solid var(--cr-border);
    border-radius: var(--cr-radius);
    padding: 1.4rem 1.65rem;
    margin-bottom: 1.15rem;
}}

.cr-hero-title {{
    font-family: var(--cr-font-sans);
    font-weight: 600;
    font-size: 1.45rem;
    line-height: 1.2;
    letter-spacing: -0.02em;
    color: var(--cr-text-bright);
    margin: 0.25rem 0 0.65rem 0;
}}

.cr-card {{
    background: var(--cr-surface);
    border: 1px solid var(--cr-border-soft);
    border-radius: var(--cr-radius);
    padding: 1.1rem 1.3rem;
    margin-bottom: 0.75rem;
    transition: border-color 0.2s ease;
}}

.cr-card:hover {{
    border-color: var(--cr-border);
}}

.cr-rule {{
    border: none;
    height: 1px;
    background: var(--cr-border-soft);
    margin: 0.85rem 0;
}}

.cr-list {{
    list-style: none;
    margin: 0;
    padding: 0;
}}

.cr-list li {{
    padding: 0.55rem 0;
    border-bottom: 1px solid var(--cr-border-soft);
    color: var(--cr-muted);
    font-size: 0.9rem;
}}

.cr-list li:last-child {{
    border-bottom: none;
}}

.cr-status-bar {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    background: var(--cr-bg-alt);
    border: 1px solid var(--cr-border-soft);
    border-radius: var(--cr-radius);
    padding: 0.5rem 0.95rem;
    margin-bottom: 1rem;
    font-family: var(--cr-font-mono);
    font-size: 0.8rem;
    color: var(--cr-subtle);
}}

.cr-pill {{
    display: inline-block;
    background: var(--cr-chip);
    border: 1px solid var(--cr-border);
    border-radius: 9999px;
    padding: 0.15rem 0.6rem;
    font-family: var(--cr-font-mono);
    font-size: 0.8rem;
    letter-spacing: 0.04em;
    color: var(--cr-text);
    margin-right: 0.35rem;
}}

.cr-pill-active {{
    background: rgba(76, 154, 255, 0.15);
    border-color: var(--cr-accent);
    color: var(--cr-text-bright);
}}

.cr-pill-ok {{ border-color: rgba(61, 214, 140, 0.45); color: var(--cr-ok); }}
.cr-pill-warn {{ border-color: rgba(245, 193, 68, 0.45); color: var(--cr-warn); }}
.cr-pill-bad {{ border-color: rgba(255, 107, 107, 0.45); color: var(--cr-bad); }}
.cr-pill-mute {{ border-color: var(--cr-border); color: var(--cr-muted); }}

.cr-dot {{
    display: inline-block;
    width: 7px;
    height: 7px;
    border-radius: 9999px;
    background: var(--cr-accent);
    margin-right: 0.45rem;
}}

.cr-dot-ok {{ background: var(--cr-ok); }}
.cr-dot-warn {{ background: var(--cr-warn); }}
.cr-dot-bad {{ background: var(--cr-bad); }}

.cr-log {{
    background: var(--cr-bg-alt);
    border: 1px solid var(--cr-border-soft);
    border-radius: var(--cr-radius);
    padding: 0.75rem;
    font-family: var(--cr-font-mono);
    font-size: 0.8rem;
    color: var(--cr-muted);
    white-space: pre-wrap;
    max-height: 24rem;
    overflow-y: auto;
}}

.cr-link {{
    color: var(--cr-accent) !important;
    text-decoration: none;
    font-weight: 500;
}}

.cr-link:hover {{
    color: var(--cr-accent-soft) !important;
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
    font-size: 0.8rem;
    color: var(--cr-subtle);
    margin-top: 0.35rem;
}}

.cr-empty {{
    background: var(--cr-bg-alt);
    border: 1px dashed var(--cr-border);
    border-radius: var(--cr-radius);
    padding: 1.6rem;
    text-align: center;
    margin: 0.75rem 0;
}}

.cr-empty-title {{
    font-family: var(--cr-font-sans);
    font-weight: 600;
    font-size: 0.95rem;
    color: var(--cr-text);
    margin-bottom: 0.3rem;
}}

.cr-empty-detail {{
    color: var(--cr-muted);
    font-size: 0.88rem;
}}

.cr-banner {{
    background: rgba(76, 154, 255, 0.10);
    border: 1px solid rgba(76, 154, 255, 0.35);
    border-radius: var(--cr-radius);
    padding: 0.65rem 0.95rem;
    margin-bottom: 0.85rem;
    color: var(--cr-text);
    font-size: 0.86rem;
    line-height: 1.45;
}}

mark.cr-hl {{
    background: var(--cr-warn);
    color: var(--cr-bg);
    padding: 0 0.15em;
    border-radius: 3px;
}}

[data-testid="stPopover"] > button {{
    justify-content: space-between;
    width: 100%;
}}

@media (prefers-reduced-motion: reduce) {{
    *, *::before, *::after {{
        transition-duration: 0.01ms !important;
        animation-duration: 0.01ms !important;
    }}
}}
</style>
"""


def apply_theme() -> None:
    """Inject the Quiet Control Room CSS into Streamlit."""
    st.markdown(_CSS, unsafe_allow_html=True)


def get_active_filters() -> tuple[date | None, date | None, list[str] | None]:
    """Read global sidebar filters stored in st.session_state."""
    start_date: date | None = st.session_state.get("start_date")
    end_date: date | None = st.session_state.get("end_date")
    raw = st.session_state.get("sources")
    sources: list[str] | None = None if raw is None else [str(item) for item in raw]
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
        return "-"
    text = str(value)
    return text[:16].replace("T", " ")


_SENTIMENT_PILL = {
    "positive": "cr-pill-ok",
    "neutral": "cr-pill-mute",
    "negative": "cr-pill-bad",
}

SENTIMENT_LABELS = {
    "positive": "POSITIF",
    "neutral": "NETRAL",
    "negative": "NEGATIF",
}


def sentiment_label(value: Any) -> str:
    """Map a stored sentiment label to its Indonesian display label."""
    return SENTIMENT_LABELS.get(str(value).lower(), str(value).upper())


_COLUMN_LABELS = {
    "portal": "Portal",
    "source_name": "Portal",
    "articles": "Artikel",
    "mentions": "Sebutan",
    "hits": "Kecocokan",
    "count": "Jumlah",
    "mention_text": "Sebutan",
    "canonical_name": "Entitas",
    "type": "Jenis",
    "entity_type": "Jenis",
    "pages_attempted": "Halaman dicoba",
    "pages_ok": "Halaman berhasil",
    "selector_failures": "Selector gagal",
    "avg_latency_ms": "Latensi rata-rata (ms)",
    "last_run_at": "Crawl terakhir",
    "last_status": "Status terakhir",
    "status": "Status",
    "started_at": "Mulai",
    "finished_at": "Selesai",
    "duration_s": "Durasi (detik)",
    "error": "Galat",
}


def labeled_frame(frame: Any) -> Any:
    """Rename snake_case result columns to readable Indonesian headers."""
    return frame.rename(
        columns={
            col: _COLUMN_LABELS.get(col, str(col).replace("_", " ").capitalize())
            for col in frame.columns
        }
    )


def render_article_card(article: dict[str, Any]) -> None:
    """Render an article card with snippet and URL link only (PRD §8)."""
    title = html.escape(str(article.get("title") or "Untitled"))
    url = html.escape(str(article.get("url") or "#"), quote=True)
    portal = html.escape(str(article.get("portal") or "unknown"))
    published = html.escape(format_dt(article.get("published_at")))
    sentiment = article.get("sentiment_label")
    snippet = html.escape(str(article.get("snippet") or ""))

    sent_pill = ""
    if sentiment:
        pill_css = _SENTIMENT_PILL.get(str(sentiment).lower(), "cr-pill-mute")
        sent_pill = (
            f"<span class='cr-pill {pill_css}'>"
            f"{html.escape(sentiment_label(sentiment))}</span>"
        )
    snippet_html = f"<p class='cr-snippet'>{snippet}</p>" if snippet else ""
    st.markdown(
        f"<div class='cr-card'>"
        f"<a class='cr-link' href='{url}' target='_blank' rel='noopener noreferrer'>"
        f"{title}</a>"
        f"<div class='cr-meta'>"
        f"{sent_pill}{portal} &middot; {published} UTC"
        f"</div>"
        f"{snippet_html}"
        f"</div>",
        unsafe_allow_html=True,
    )