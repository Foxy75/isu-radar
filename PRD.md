# PRD: IsuRadar

> Indonesian news media-monitoring and issue-tracking platform.
> Adaptive scraping (Scrapling) + Indonesian NLP + spike alerts + dashboard.

**Status:** Draft v1.0 | **Owner:** (portfolio project, solo developer) | **Handoff:** to coding agent "Argon"

---

## 0. How to use this document (read first, Argon)

1. This PRD is the source of truth. If something is unclear or conflicts, **ask the owner**; do not guess.
2. Work on **one phase and one small task at a time**. Do not build features outside the current phase.
3. **Never invent library APIs.** For Scrapling, Streamlit, BERTopic, and Hugging Face, read the official docs (or the installed package source) before writing code. If you cannot verify a method name, say so.
4. After each task: run tests, show a short summary of what changed, and propose the next task. Wait for approval before large changes.
5. The owner must understand every file (this is for job interviews). Prefer simple, readable code over clever abstractions. Add short comments explaining *why*.
6. Commit after each completed task with a clear message.

---

## 1. Overview

### 1.1 Problem
Organizations need to know what Indonesian media is saying, which issues are rising, who is involved, and how coverage feels, without reading hundreds of articles daily. Manual monitoring is slow, and naive scrapers break whenever a website changes its layout.

### 1.2 Solution
IsuRadar crawls Indonesian news portals on a schedule, stores clean structured articles, enriches them with NLP (entities, sentiment, topics), detects abnormal spikes in coverage, and presents everything in an interactive dashboard with alerts.

### 1.3 Purpose of the project
Portfolio project demonstrating data-engineering + NLP skills for a media-intelligence / big-data company. It should look and behave like a small real product, not a tutorial script.

### 1.4 Goals
- G1: Reliable, polite, incremental crawling of 3 portals (MVP), extensible to 8-10.
- G2: Adding a new portal requires **only a YAML config file**, no Python changes.
- G3: Scrapers survive minor layout changes via Scrapling's adaptive feature (demonstrated by a test).
- G4: Indonesian NER, sentiment, and topic clustering, with **honestly measured** quality.
- G5: Automatic spike detection with notifications.
- G6: Streamlit dashboard usable by a non-technical viewer (HR/recruiter) with a live demo.
- G7: Professional engineering: Docker, tests, CI, documentation.

### 1.5 Non-goals
- No bypassing of paywalls, logins, or sites that prohibit scraping.
- No social media scraping or personal user data collection.
- No real-time (sub-minute) streaming. Hourly/daily batch is enough.
- No user accounts, multi-tenancy, or billing.
- No custom-trained LLM. Use existing pretrained models; fine-tune only where specified.

---

## 2. Users and use cases

| Persona | Need | Example |
|---|---|---|
| Media analyst (primary) | See trending issues and sentiment fast | "What topics spiked today?" |
| PR / communications officer | Track coverage of an organization or person | "How is coverage about X this week?" |
| Recruiter / reviewer (demo audience) | Quickly judge engineering quality | Opens live demo and README |

Key use cases:
- UC1: View overview of today's volume, top topics, and sentiment.
- UC2: Explore one topic over time with representative articles.
- UC3: Search an entity (person/organization) and see trend, sentiment, and co-mentioned entities.
- UC4: Receive an alert when a topic or entity's coverage spikes.
- UC5: Check scraper health per source.

---

## 3. Scope by phase

| Phase | Name | Outcome |
|---|---|---|
| 1 | Foundation | Repo, Docker + Postgres, schema, 3 spiders, dedup, crawl health |
| 2 | NLP | NER, labeled dataset, sentiment evaluation, embeddings |
| 3 | Insight | Topic clustering, spike detection, alerts, scheduler |
| 4 | Product | Dashboard, CI, deployment, README, demo assets |

Stretch (only after Phase 4): entity-targeted sentiment, entity relationship graph, RAG Q&A over articles.

---

## 4. System architecture

```
News portals
   │  (RSS/sitemap -> article URLs)
   ▼
Scrapling Spiders (YAML-configured per source)
   │
   ├─► raw_html store (files or table)
   ▼
Cleaning + Dedup ──► PostgreSQL
                        │
                        ├─► NLP worker: NER, sentiment, embeddings
                        ├─► Topic job (BERTopic, daily)
                        ├─► Spike detector ──► PostgreSQL `alerts` ──► In-app Alert Center
                        ▼
                 Streamlit dashboard
```

