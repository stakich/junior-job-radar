# Junior Job Radar

Junior Job Radar is a Python portfolio project that collects job listings, stores them in PostgreSQL, and extracts seniority and work mode from their titles and descriptions with a local language model. A FastAPI service exposes the listings and their saved analyses. The demo uses [Fake Python Jobs](https://realpython.github.io/fake-jobs/), local HTML fixtures for structured job posting discovery, and the public Conga and Insurify job boards on Greenhouse.

## Features

- Scrape Fake Python Jobs or start from a listing URL with `JobPosting` JSON-LD.
- Discover candidate links on a careers page, follow them, and export normalized listings as JSON Lines (JSONL).
- Sync one or more Greenhouse boards, import listings for Bulgaria, and mark removed listings inactive after a verified complete crawl.
- Run a multi-board refresh followed by one bounded AI batch from a single command or a local cron schedule.
- Validate and import the export into PostgreSQL. Reimporting updates existing listings by source and listing key.
- Analyze a single job or a bounded batch with Ollama and Qwen3 4B. The model reads the title and description and returns seniority and work mode with separate supporting quotes.
- Search active jobs by text, city, seniority, and work mode. Retrieve paginated results and view the current AI analysis in the job detail endpoint.

## Technology stack

| Component | Role |
| --- | --- |
| Python 3.12 | Application and command-line scripts |
| FastAPI and Uvicorn | HTTP endpoints and interactive Swagger documentation |
| Pydantic 2 | Validation of imported records, model output, and API responses |
| Scrapy | Listing discovery, detail page requests, and JSONL export |
| PostgreSQL 16, SQLAlchemy 2, and psycopg 3 | Persistent storage, SQL queries, and upserts |
| Alembic | Versioned database migrations |
| Ollama and `qwen3:4b` | Local structured seniority and work-mode analysis |
| Docker Compose | Local PostgreSQL service and data volume |
| pytest and FastAPI TestClient | Automated API, import, and structured-data checks |

## Architecture

```mermaid
flowchart TD
    Source["Fake Python Jobs"] --> Scraper["Scrapy spiders"]
    Direct["Job or careers page URL"] --> Scraper
    Greenhouse["Greenhouse Job Board API"] --> Scraper
    Scraper --> Export["JSONL export"]
    Export --> Import["Import command"]
    Import --> DB[("PostgreSQL")]
    DB --> Analyze["Enrichment command"]
    Analyze <-->|"Title, description, and structured result"| Ollama["Ollama"]
    Analyze --> DB
    API["FastAPI"] -->|"Read listings and saved analyses"| DB
    Client["Client or Swagger UI"] --> API
```

### Design decisions

| Decision | Why |
| --- | --- |
| JSONL between scraping and import | The export is easy to inspect and replay. An import can be retried from the same file without fetching the site again. |
| Source-specific listing identity | `job` is unique on `(source_key, source_job_key)`. PostgreSQL can update the corresponding row on repeat imports while preserving its internal ID and first-seen time. The Fake Python Jobs spider uses the last URL path component. The JSON-LD spider derives the key from a SHA-256 hash of the URL after removing its fragment. Greenhouse uses the board token and the published job ID. |
| Separate table for AI results | `job_analysis` links to `job` and identifies a result by `(job_id, content_hash, model_version, prompt_version)`. The same combination can be updated in place. A changed input or version can have a separate analysis. |
| SHA-256 for input versioning | The hash covers the title, original location, and description. The detail endpoint displays an analysis only when its hash, model tag, and prompt version match the current values. The current model is identified by its configured Ollama tag. |
| Structured results with evidence | The model returns seniority and work mode with a quote for each known label. Pydantic validates allowed labels, and application code verifies that evidence appears verbatim in the original title or description. A junior label also requires an explicit junior or entry-level signal in its quote, including supported Bulgarian forms such as `младши`. |
| Analysis outside the HTTP request | The single-job or batch command reads a job and saves the model result. The batch selects active jobs without a matching input hash, model, and prompt version. API requests read the prepared data from PostgreSQL. |
| Structured discovery | The JSON-LD spider uses simple URL-path rules to discover candidates on a careers page, then checks each candidate for a `JobPosting` object. The normalizer handles plain or HTML descriptions and maps the first location object to the current single-city schema. |
| Alembic migrations | A fresh database can be brought to the same schema with the migration files committed to Git. |

### Data model

| Table | Responsibility |
| --- | --- |
| `job` | Source identity, listing URL, title, employer, location, description, content hash, activity status, and first/last-seen timestamps |
| `job_analysis` | Listing ID, input hash, model tag, prompt version, seniority, work mode, supporting quotes, and analysis timestamp |
| `job_analysis_failure` | Count of invalid model responses per listing, input hash, model tag, and prompt version |

Seniority is one of `intern`, `junior`, `both`, `other`, or `unknown`. Work mode is `onsite`, `hybrid`, `remote`, or `unknown`. Older analysis rows can have a null work mode. An explicit `unknown` means the current analysis could not establish the mode.

## Run locally

### Prerequisites

- Python 3.12
- Docker with the Compose plugin
- Ollama for the AI demo. See the [Linux setup guide](https://docs.ollama.com/linux).
- Git and curl for the command-line examples

Run the following from the repository root:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Create a local `.env` in the repository root and use the same development password in both entries:

```dotenv
POSTGRES_PASSWORD=job_radar_dev
DATABASE_URL=postgresql+psycopg://job_radar:job_radar_dev@127.0.0.1:5434/job_radar
```

Docker Compose publishes PostgreSQL on loopback port `5434`. Keep the port in `DATABASE_URL` in sync with the host port in `compose.yaml`. Store deployment credentials in the environment.

Start PostgreSQL and check its readiness:

```bash
docker compose up -d db
docker compose exec db pg_isready -U job_radar -d job_radar
```

Once PostgreSQL reports that it is accepting connections:

```bash
python -m alembic upgrade head
python -m app.seed
python -m uvicorn app.main:app --reload --port 8001
```

Open [Swagger UI](http://127.0.0.1:8001/docs). The seed command creates two demo listings and can be run again without creating duplicate records.

## Try the portfolio demo

Keep Uvicorn running and use a second terminal with `.venv` active.

### Scrape and import a sample

```bash
python -m scrapy runspider app/crawler/fake_jobs.py \
  -s CLOSESPIDER_ITEMCOUNT=3 \
  -s CONCURRENT_REQUESTS=1 \
  -O /tmp/fake-jobs-import.jsonl

head -n 1 /tmp/fake-jobs-import.jsonl
python -m app.import_jobs /tmp/fake-jobs-import.jsonl
```

The close threshold keeps the demo short. Scrapy can finish a request that is already in progress, so the export can contain an extra listing. Run the import again with the same file to check that listing IDs and the total count stay stable.

### Discover listings from a careers page

Start a local server for the HTML fixtures in a separate terminal:

```bash
python -m http.server 8010 --bind 127.0.0.1 --directory tests/fixtures
```

Run discovery mode and import the normalized export:

```bash
python -m scrapy runspider app/crawler/job_posting_spider.py \
  -a url=http://127.0.0.1:8010/careers.html \
  -a mode=list \
  -a limit=3 \
  -O /tmp/careers-jobs.jsonl

python -m app.import_jobs /tmp/careers-jobs.jsonl
```

The fixture yields one `Python Intern` listing. The two links to it resolve to the same URL after fragment removal. `limit` bounds the number of candidate links followed. For a single known listing, pass `-a url=http://127.0.0.1:8010/jobs/python-intern.html` and use `-a mode=detail` or omit the mode. Pages without a `JobPosting` record are logged and skipped.

### Import a live Greenhouse sample

```bash
python -m scrapy runspider app/crawler/greenhouse_spider.py \
  -a board=conga \
  -a location=Bulgaria \
  -a limit=2 \
  -O /tmp/greenhouse-jobs.jsonl

python -m app.import_jobs /tmp/greenhouse-jobs.jsonl
```

This example exports up to two matching listings from the public Conga board. The available listings can change. The spider filters by the original location label and stores it in `location_raw`. The mapper recognizes Sofia and Plovdiv in Bulgarian and English. It can extract a city from an explicit location in the description when the board supplies only the country. Ambiguous locations can have `city: null`.

### Refresh live listings

```bash
# Verify a complete crawl and export for one board.
python -m app.sync_greenhouse conga --dry-run

# Sync both boards, then analyze up to 10 pending active jobs across sources.
python -u -m app.refresh_jobs conga insurify --limit 10
```

A refresh prints one `Board: ...` summary per board and one `Selected ..., saved ..., failed ...` summary for enrichment. Each successful full sync imports jobs whose original location contains `Bulgaria` or `България`. It compares existing records against **all** listing IDs in the board's verified export, then marks missing listings from that board inactive in the same transaction. Empty, incomplete, or duplicate exports fail validation. If a board sync fails, the refresh exits before enrichment. Earlier successful board syncs have already committed.

To schedule the refresh on Linux, open `crontab -e` and add a single line. Replace `/absolute/path/to/junior-job-radar` with your checkout path. This example runs daily at 09:00 in the cron daemon's time zone. Leave PostgreSQL and Ollama running at the scheduled time.

```cron
0 9 * * * cd /absolute/path/to/junior-job-radar && /usr/bin/flock -n "$HOME/.junior-job-radar-refresh.lock" .venv/bin/python -u -m app.refresh_jobs conga insurify --limit 10 >> "$HOME/junior-job-radar-refresh.log" 2>&1
```

Use `tail -n 40 ~/junior-job-radar-refresh.log` after the scheduled time to verify the two board summaries and the batch result.

### Analyze a saved listing

With Ollama running, download the configured model:

```bash
ollama pull qwen3:4b
```

Find **Backend Developer Intern** in Swagger or look up its ID in the database. The following selects that seeded listing and sends its saved title and description to the model:

```bash
job_id="$(docker compose exec -T db psql -U job_radar -d job_radar -At   -c "SELECT id FROM job WHERE source_key = 'demo' AND source_job_key = '2';")"

python -m app.enrichment "$job_id"
curl --fail-with-body "http://127.0.0.1:8001/api/v1/jobs/$job_id"
```

The CLI should report `intern` with evidence such as `Internship.`. The detail response shows the saved result under `analysis`. Repeat the command to verify that the current version uses the same analysis record. The current prompt version is `seniority-v7`. It evaluates seniority and work mode independently and accepts evidence from the original title or description. For example, an explicit hybrid label can produce `work_mode: "hybrid"` even when seniority is `unknown`.

### Analyze a batch of pending listings

```bash
python -m app.enrich_batch --limit 20
curl --fail-with-body 'http://127.0.0.1:8001/api/v1/jobs?q=backend&seniority=intern'
curl --fail-with-body 'http://127.0.0.1:8001/api/v1/jobs?work_mode=hybrid'
```

The command processes up to 20 active jobs that have no analysis for the current hash, model, and prompt version. A subsequent run with no eligible listings reports `Selected 0, saved 0, failed 0`. After three invalid model responses for the same listing, input hash, model tag, and prompt version, the batch skips that combination. Open Swagger to combine the search parameters or inspect the `analysis` field on a detail response.

## HTTP endpoints

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/health` | Basic API liveness response |
| GET | `/api/v1/jobs?page=1&page_size=20` | Paginated active listings, sorted by first-seen time and then ID, both descending |
| GET | `/api/v1/jobs/{job_id}` | Listing details, description, and current analysis or `analysis: null` |
| GET | `/docs` | Swagger UI |
| GET | `/openapi.json` | OpenAPI description |

The list response contains `items`, `page`, `page_size`, and `total`. Filters apply both to the returned page and to the total number of matches.

| Query parameter | Behavior |
| --- | --- |
| `q` | Up to 100 characters. Matches a case-insensitive substring in the title or description. |
| `city` | Up to 100 characters. Matches the stored city case-insensitively and accepts configured aliases such as `София` and `Пловдив`. |
| `seniority` | Matches the exact seniority label from the current AI analysis. |
| `work_mode` | Matches the exact work-mode label from the current AI analysis. |

When both analysis filters are supplied, a single current analysis must satisfy both.

Page numbers start at 1, and page size is limited to 100. Invalid path or query parameters return `422`. A valid ID with no matching listing returns `404`.

## Repository guide

| Path | Purpose |
| --- | --- |
| `app/main.py` | FastAPI app and router registration |
| `app/api/jobs.py` | Listing and detail endpoints and their response schemas |
| `app/db.py` | PostgreSQL engine and request-scoped sessions |
| `app/models.py` | SQLAlchemy models for listings and analyses |
| `app/jobs.py` | Content hashing and shared analysis configuration |
| `app/crawler/fake_jobs.py` | Synthetic job source with listing and detail callbacks |
| `app/crawler/job_posting.py` | JSON-LD extraction and listing normalization |
| `app/crawler/job_posting_spider.py` | URL-driven spider with detail and careers-page modes |
| `app/crawler/greenhouse_spider.py` | Public Greenhouse board importer source with location and export limits |
| `app/locations.py` | Shared Greenhouse and API city aliases |
| `app/sync_greenhouse.py` | Verified full-board import and deactivation of missing listings |
| `app/refresh_jobs.py` | Sequential board syncs followed by a single enrichment batch |
| `app/seed.py` | Repeatable demo data setup |
| `app/import_jobs.py` | JSONL validation and PostgreSQL upsert |
| `app/enrichment.py` | Analysis of a single persisted listing |
| `app/enrich_batch.py` | Bounded analysis of active jobs with missing or stale results |
| `tests/` | API, PostgreSQL import, and JSON-LD tests and local HTML fixtures |
| `migrations/` | Alembic configuration and revisions |
| `compose.yaml` | PostgreSQL for local development |

## Run the tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q -rs
```

The API tests use temporary SQLite databases. They verify filtered pagination and that an analysis is hidden after the listing content changes. The JSON-LD test verifies extraction from a nested `@graph`.

The PostgreSQL integration tests cover reimports, enrichment retry limits, and board-scoped deactivation. Use a separate test database. Create it once, using the same local PostgreSQL service as the demo:

```bash
docker compose exec db psql -U job_radar -d postgres -c 'CREATE DATABASE job_radar_test;'
```

```bash
export TEST_DATABASE_URL='postgresql+psycopg://job_radar:job_radar_dev@127.0.0.1:5434/job_radar_test'
DATABASE_URL="$TEST_DATABASE_URL" python -m alembic upgrade head
python -m pytest -q
```

Use the password and host port configured for your local database. PostgreSQL integration tests are skipped when `TEST_DATABASE_URL` is unset. GitHub Actions starts PostgreSQL 16, applies Alembic migrations, and runs the full suite on pull requests and pushes to `main`.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| PostgreSQL connection fails | Run `docker compose ps` and check that `.env` uses the same host port as Compose. |
| A table is missing | Run `python -m alembic upgrade head` from the repository root. |
| The careers spider finds no listings | Check the candidate URL paths and the detail pages for `JobPosting` JSON-LD. Pages without that record require another extraction method. |
| Import says `source_key` or `source_job_key` is missing | Generate a fresh JSONL file with the current spider, then import that file. |
| Ollama connection or model error | Check that Ollama is running and `ollama list` includes `qwen3:4b`. |
| The detail response contains `analysis: null` | Run enrichment for that listing ID. Check that the saved analysis matches the current content hash, model tag, and prompt version. |

## Project status

The portfolio demo runs locally with a synthetic job source, JSON-LD fixtures, and the public Conga and Insurify boards. It covers discovery, repeatable import, board-scoped deactivation, filtered retrieval, and AI analysis of seniority and work mode. The full refresh has been verified manually. The first scheduled cron run is a separate local check.

## Roadmap and scaling plan

The next milestone is a small web interface backed by the existing FastAPI endpoints. Start with keyword and city filters and paginated listing cards. Then add seniority and work-mode filters, a listing detail view with the saved evidence, and a link to the original posting. Verify the full flow from a clean clone before recording the demo.

### 1. Search and verify the portfolio demo

- [x] Add `q`, `city`, and `seniority` to `GET /api/v1/jobs`. Search titles and descriptions, and use the current AI analysis for seniority. Apply the same filters to `items` and `total`.
- [x] Add a bounded batch mode that selects listings without an analysis for the current content hash, model tag, and prompt version. Re-running the command should skip completed analyses. Changed descriptions should become eligible again.
- [x] Add regression tests for duplicate imports, filtered pagination, and analyses that become stale after an edit.
- [ ] Verify the full setup from a clean clone and include a recorded demo.

### 2. Accept URLs and discover listings automatically

- [x] Start with the URL of a single listing. Fetch the page and look for `JobPosting` structured data in JSON-LD. Map the fields into the same format accepted by the existing importer.
- [x] Discover job links on a careers page using URL-path rules, then check the detail pages for `JobPosting` data.
- [ ] Improve discovery with sitemaps, pagination, and repeated card or link patterns.
- [x] Integrate the public Greenhouse Job Board API as a real source and keep the synthetic spider for the demo.
- [ ] Add an optional AI fallback for detail pages with irregular markup. Pass cleaned page text to the model, validate the returned fields with Pydantic, and flag uncertain results for review.
- [ ] For configured sources, use allowed domains, bounded crawl depth and page counts, per-domain rate limits, and robots.txt rules. Keep crawl runs observable with counts for discovered, imported, skipped, and failed listings.

### 3. Expand enrichment and keep listings fresh

- [x] Extract work mode with a supporting quote, show it in job details, and filter by it in the API.
- [ ] Extract eligibility for remote work from Bulgaria and required technologies. Use `unknown` when the source does not support a conclusion. Extend the filters so users can find junior or intern roles in Plovdiv or remotely from Bulgaria.
- [ ] Build a small labeled set of Bulgarian and English listings. Measure classification quality and check the extracted quotes before changing models or prompts.
- [x] Sync multiple Greenhouse boards in one refresh, deactivate missing listings after a verified board snapshot, and run one bounded enrichment batch.
- [ ] Verify the scheduled run on the target machine and persist refresh outcomes for operational monitoring.
- [ ] As the backlog grows, move enrichment to separate workers with bounded concurrency and retries. Keep the existing analysis version key so retrying a task does not create duplicate results.

### 4. Scale when measurements justify it

| Signal | Planned response |
| --- | --- |
| Search or count queries slow down | Inspect PostgreSQL query plans, add indexes for the measured filters, then evaluate PostgreSQL full-text search or trigram matching for text queries. |
| Deep pages become expensive | Consider cursor pagination using the existing sort keys, `first_seen_at` and `id`. |
| HTTP traffic grows | Run more FastAPI instances against the same PostgreSQL database. Size connection pools for the total number of instances. |
| AI inference falls behind | Scale analysis workers and model capacity independently of the API. Track backlog size, processing time, and failures. |
| Users need more flexible search | Evaluate natural-language queries after the basic search page and filters are in use. |

See [LICENSE](LICENSE).
