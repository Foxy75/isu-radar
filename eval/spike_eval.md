# Spike Detector Retrospective Evaluation

> Grounded evaluation template per `PRD.md` §5.3 (FR-3.3) and §11. No metric may be reported unless measured on real collected articles and owner-supplied known events.

## 1. Detector Configuration Under Test

| Parameter | Default Value | Notes |
|---|---|---|
| `lookback_days` | `14` | Rolling prior window in days |
| `k_std` | `2.0` | Standard-deviation multiplier above baseline |
| `min_count` | `5` | Minimum daily article count guard |
| `cooldown_hours` | `24` | Ongoing-spike alert deduplication window |
| `method` | `zscore` (`ewma` optional) | Baseline estimator |
| `tolerance_days` | `1` | Window around known event date for recall |

## 2. Known Historical Events (Owner Input Required)

| Event ID | Subject Type | Subject Label / Canonical Entity | Expected Event Date (`YYYY-MM-DD`) | Notes |
|---|---|---|---|---|
| E1 | `PENDING USER INPUT` | `PENDING USER INPUT` | `PENDING USER INPUT` | — |
| E2 | `PENDING USER INPUT` | `PENDING USER INPUT` | `PENDING USER INPUT` | — |
| E3 | `PENDING USER INPUT` | `PENDING USER INPUT` | `PENDING USER INPUT` | — |

## 3. Retrospective Results

- **Evaluation window:** `PENDING USER INPUT`
- **Total known events:** `PENDING USER INPUT`
- **Detected events:** `PENDING USER INPUT`
- **Recall:** `PENDING USER INPUT`
- **False positives:** `PENDING USER INPUT`

### Per-Event Detection Log

| Event ID | Detected? | Fired Date | Magnitude | Baseline | Lead / Lag (days) |
|---|---|---|---|---|---|
| E1 | `PENDING USER INPUT` | `PENDING USER INPUT` | `PENDING USER INPUT` | `PENDING USER INPUT` | `PENDING USER INPUT` |

### Documented False Positives

- `PENDING USER INPUT`: record date, subject, magnitude vs. baseline, and likely cause (e.g., holiday baseline drop, topic-label split, noisy crawl day).