### 4.1 Tech stack
- Python 3.11+
- Scrapling (spiders/fetchers), PyYAML
- PostgreSQL 16, SQLAlchemy 2.x, Alembic (migrations)
- Pydantic (validation/config), python-dotenv
- Hugging Face Transformers, PyTorch (CPU is acceptable)
- BERTopic + multilingual sentence-embedding model (candidate: a multilingual MiniLM; verify choice)
- Streamlit, Plotly
- pytest, ruff, GitHub Actions, Docker Compose
- APScheduler (or cron in container) for scheduling

---

## 5. Functional requirements

### 5.1 Crawling (Phase 1)

**FR-1.1 Source configuration.** Each portal is a YAML file in `spiders/configs/`. Example schema (final field names may be refined, keep it simple):

```yaml
name: example_portal
base_url: https://example.com
discovery:
  type: rss            # rss | sitemap | listing
  urls:
    - https://example.com/rss
article:
  title: "<css selector>"
  body: "<css selector>"
  published_at: "<css selector or meta tag>"
  author: "<css selector, optional>"
  date_format: "<strptime format>"
  timezone: Asia/Jakarta
rate_limit:
  delay_seconds: 2
  concurrency: 2
```

**FR-1.2 Discovery.** Find new article URLs via RSS/sitemap/listing pages. Skip URLs already stored (incremental crawl).

**FR-1.3 Extraction.** Spider fetches each article and extracts title, body text, published time (convert to UTC, keep original timezone info), author (optional), canonical URL.

**FR-1.4 Raw storage.** Save raw HTML before parsing so articles can be re-parsed without re-crawling.

**FR-1.5 Adaptive parsing.** Use Scrapling's adaptive capability for key selectors. Provide a test/demo that simulates a layout change (modified HTML fixture) and shows extraction still works. Verify exact API in official docs.

**FR-1.6 Politeness.**
- Check and respect `robots.txt`.
- Configurable delay and concurrency per source.
- Clear custom User-Agent with a contact/repo URL.
- Retry with backoff on transient errors; never hammer a failing site.

**FR-1.7 Dedup.** Dedup by canonical URL and by `content_hash` (normalized title+body). Optional near-duplicate detection (MinHash) can be Phase 2+.

**FR-1.8 Crawl health.** Every crawl run writes a `crawl_runs` record: source, started/finished, pages attempted, succeeded, failed, selector-failure count, avg latency, error summary.

**FR-1.9 Failure handling.** One failing source or article must not stop the run. Log structured errors.

### 5.2 NLP enrichment (Phase 2)

**FR-2.1 NER.** Extract persons, organizations, locations. Start from an existing Indonesian NER model (candidate: `cahya/bert-base-indonesian-NER`; verify label set and license). Normalize entity names with an alias table (e.g., common short names -> canonical name). Store mentions with article id, entity text, canonical id, type.

**FR-2.2 Sentiment (important caveat).** Off-the-shelf Indonesian sentiment models (e.g., `taufiqdp/indonesian-sentiment`) were trained on reviews/comments, not news, so quality on news may drop (news is often neutral). Therefore:
1. Build a **labeled evaluation set** of 300-500 articles (stratified across sources/topics; owner labels manually; labels: negative/neutral/positive).
2. Evaluate and compare: (a) TF-IDF + Logistic Regression baseline, (b) off-the-shelf model, (c) fine-tuned IndoBERT (base: `indolem/indobert-base-uncased`).
3. Report macro-F1, per-class precision/recall, and confusion matrix in `eval/` and README.
4. Use the best model in the pipeline. Document limitations honestly.

Fine-tuning may be done on Colab; keep training scripts in `eval/` or `nlp/train/`.

**FR-2.3 Embeddings.** Generate and store embeddings (pgvector optional; otherwise store as file/array) for topic modeling and similarity.

**FR-2.4 Idempotent enrichment.** NLP worker processes only articles not yet enriched (or model-version changed). Store model name/version with each result.

### 5.3 Topics, spikes, alerts (Phase 3)

