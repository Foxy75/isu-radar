"""CLI entrypoint for spike detection and alert notification."""

from __future__ import annotations

import argparse
from datetime import date

from alerts.detector import detect_spikes
from alerts.notifier import notify_pending_alerts
from pipeline.db import get_engine, get_session_factory


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Detect spikes and notify.")
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--notify", action="store_true")
    args = parser.parse_args(argv)
    engine = get_engine()
    session_factory = get_session_factory(engine)
    with session_factory() as db:
        if not args.dry_run:
            detect_spikes(db, target_date=args.date)
            if args.notify:
                notify_pending_alerts(db)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
