"""Crawl Detik search history for owner-supplied event topics and run retrospective spike eval.

Persists metadata-only search results (title/url/date, no body per PRD §8) under the
`detik-search` source, builds per-query daily volume series, derives each event's peak
date from observed 2026 results, then calls alerts.detector.retrospective_evaluate.
"""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.parse
import urllib.request
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

from alerts.detector import SpikeConfig, is_spike, retrospective_evaluate
from pipeline.db import get_engine, get_session_factory
from pipeline.persist import get_or_create_source, persist_articles

SEARCH_URL = "https://www.detik.com/search/searchall?query={query}&sortby=time&page={page}"
MAX_PAGES = 20
YEAR = 2026
TOLERANCE_DAYS = 1
EVENTS = [
    ("E1", "kenaikan harga BBM geopolitik", "Kenaikan harga BBM (geopolitik)"),
    ("E2", "kabinet prabowo", "Pengaruh Kabinet Prabowo"),
    ("E3", "IHSG", "IHSG"),
    ("E4", "korupsi MBG", "Kasus korupsi MBG"),
    ("E5", "keracunan MBG", "Keracunan MBG"),
]


def fetch_page(query: str, page: int) -> str:
    url = SEARCH_URL.format(query=urllib.parse.quote_plus(query), page=page)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", "ignore")


def parse_results(html: str) -> list[dict]:
    rows = []
    for block in re.findall(r'<article class="list-content__item">.*?</article>', html, re.DOTALL):
        link = re.search(r'<a href="(https://[^"]+/d-\d+/[^"]+)"', block)
        title = re.search(r'<h3 class="media__title">\s*<a[^>]*>(.*?)</a>', block, re.DOTALL)
        epoch = re.search(r'd-time="(\d+)"', block)
        if not link or not title or not epoch:
            continue
        published = datetime.fromtimestamp(int(epoch.group(1)), UTC)
        rows.append(
            {
                "url": link.group(1),
                "canonical_url": link.group(1),
                "title": re.sub(r"<[^>]+>", "", title.group(1)).strip(),
                "published_at": published.isoformat(),
                "day": published.date(),
            }
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Do not persist articles")
    parser.add_argument("--delay", type=float, default=0.3)
    args = parser.parse_args(argv)

    series: dict[tuple[str, str], dict[date, float]] = {}
    events: list[tuple[str, str, date]] = []
    per_event_rows: dict[str, list[dict]] = {}
    all_items: dict[str, dict] = {}

    for event_id, query, label in EVENTS:
        counts: Counter[date] = Counter()
        seen_urls: set[str] = set()
        rows_for_event = []
        for page in range(1, MAX_PAGES + 1):
            html = fetch_page(query, page)
            results = parse_results(html)
            if not results:
                break
            new_on_page = 0
            for row in results:
                if row["day"].year != YEAR or row["url"] in seen_urls:
                    continue
                seen_urls.add(row["url"])
                counts[row["day"]] += 1
                rows_for_event.append(row)
                all_items.setdefault(row["url"], row)
                new_on_page += 1
            if not results:
                break
            time.sleep(args.delay)

        if not counts:
            raise SystemExit(f"No {YEAR} results for {event_id} query {query!r}")
        peak_day = max(sorted(counts), key=lambda d: counts[d])
        key = ("keyword", label)
        start, end = date(YEAR, 1, 1), date(YEAR, 12, 31)
        day_map: dict[date, float] = {}
        cur = start
        while cur <= end:
            day_map[cur] = float(counts.get(cur, 0))
            cur += timedelta(days=1)
        series[key] = day_map
        events.append(("keyword", label, peak_day))
        per_event_rows[event_id] = sorted(rows_for_event, key=lambda r: r["published_at"])
        print(
            json.dumps(
                {
                    "event": event_id,
                    "query": query,
                    "label": label,
                    "results": len(rows_for_event),
                    "peak_date": peak_day.isoformat(),
                    "peak_count": counts[peak_day],
                }
            ),
            flush=True,
        )

    config = SpikeConfig()
    result = retrospective_evaluate(series, events, config, tolerance_days=TOLERANCE_DAYS)

    event_log = []
    for event_id, _, label in EVENTS:
        key = ("keyword", label)
        day_map = series[key]
        ev_date = next(d for st, sn, d in events if (st, sn) == key)
        detections = []
        for d in sorted(day_map):
            history = [float(day_map.get(d - timedelta(days=i), 0.0)) for i in range(1, config.lookback_days + 1)]
            fired, magnitude, baseline = is_spike(float(day_map[d]), history, config)
            if fired:
                detections.append({"date": d.isoformat(), "magnitude": magnitude, "baseline": baseline})
        hit = next(
            (
                det
                for det in detections
                if abs((date.fromisoformat(det["date"]) - ev_date).days) <= TOLERANCE_DAYS
            ),
            None,
        )
        event_log.append(
            {
                "event_id": event_id,
                "label": label,
                "expected_date": ev_date.isoformat(),
                "detected": hit is not None,
                "fired_date": hit["date"] if hit else None,
                "magnitude": hit["magnitude"] if hit else None,
                "baseline": hit["baseline"] if hit else None,
                "lead_lag_days": (date.fromisoformat(hit["date"]) - ev_date).days if hit else None,
                "all_detections": detections,
            }
        )

    if not args.dry_run:
        engine = get_engine()
        session_factory = get_session_factory(engine)
        cfg = SimpleNamespace(
            name="detik-search",
            base_url="https://www.detik.com",
            config_path="detik-search",
            is_active=True,
        )
        with session_factory() as db:
            source = get_or_create_source(db, cfg)
            persisted = persist_articles(
                db,
                source,
                [
                    {
                        "url": item["url"],
                        "canonical_url": item["canonical_url"],
                        "title": item["title"],
                        "published_at": item["published_at"],
                        "language": "id",
                    }
                    for item in all_items.values()
                ],
            )
            db.commit()
            print(
                json.dumps(
                    {
                        "persisted_found": persisted.found,
                        "persisted_new": persisted.new,
                        "unique_urls": len(all_items),
                    }
                ),
                flush=True,
            )

    output = {
        "config": {
            "lookback_days": config.lookback_days,
            "k_std": config.k_std,
            "min_count": config.min_count,
            "cooldown_hours": config.cooldown_hours,
            "method": config.method,
            "tolerance_days": TOLERANCE_DAYS,
        },
        "evaluation_window": {"start": f"{YEAR}-01-01", "end": f"{YEAR}-12-31"},
        "result": result,
        "events": event_log,
    }
    print("RESULT_JSON=" + json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