**FR-3.1 Topic clustering.** Run BERTopic on a rolling window (e.g., last 7-30 days), daily. Store topics with auto-generated keyword labels and article assignments. Handle topic drift reasonably (simple approach is fine; document it).

**FR-3.2 Spike detection.** For each topic and for tracked entities, compute daily (and optionally hourly) mention counts. Flag a spike when the count exceeds a rolling baseline (14-day mean + k*std, or EWMA) **and** a minimum absolute count. Parameters configurable.

**FR-3.3 Retrospective validation.** Evaluate the detector against a short list of known past events (owner provides) and report whether/when it fired. Document false positives.

**FR-3.4 Alerts.** On spike, write an `alerts` record (what, when, magnitude, top articles) in PostgreSQL and surface it in the dashboard In-app Alert Center (unread badge, `st.toast`, and Acknowledge button). Avoid duplicate alerts for the same ongoing spike.

**FR-3.5 Scheduler.** Run crawl, NLP, topic, and spike jobs on configurable schedules, with logs.

### 5.4 Dashboard (Phase 4)

Streamlit multi-page app. All pages must handle empty data gracefully.

| Page | Contents |
|---|---|
| Overview | KPIs (articles today, active sources, rising topics), volume trend, trending topics, sentiment split |
| Issue Explorer | Select topic: timeline, sentiment distribution, keywords, top entities, representative articles (with links to originals) |
| Entity Watch | Search entity: mention trend, sentiment split, co-mentioned entities, recent articles |
| Alerts | Spike history with reason and links |
| Scraper Health | Per-source success rate, latency, selector failures, last run status |
| Search | Full-text search (Postgres `tsvector`, Indonesian or simple config) with filters (date, source, sentiment) |

Requirements: date-range filter on every page, caching for heavy queries, readable charts (Plotly), clean layout. Show a short "About / limitations" section.

---

## 6. Data model (initial, refine via migrations)

- `sources` (id, name, base_url, config_path, is_active)
- `crawl_runs` (id, source_id, started_at, finished_at, pages_attempted, pages_ok, pages_failed, selector_failures, avg_latency_ms, error_summary)
- `articles` (id, source_id, url, canonical_url UNIQUE, title, body, author, published_at, scraped_at, content_hash UNIQUE, raw_html_ref, language)
- `entities` (id, canonical_name, type) and `entity_aliases` (entity_id, alias)
- `article_entities` (article_id, entity_id, mention_text, count)
- `article_sentiment` (article_id, label, score, model_name, model_version)
- `article_embeddings` (article_id, vector, model_name)
- `topics` (id, label, keywords, created_for_date)
- `article_topics` (article_id, topic_id, probability)
- `alerts` (id, kind, subject_type, subject_id, detected_at, magnitude, baseline, details_json, notified_at)

Add indexes on `published_at`, `source_id`, and full-text search vector.

---

## 7. Non-functional requirements

- **Reliability:** crawl of one source never blocks others; retries with backoff.
- **Performance (targets, to be measured and reported, not assumed):** crawl throughput and NLP throughput measured on a reference machine and documented.
- **Reproducibility:** `docker compose up` brings up DB + app; `.env.example` provided; pinned dependency versions.
- **Observability:** structured logs; crawl health visible in dashboard.
- **Security:** no secrets in repo; config via environment variables.
- **Quality:** ruff clean; type hints on all functions; pytest coverage for core logic (parsers, dedup, spike detector, config loading). Tests must not depend on live websites (use saved HTML fixtures).
- **Portability:** runs on Linux/macOS/Windows via Docker.

---

## 8. Legal and ethical constraints

- Respect `robots.txt` and each site's Terms of Service; if a site prohibits scraping, do not scrape it (use RSS or skip).
- Rate limit conservatively; identify the bot in the User-Agent.
- Do not republish full article text in the public demo. Show title, snippet, and link to the original.
- Do not collect user comments or personal data. Entity analysis concerns public figures/organizations in published news.
- Do not use stealth/anti-bot-evasion features against sites that block automated access.
- README must include a short "Responsible scraping" section.

---

## 9. Repository layout

