# isu-radar

Indonesian news media-monitoring pipeline: crawls news sources, extracts embeddings and sentiment via ONNX Runtime, clusters topics, persists to PostgreSQL + pgvector, dispatches alerts, and serves a Streamlit Newsroom Radar dashboard.

## Architecture

- **spiders/**: Scrapling-based news crawlers
- **pipeline/**: Crawl orchestration, SQLAlchemy models, DB persistence
- **nlp/**: ONNX-based embeddings, sentiment, and HDBSCAN/UMAP clustering (no PyTorch/sentence-transformers)
- **alerts/**: Spike detection into PostgreSQL `alerts` table (surfaced via In-app Alert Center)
- **dashboard/**: Streamlit Newsroom Radar UI
- **db**: PostgreSQL 16 with `pgvector` (`mem_limit: 220m`, `shared_buffers=64MB`, `work_mem=2MB`, `max_connections=15`)

## Setup (web-first, no commands)

Prerequisite: Docker Desktop installed. The project `.venv` is already prepared by
the developer once (`uv sync --extra dev`); after that everything is done from the
web UI.

1. Double-click **`start.bat`** in the project folder. It starts the local
   Streamlit dashboard at **http://localhost:8501** (bound to `127.0.0.1` only)
   and opens the browser. `start.bat` does not touch Docker.
2. Look at the sidebar status chips: **DOCKER** and **DB** are green when ready,
   red when not connected. Open **Setup & Verify** from the sidebar.
3. Follow the checklist top to bottom. Each item has a status (green / yellow /
   red), the cause, and an action button:
   - **Docker CLI / daemon** — click *Start Docker Desktop* if the daemon is red,
     wait 30-60 seconds, then click *Refresh checks*.
   - **.env** — click *Create .env from template* if missing. *Open Settings*
     edits `POSTGRES_*`, `DATABASE_URL`, scheduler intervals, and model path.
   - **Database container** — click *Start Stack (db only)* to run
     `docker compose up -d --wait db`.
   - **Migrations** — click *Run Migrations*.
   - **Portal configs** — must be valid YAML (edit in Control > Portals).
   - **ONNX model** — yellow means not cached yet; click *Test Model / Download*
     (needs internet) or set `EMBED_MODEL_DIR` to a local model folder.
   - **Articles** — click *Crawl Now*. Then open **Control > Jobs** and run
     *Run NLP* (`all`), *Topics*, and *Alerts* (or *Full Cycle* next time).
4. Open **Search**. The latest 20 articles appear immediately even with an empty
   query. Search keywords, open **Article detail** for snippet/entities/sentiment,
   and click **Buka artikel asli** to open the original article. Only short
   snippets and links are shown (PRD §8).

Everything else is in **Control**:

- **Jobs** — Crawl Now, Topics, Alerts, NLP stages (ner / sentiment / embeddings /
  all), Full Cycle. Output streams live and errors get troubleshooting hints.
- **Scheduler** — crawl/NLP/alerts intervals and topics cron hour/minute (saved
  to `.env`), and restart the pipeline container.
- **Portals** — toggle `is_active`, edit YAML with validation, or add a portal.
- **Settings** — edit whitelisted `.env` values (restart `start.bat` after DB
  changes; restart pipeline container after scheduler changes).
- **Containers** — `docker compose ps`, up/restart/stop per service, last 100 log
  lines with troubleshooting hints. Do not start the `dashboard` container while
  the local dashboard uses port 8501.

### Troubleshooting quick reference

`Setup & Verify` also has a searchable troubleshooting section and automatically
matches errors from the last action log. Common cases:

| Symptom | Fix |
|---|---|
| `Cannot connect to the Docker daemon` | Start Docker Desktop, wait, Refresh checks. |
| `port is already allocated` / `address already in use` | Change `POSTGRES_PORT` in Settings (e.g. 5433) and update the port inside `DATABASE_URL`, then Start Stack. For 8501, close the other Streamlit process. |
| `password authentication failed` | Password differs from the existing `postgres_data` volume. Align `POSTGRES_PASSWORD` / `DATABASE_URL`, or reset with `docker compose down -v` (**deletes all local data**). |
| `connection refused` | DB container not healthy yet; wait, Start Stack, check Container logs. |
| `relation "..." does not exist` | Click Run Migrations. |
| Model download fails | Check internet/proxy, retry Test Model, or set `EMBED_MODEL_DIR`. |
| `robots.txt` / `403` | Increase `download_delay` in Portals, pick another portal, or disable it. Do not bypass robots.txt. |
| `docker` not recognized | Install Docker Desktop, close and reopen `start.bat`. |

## Developer CLI (optional)

- Run pipeline crawl directly:
  ```bash
  uv run python -m pipeline.crawl
  ```
- Run Streamlit dashboard directly:
  ```bash
  uv run streamlit run dashboard/app.py --server.address 127.0.0.1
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
