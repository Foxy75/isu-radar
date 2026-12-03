"""Run one or all configured portal spiders and persist results."""

from __future__ import annotations

import argparse
from pathlib import Path

from pipeline.crawl import CrawlOutcome, run_all_portals, run_portal
from pipeline.db import get_engine, get_session_factory
from spiders.config import load_all_configs, load_config

CONFIG_DIR = Path(__file__).parent / "configs"


def _print_outcome(portal: str, outcome: CrawlOutcome) -> None:
    print(f"portal: {portal}")
    print(f"items found: {outcome.items_found}")
    print(f"items new: {outcome.items_new}")
    print(f"requests: {outcome.requests}")
    print(f"failed: {outcome.failed_requests}")
    print(f"robots disallowed: {outcome.robots_disallowed}")


def main() -> int:
    """Parse arguments, run spider(s), persist items, and print counts."""
    parser = argparse.ArgumentParser(description="Run IsuRadar portal spider(s)")
    parser.add_argument("portal", nargs="?", help="portal name, e.g. kompas")
    parser.add_argument(
        "--all",
        action="store_true",
        help="run every active portal config",
    )
    args = parser.parse_args()

    if not args.all and not args.portal:
        parser.error("provide a portal name or --all")

    engine = get_engine()
    session_factory = get_session_factory(engine)

    if args.all:
        configs = [
            config
            for config in load_all_configs(CONFIG_DIR)
            if getattr(config, "is_active", True)
        ]
        results = run_all_portals(configs, session_factory)
        exit_code = 0
        for name, outcome in results.items():
            if isinstance(outcome, Exception):
                print(f"portal: {name} FAILED ({outcome})")
                exit_code = 1
            else:
                _print_outcome(name, outcome)
        return exit_code

    config = load_config(CONFIG_DIR / f"{args.portal}.yaml")
    outcome = run_portal(config, session_factory)
    _print_outcome(config.name, outcome)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