```
isu-radar/
├── AGENTS.md
├── PRD.md
├── README.md
├── pyproject.toml
├── docker-compose.yml
├── .env.example
├── alembic/
├── spiders/
│   ├── configs/            # one YAML per portal
│   └── ...
├── pipeline/               # cleaning, dedup, loaders
├── nlp/                    # ner, sentiment, embeddings, topics
├── alerts/                 # spike detector, notifier
├── scheduler/
├── dashboard/              # Streamlit pages
├── eval/                   # labeled data, notebooks, reports
├── tests/
│   └── fixtures/           # saved HTML
└── .github/workflows/ci.yml
```

---

## 10. Milestones and acceptance criteria

### Phase 1: Foundation
- [ ] `docker compose up` starts Postgres; migrations create the schema.
- [ ] 3 portals crawl via YAML configs only; adding a 4th requires no Python change (demonstrated).
- [ ] Incremental crawl: re-running does not duplicate articles.
- [ ] Raw HTML stored; `crawl_runs` populated.
- [ ] Adaptive-parsing test passes with a modified-layout fixture.
- [ ] Tests run offline using fixtures; CI green.

### Phase 2: NLP
- [ ] NER runs on stored articles; entity alias normalization works for a documented sample.
- [ ] Labeled set (300-500) committed (or described if licensing prevents sharing text).
- [ ] Sentiment comparison report with macro-F1 and confusion matrices for all three approaches.
- [ ] Enrichment is idempotent and records model versions.

### Phase 3: Insight
- [ ] Daily BERTopic job produces labeled topics.
- [ ] Spike detector implemented with configurable parameters and unit tests.
- [ ] Retrospective validation documented.
- [ ] Spike alert written to PostgreSQL and surfaced in In-app Alert Center; no duplicate alerts.
- [ ] Scheduler runs all jobs end-to-end.

### Phase 4: Product
- [ ] All six dashboard pages functional with real data and empty-state handling.
- [ ] Deployed live demo (VPS or managed hosting) and a backup demo GIF/video in README.
- [ ] README includes: overview, architecture diagram, setup, screenshots/GIF, evaluation results, limitations, responsible-scraping section, design decisions.
- [ ] CI runs lint + tests on every push.

---

## 11. Success metrics (measure and report honestly)

- Number of sources, articles collected, and unique-article rate after dedup.
- Crawl success rate per source (from `crawl_runs`).
- Extraction accuracy on a manually checked sample (e.g., 50 articles per source: title/body/date correct).
- Sentiment macro-F1 on held-out labeled set.
- NER spot-check precision on a manual sample.
- Spike detector: detected known events vs. false positives.
- Pipeline throughput (articles/minute) on stated hardware.

No number may appear in the README or CV unless it comes from an actual measurement.

---

## 12. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Sites change layout | Adaptive parsing, YAML configs, raw HTML storage, health dashboard |
| Sites block or rate-limit | Polite crawling, RSS/sitemap first, drop problematic sources |
| Sentiment poor on news | Own labeled set, compare 3 approaches, report limitations |
| Topic modeling unstable | Rolling window, documented limits, keyword labels |
| Scope creep | Strict phases, non-goals, one task at a time |
| Heavy models on weak hardware | Batch inference, CPU-friendly models, Colab for fine-tuning |
| Legal concerns | Section 8 rules, no full-text republishing in demo |

---

## 13. Open questions (ask the owner before assuming)

1. Which 3 portals first? (Check robots.txt/ToS and RSS availability for each.)
2. Hosting target: full localhost (`http://localhost:8501`) with direct PostgreSQL (no cloud/SQLite snapshot).
3. Alert channel: In-app Alert Center (badge + `st.toast` + Acknowledge button, no Telegram bot).
4. Hours per week available (affects scope of Phase 2 labeling and stretch goals)?
5. Hardware available locally (GPU or CPU only)?
6. Preferred embedding model if multiple candidates perform similarly?

---

## 14. Suggested first task for Argon

> Read `PRD.md` and `AGENTS.md`. Phase 1, step 1 only: scaffold the repo (folder structure, `pyproject.toml`, `docker-compose.yml` with Postgres, `.env.example`), SQLAlchemy models + Alembic migration for `sources`, `articles`, `crawl_runs`, and one pytest that verifies the schema can be created. Do not write spiders yet. Present a short plan first and wait for approval.
