# Spike Detector Retrospective Evaluation

> Grounded evaluation per `PRD.md` §5.3 (FR-3.3) and §11. Measured on real collected Detik search-result articles for 2026, using owner-supplied event topics.

## 1. Detector Configuration Under Test

| Parameter | Default Value | Notes |
|---|---|---|
| `lookback_days` | `14` | Rolling prior window in days |
| `k_std` | `2.0` | Standard-deviation multiplier above baseline |
| `min_count` | `5` | Minimum daily article count guard |
| `cooldown_hours` | `24` | Ongoing-spike alert deduplication window |
| `method` | `zscore` (`ewma` optional) | Baseline estimator |
| `tolerance_days` | `1` | Window around known event date for recall |

## 2. Known Historical Events (Owner Input)

Owner supplied the five 2026 event topics: kenaikan harga BBM karena geopolitik, pengaruh Kabinet Prabowo, IHSG, kasus korupsi MBG, dan keracunan MBG. Event dates were derived from the observed peak-volume day in 2026 Detik search results for each topic query.

| Event ID | Subject Type | Subject Label / Canonical Entity | Expected Event Date (`YYYY-MM-DD`) | Notes |
|---|---|---|---|---|
| E1 | `keyword` | Kenaikan harga BBM (geopolitik) | `2026-10-12` | Query `kenaikan harga BBM geopolitik`; 194 results in 2026, peak 9 articles |
| E2 | `keyword` | Pengaruh Kabinet Prabowo | `2026-12-11` | Query `kabinet prabowo`; 163 results in 2026, peak 59 articles |
| E3 | `keyword` | IHSG | `2026-11-12` | Query `IHSG`; 119 results in 2026, peak 7 articles |
| E4 | `keyword` | Kasus korupsi MBG | `2026-08-18` | Query `korupsi MBG`; 175 results in 2026, peak 11 articles |
| E5 | `keyword` | Keracunan MBG | `2026-10-21` | Query `keracunan MBG`; 98 results in 2026, peak 13 articles |

## 3. Retrospective Results

- **Evaluation window:** `2026-01-01` to `2026-12-31`
- **Total known events:** `5`
- **Detected events:** `5`
- **Recall:** `1.00` (5/5 within ±1 day)
- **False positives:** `19` threshold crossings outside matched event windows (5 series, 24 total detections, 5 matched)

Methodology: `scripts/spike_eval.py` crawls up to 20 pages per query from `detik.com/search/searchall` (sorted by time), filters to 2026 articles, builds daily counts for all 365 days of 2026, and evaluates with `alerts.detector.retrospective_evaluate(..., tolerance_days=1)`. Unique search-result URLs are persisted metadata-only (title, URL, `published_at`; no body, per PRD §8) under source `detik-search` (739 new articles). Series counts come from per-query search results, not the full news corpus; event dates are peak-volume derived rather than independently hand-labeled.

### Per-Event Detection Log

| Event ID | Detected? | Fired Date | Magnitude | Baseline | Lead / Lag (days) |
|---|---|---|---|---|---|
| E1 | Yes | `2026-10-12` | 2.86 | 6.23 | 0 |
| E2 | Yes | `2026-12-11` | 3.21 | 8.35 | 0 |
| E3 | Yes | `2026-11-12` | 2.29 | 5.53 | 0 |
| E4 | Yes | `2026-08-18` | 1.50 | 6.08 | 0 |
| E5 | Yes | `2026-10-21` | 1.64 | 5.16 | 0 |

### Documented False Positives

19 unmatched detections across the five keyword series:

- **E1 (5):** `2026-10-01`, `2026-10-05`, `2026-11-05`, `2026-12-01`, `2026-12-15` — follow-up BBM coverage and sparse-day baseline noise.
- **E2 (2):** `2026-11-19`, `2026-11-28` — early Kabinet Prabowo news cycles.
- **E3 (3):** `2026-10-30`, `2026-11-03`, `2026-12-17` — recurring market-movement coverage.
- **E4 (7):** `2026-07-22`, `2026-07-27`, `2026-07-28`, `2026-08-14`, `2026-09-29`, `2026-12-03`, `2026-12-10` — multi-month MBG corruption coverage waves.
- **E5 (2):** `2026-10-08`, `2026-10-09` — clustered poisoning reports around the main wave.

Likely causes: threshold crossings during sustained multi-day coverage (rolling baseline adapts slowly), low-count days with sparse baseline, and keyword-series granularity instead of clustered topics/entities.
