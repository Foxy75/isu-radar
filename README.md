# isu-radar

Indonesian news media-monitoring pipeline: crawls news sources, extracts embeddings and sentiment via ONNX Runtime, clusters topics, persists to PostgreSQL + pgvector, dispatches alerts, and serves a Streamlit Newsroom Radar dashboard.

## Architecture

- **spiders/**: Scrapling-based news crawlers
- **pipeline/**: Crawl orchestration, SQLAlchemy models, DB persistence
- **nlp/**: ONNX-based embeddings, sentiment, and HDBSCAN/UMAP clustering (no PyTorch/sentence-transformers)
- **alerts/**: Spike detection into PostgreSQL `alerts` table (surfaced via In-app Alert Center)
- **dashboard/**: Streamlit Newsroom Radar UI
- **db**: PostgreSQL 16 with `pgvector` (`mem_limit: 220m`, `shared_buffers=64MB`, `work_mem=2MB`, `max_connections=15`)

## Setup

1. Copy environment template:
   ```bash
   cp .env.example .env
   ```
2. Start services with Docker Compose:
   ```bash
   docker compose up -d --build
   ```
3. Local development with `uv`:
   ```bash
   uv sync --extra dev
   uv run alembic upgrade head
   ```

## CLI Usage

- Run pipeline crawl:
  ```bash
  uv run python -m pipeline.crawl
  ```
- Run Streamlit dashboard:
  ```bash
  uv run streamlit run dashboard/app.py
  ```
- Lint and test:
  ```bash
  uv run ruff check .
  uv run pytest -q
  ```

## Demo

![IsuRadar demo](docs/demo.gif)

| Overview | Issue Explorer | Entity Watch |
|---|---|---|
| ![Overview](docs/screenshots/overview.png) | ![Issue Explorer](docs/screenshots/issue_explorer.png) | ![Entity Watch](docs/screenshots/entity_watch.png) |

| Alerts | Scraper Health | Search |
|---|---|---|
| ![Alerts](docs/screenshots/alerts.png) | ![Scraper Health](docs/screenshots/scraper_health.png) | ![Search](docs/screenshots/search.png) |

## Evaluation Summary

- **Sentiment**: 3-class model (negative/neutral/positive) served as INT8 ONNX. Full report in [eval/sentiment_report.md](eval/sentiment_report.md) — _pending labeled evaluation CSV and Colab T4 export (see checkpoint below)_.
- **Spike detection**: retrospective validation on 5 owner-supplied 2026 event topics (BBM geopolitik, Kabinet Prabowo, IHSG, korupsi MBG, keracunan MBG): **recall 1.00 (5/5)**, **19 false positives** across 5 keyword series. Details and methodology in [eval/spike_eval.md](eval/spike_eval.md).
- **End-to-end verification**: all 6 dashboard pages verified on empty and populated PostgreSQL via headless Chromium; Alert Acknowledge button confirmed to update `alerts.notified_at`.

## Measured Metrics (Stage 5)

Measured on local Windows host, 2026-12-17 (raw numbers in [eval/metrics.json](eval/metrics.json)):

- **Peak RAM (`db`)**: 54.4 MiB (container limit 220 MiB)
- **Peak RAM (`pipeline`, alerts dry-run)**: 40.7 MB
- **Peak RAM (`dashboard` Streamlit RSS)**: 412.2 MB
- **Total**: well under the 900 MB budget
- **Sentiment Eval F1 / Accuracy**: _TBD — awaiting labeled CSV (300-500 rows) and Colab T4 ONNX export_

## Responsible Scraping

Per PRD §8: the dashboard shows only short snippets and links to the original article URL. No full-text republishing. Crawl intervals respect robots.txt and per-portal rate limits configured in `spiders/configs/`.

## Limitations

- Single-node localhost deployment; no cloud hosting, no external alert channels (alert center is in-app only).
- NLP models are distilled ONNX INT8 exports; accuracy is below fp32/full-transformer baselines (see eval reports).
- Topic clustering quality depends on corpus volume; small datasets may yield few or no clusters (HDBSCAN noise points excluded).
- Sentiment evaluation is incomplete until the user-supplied labeled data and Colab T4 export are provided.
