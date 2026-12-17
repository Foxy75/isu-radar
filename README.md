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

## Measured Metrics (Stage 5)

- **Peak RAM (`db`)**: _TBD (Stage 5)_
- **Peak RAM (`pipeline`)**: _TBD (Stage 5)_
- **Peak RAM (`dashboard`)**: _TBD (Stage 5)_
- **Sentiment Eval F1 / Accuracy**: _TBD (Stage 5)_
