"""APScheduler job definitions with subprocess isolation per heavy stage."""

from __future__ import annotations

import argparse
import logging
import os
import subprocess
import sys
from collections.abc import Sequence
from typing import Any

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, sessionmaker

from alerts.detector import detect_spikes
from nlp.run import run_pipeline
from pipeline.crawl import run_all_portals
from pipeline.db import get_engine, get_session_factory
from spiders.config import PortalConfig, load_all_configs

logger = logging.getLogger(__name__)


class SchedulerConfig(BaseModel):
    """Configurable schedule parameters for pipeline jobs."""

    crawl_interval_minutes: int = Field(default=60, ge=1)
    nlp_interval_minutes: int = Field(default=60, ge=1)
    topics_cron_hour: int = Field(default=2, ge=0, le=23)
    topics_cron_minute: int = Field(default=0, ge=0, le=59)
    alerts_interval_minutes: int = Field(default=60, ge=1)

    @classmethod
    def from_env(cls) -> SchedulerConfig:
        """Build scheduler configuration from environment variables."""
        return cls(
            crawl_interval_minutes=int(os.getenv("CRAWL_INTERVAL_MINUTES", "60")),
            nlp_interval_minutes=int(os.getenv("NLP_INTERVAL_MINUTES", "60")),
            topics_cron_hour=int(os.getenv("TOPICS_CRON_HOUR", "2")),
            topics_cron_minute=int(os.getenv("TOPICS_CRON_MINUTE", "0")),
            alerts_interval_minutes=int(os.getenv("ALERTS_INTERVAL_MINUTES", "60")),
        )


def _resolve_session_factory(
    session_factory: sessionmaker[Session] | None,
) -> sessionmaker[Session]:
    if session_factory is not None:
        return session_factory
    return get_session_factory(get_engine())


def _run_module_subprocess(module: str) -> None:
    """Execute a pipeline stage in a child process so RAM is freed on exit."""
    proc = subprocess.run([sys.executable, "-m", module], check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Module {module!r} failed with exit code {proc.returncode}")


def crawl_job(
    session_factory: sessionmaker[Session] | None = None,
    configs: Sequence[PortalConfig] | None = None,
) -> dict[str, Any]:
    """Run all configured portal spiders and persist new articles."""
    sf = _resolve_session_factory(session_factory)
    portal_configs = list(configs) if configs is not None else load_all_portals_configs()
    logger.info("Starting crawl job for %d portals", len(portal_configs))
    outcomes = run_all_portals(portal_configs, sf)
    logger.info("Finished crawl job: %s", list(outcomes.keys()))
    return outcomes


def load_all_portals_configs() -> list[PortalConfig]:
    return load_all_configs()


def nlp_job() -> Any:
    """Run NER, sentiment, and embedding stages sequentially in subprocesses."""
    logger.info("Starting NLP pipeline job")
    results = run_pipeline()
    logger.info("Finished NLP pipeline job (%d stages)", len(results))
    return results


def topics_job(session_factory: sessionmaker[Session] | None = None) -> int:
    """Run daily rolling-window topic clustering in an isolated subprocess."""
    if session_factory is None:
        logger.info("Starting topic clustering subprocess")
        _run_module_subprocess("nlp.topics")
        return 0

    from datetime import date

    from nlp.topics import run_topics

    with session_factory() as db_session:
        created = run_topics(db_session, target_date=date.today())
    return created


def alerts_job(session_factory: sessionmaker[Session] | None = None) -> int:
    """Detect coverage spikes into the alerts table via isolated subprocess."""
    if session_factory is None:
        logger.info("Starting spike detection subprocess")
        _run_module_subprocess("alerts.run")
        return 0

    from datetime import date

    with session_factory() as db_session:
        alerts = detect_spikes(db_session, target_date=date.today())
    return len(alerts)


def build_scheduler(
    config: SchedulerConfig | None = None,
    *,
    session_factory: sessionmaker[Session] | None = None,
    scheduler_cls: type[Any] = BlockingScheduler,
) -> Any:
    """Create an APScheduler instance with crawl, NLP, topics, and alerts jobs."""
    cfg = config or SchedulerConfig.from_env()
    scheduler = scheduler_cls(timezone="UTC")

    common_kwargs = {
        "replace_existing": True,
        "coalesce": True,
        "max_instances": 1,
        "misfire_grace_time": 300,
    }
    scheduler.add_job(
        crawl_job,
        trigger=IntervalTrigger(minutes=cfg.crawl_interval_minutes),
        id="crawl",
        kwargs={"session_factory": session_factory},
        **common_kwargs,
    )
    scheduler.add_job(
        nlp_job,
        trigger=IntervalTrigger(minutes=cfg.nlp_interval_minutes),
        id="nlp",
        **common_kwargs,
    )
    scheduler.add_job(
        topics_job,
        trigger=CronTrigger(hour=cfg.topics_cron_hour, minute=cfg.topics_cron_minute),
        id="topics",
        kwargs={"session_factory": session_factory},
        **common_kwargs,
    )
    scheduler.add_job(
        alerts_job,
        trigger=IntervalTrigger(minutes=cfg.alerts_interval_minutes),
        id="alerts",
        kwargs={"session_factory": session_factory},
        **common_kwargs,
    )
    return scheduler


def run_once(*, session_factory: sessionmaker[Session] | None = None) -> dict[str, Any]:
    """Execute one full crawl -> NLP -> topics -> alerts cycle sequentially."""
    crawl_res = crawl_job(session_factory=session_factory)
    nlp_res = nlp_job()
    topics_res = topics_job(session_factory=session_factory)
    alerts_res = alerts_job(session_factory=session_factory)
    return {
        "crawl": crawl_res,
        "nlp": nlp_res,
        "topics": topics_res,
        "alerts": alerts_res,
    }


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    parser = argparse.ArgumentParser(description="Run IsuRadar job scheduler.")
    parser.add_argument("--once", action="store_true", help="Run one cycle and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Print planned jobs and exit.")
    args = parser.parse_args(argv)

    cfg = SchedulerConfig.from_env()
    if args.dry_run:
        scheduler = build_scheduler(config=cfg)
        for job in scheduler.get_jobs():
            print(f"{job.id}: {job.trigger}")
        return 0

    if args.once:
        run_once()
        return 0

    scheduler = build_scheduler(config=cfg)
    scheduler.start()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
