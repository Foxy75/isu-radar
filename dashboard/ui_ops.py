"""Shared Streamlit helpers for the Setup and Control pages."""

from __future__ import annotations

import sys
from contextlib import suppress
from typing import Any

import streamlit as st
from sqlalchemy.engine import Engine

from dashboard import ops

LAST_LOG_KEY = "ops_last_log"
JOB_RUNNING_KEY = "ops_job_running"
SIG_UNSET = "__unset__"


def run_action(label: str, args: list[str]) -> None:
    """Stream a command's output live, store it, then rerun for fresh checks."""
    if st.session_state.get(JOB_RUNNING_KEY):
        st.warning("Aksi lain sedang berjalan. Tunggu sampai selesai.")
        return
    st.session_state[JOB_RUNNING_KEY] = True
    lines: list[str] = []
    placeholder = st.empty()
    placeholder.code("$ " + " ".join(args), language="text")
    try:
        def _on_line(line: str) -> None:
            lines.append(line)
            placeholder.code(
                "$ " + " ".join(args) + "\n" + "\n".join(lines[-300:]),
                language="text",
            )

        code, output = ops.execute_stream(args, on_line=_on_line)
    finally:
        st.session_state[JOB_RUNNING_KEY] = False
    st.session_state[LAST_LOG_KEY] = {
        "label": label,
        "code": code,
        "output": output,
    }
    st.rerun()


def show_last_log() -> None:
    """Display the most recent action log and troubleshooting hints."""
    record = st.session_state.get(LAST_LOG_KEY)
    if not record:
        return
    label = record.get("label", "Aksi")
    code = int(record.get("code", 0))
    output = str(record.get("output", ""))
    if code == 0:
        st.success(f"{label} selesai (kode keluar 0).")
    else:
        st.error(f"{label} gagal (kode keluar {code}).")
    if output:
        st.code("\n".join(output.splitlines()[-400:]), language="text")
    for hint in ops.troubleshoot(output):
        st.warning(f"**{hint['cause']}**: {hint['fix']}")


def python_args(module: str, *extra: str) -> list[str]:
    """Build argv that runs a module in the same interpreter as Streamlit."""
    return [sys.executable, "-m", module, *extra]


def _portal_entries(engine: Engine | None) -> list[dict[str, Any]]:
    """Portal YAMLs plus any DB source that has no config file yet."""
    entries = ops.list_portal_entries()
    known = {str(entry["name"]) for entry in entries}
    if engine is not None:
        from dashboard.db import load_sources

        with suppress(Exception):  # portal list must render without DB
            for name in load_sources(engine):
                if name not in known:
                    entries.append(
                        {"name": name, "source_name": name, "is_active": True}
                    )
    return entries


def _sync_portal_selection(key_prefix: str, options: list[str]) -> None:
    """Mirror checkbox state into the shared ``sources`` filter."""
    checked = [
        name for name in options if st.session_state.get(f"{key_prefix}_portal_{name}")
    ]
    all_checked = len(checked) == len(options)
    st.session_state["sources"] = None if all_checked else checked
    st.session_state[f"{key_prefix}_portal_sig"] = (
        None if all_checked else tuple(sorted(checked))
    )


def render_portal_popover(
    engine: Engine | None = None, *, key_prefix: str
) -> list[str] | None:
    """Portal checklist dropdown; ``None`` means every portal is selected."""
    entries = _portal_entries(engine)
    options = [str(entry["name"]) for entry in entries]
    labels = {str(entry["name"]): str(entry["source_name"]) for entry in entries}
    selected = st.session_state.get("sources")
    signature = tuple(sorted(selected)) if selected is not None else None
    sig_key = f"{key_prefix}_portal_sig"
    stale = st.session_state.get(sig_key, SIG_UNSET) != signature or any(
        f"{key_prefix}_portal_{name}" not in st.session_state for name in options
    )
    if stale:
        for name in options:
            st.session_state[f"{key_prefix}_portal_{name}"] = (
                selected is None or name in selected
            )
        st.session_state[sig_key] = signature

    chosen = set(options) if selected is None else {n for n in options if n in selected}
    with st.popover(
        f"Portal berita ({len(chosen)}/{len(options)})", use_container_width=True
    ):
        col_all, col_none = st.columns(2)
        if col_all.button("Semua", key=f"{key_prefix}_all", use_container_width=True):
            st.session_state["sources"] = None
            st.rerun()
        if col_none.button("Kosongkan", key=f"{key_prefix}_none", use_container_width=True):
            st.session_state["sources"] = []
            st.rerun()
        for name in options:
            st.checkbox(
                labels[name],
                key=f"{key_prefix}_portal_{name}",
                on_change=_sync_portal_selection,
                args=(key_prefix, options),
            )
        with st.form(f"{key_prefix}_add_portal", clear_on_submit=True):
            new_name = st.text_input("Nama portal", placeholder="Jogjanews")
            new_feed = st.text_input("URL RSS", placeholder="https://contoh.id/feed")
            with st.expander("Selector CSS opsional"):
                title_sel = st.text_input("Selector judul", value="h1")
                body_sel = st.text_input("Selector isi", value="article p, p")
            if st.form_submit_button("Tambah portal custom", use_container_width=True):
                try:
                    config = ops.add_custom_rss_portal(
                        new_name, new_feed, title_sel, body_sel
                    )
                except Exception as error:  # noqa: BLE001 - show any validation error
                    st.error(str(error))
                else:
                    st.session_state["sources"] = None
                    st.toast(f"Portal {config.source_name} ditambahkan.")
                    st.rerun()
    return st.session_state.get("sources")
