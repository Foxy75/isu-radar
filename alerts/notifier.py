"""Telegram notification formatter and sender for pending alerts."""

from __future__ import annotations

import json
import logging
import os
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from pipeline.models import Alert

logger = logging.getLogger(__name__)


def format_alert_message(alert: Alert) -> str:
    """Format an alert into a concise message without article body text."""
    details = alert.details_json or {}
    name = details.get("name", f"{alert.subject_type}#{alert.subject_id}")
    day = details.get("date", alert.detected_at.date().isoformat())
    lines = [
        f"[IsuRadar Spike] {alert.subject_type.upper()}: {name} ({day})",
        f"Volume: {alert.magnitude:.0f} (baseline {alert.baseline:.1f})",
    ]
    for art in details.get("top_articles", [])[:3]:
        lines.append(f"- {art.get('title', '')} ({art.get('url', '')})")
    return "\n".join(lines)


def _send_telegram(msg: str) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        logger.info("Telegram credentials unset; skipping HTTP send.")
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps({"chat_id": chat_id, "text": msg}).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        if resp.status >= 400:
            raise RuntimeError(f"Telegram API returned {resp.status}")


def notify_pending_alerts(
    db: Session,
    *,
    sender: Callable[[str], Any] | None = None,
) -> int:
    """Send all unnotified alerts and mark notified_at on success."""
    send_fn = sender or _send_telegram
    pending = list(db.scalars(select(Alert).where(Alert.notified_at.is_(None))))
    sent = 0
    for alert in pending:
        try:
            send_fn(format_alert_message(alert))
            alert.notified_at = datetime.now(UTC)
            sent += 1
        except Exception:
            logger.exception("Failed to send alert id=%s", alert.id)
    db.commit()
    return sent
