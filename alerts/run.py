"""CLI entrypoint for spike detection into the alerts table."""

from __future__ import annotations

import argparse
import logging
from datetime import date

from alerts.detector import detect_spikes
from pipeline.db import get_engine, get_session_factory

logger = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Detect spikes and write alerts to Postgres.")
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    engine = get_engine()
    session_factory = get_session_factory(engine)
    with session_factory() as db:
        if not args.dry_run:
            created = detect_spikes(db, target_date=args.date)
            # ponytail: add external channel (e.g. alerts/notifier.py) later when needed.
            logger.info("Detected %d new spike alerts for %s", len(created), args.date)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
