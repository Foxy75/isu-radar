"""Run one configured portal spider and persist the results."""

from __future__ import annotations

import argparse
from pathlib import Path

from pipeline.crawl import run_portal
from pipeline.db import create_all, get_engine, get_session_factory
from spiders.config import load_config

CONFIG_DIR = Path(__file__).parent / "configs"


def main() -> int:
    """Parse arguments, run the spider, persist items, and print counts."""
    parser = argparse.ArgumentParser(description="Run one IsuRadar portal spider")
    parser.add_argument("portal", help="portal name, for example kompas")
    args = parser.parse_args()

    config = load_config(CONFIG_DIR / f"{args.portal}.yaml")
    engine = get_engine()
    create_all(engine)
    session_factory = get_session_factory(engine)
    outcome = run_portal(config, session_factory)

    print(f"portal: {config.name}")
    print(f"items found: {outcome.items_found}")
    print(f"items new: {outcome.items_new}")
    print(f"requests: {outcome.requests}")
    print(f"failed: {outcome.failed_requests}")
    print(f"robots disallowed: {outcome.robots_disallowed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
