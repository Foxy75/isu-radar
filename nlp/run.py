"""Sequential subprocess runner for NLP stages to bound peak memory."""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

STAGE_MODULES: dict[str, str] = {
    "ner": "nlp.ner",
    "sentiment": "nlp.sentiment",
    "embeddings": "nlp.embeddings",
}


@dataclass(frozen=True)
class StageResult:
    """Outcome of a single NLP stage subprocess."""

    stage: str
    returncode: int
    duration_s: float


def run_stage(
    stage: str,
    *,
    limit: int | None = None,
    python_executable: str = sys.executable,
    registry: Mapping[str, str] | None = None,
) -> StageResult:
    """Execute one registered NLP stage in a fresh child subprocess."""
    stages_map = registry if registry is not None else STAGE_MODULES
    if stage not in stages_map:
        raise ValueError(f"Unknown NLP stage: {stage!r}")

    cmd = [python_executable, "-m", stages_map[stage]]
    if limit is not None:
        cmd.extend(["--limit", str(limit)])

    start = time.monotonic()
    proc = subprocess.run(cmd, check=False)
    duration_s = time.monotonic() - start
    return StageResult(stage=stage, returncode=proc.returncode, duration_s=duration_s)


def run_pipeline(
    stages: Sequence[str] | None = None,
    *,
    limit: int | None = None,
    python_executable: str = sys.executable,
    registry: Mapping[str, str] | None = None,
) -> list[StageResult]:
    """Run NLP stages sequentially in isolated subprocesses, failing fast."""
    stages_map = registry if registry is not None else STAGE_MODULES
    selected = list(stages) if stages is not None else list(stages_map.keys())

    results: list[StageResult] = []
    for stage in selected:
        result = run_stage(
            stage,
            limit=limit,
            python_executable=python_executable,
            registry=stages_map,
        )
        results.append(result)
        if result.returncode != 0:
            raise RuntimeError(
                f"Stage {stage!r} failed with exit code {result.returncode}"
            )
    return results


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run NLP stages sequentially.")
    parser.add_argument(
        "--stages",
        type=str,
        default=None,
        help="Comma-separated list of stages (default: all).",
    )
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args(argv)

    stages = [s.strip() for s in args.stages.split(",") if s.strip()] if args.stages else None
    run_pipeline(stages=stages, limit=args.limit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
