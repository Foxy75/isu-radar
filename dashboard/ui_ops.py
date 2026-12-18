"""Shared Streamlit helpers for the Setup and Control pages."""

from __future__ import annotations

import sys

import streamlit as st

from dashboard import ops

LAST_LOG_KEY = "ops_last_log"
JOB_RUNNING_KEY = "ops_job_running"


def run_action(label: str, args: list[str]) -> None:
    """Stream a command's output live, store it, then rerun for fresh checks."""
    if st.session_state.get(JOB_RUNNING_KEY):
        st.warning("Another action is already running. Wait for it to finish.")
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
    label = record.get("label", "Action")
    code = int(record.get("code", 0))
    output = str(record.get("output", ""))
    if code == 0:
        st.success(f"{label} finished (exit code 0).")
    else:
        st.error(f"{label} failed (exit code {code}).")
    if output:
        st.code("\n".join(output.splitlines()[-400:]), language="text")
    for hint in ops.troubleshoot(output):
        st.warning(f"**{hint['cause']}** — {hint['fix']}")


def python_args(module: str, *extra: str) -> list[str]:
    """Build argv that runs a module in the same interpreter as Streamlit."""
    return [sys.executable, "-m", module, *extra]
