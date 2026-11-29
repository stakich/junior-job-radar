# Junior Job Radar

Junior Job Radar is a Python portfolio project that collects job listings, stores them in PostgreSQL, and extracts seniority from their descriptions with a local language model. A FastAPI service exposes the listings and their saved analyses. The demo uses [Fake Python Jobs](https://realpython.github.io/fake-jobs/), an educational site with synthetic listings.

## Features

- Scrape a listings page and follow each listing link to extract its description.
- Export listings as JSON Lines (JSONL), with one JSON object per line.
- Validate and import the export into PostgreSQL. Reimporting updates existing listings by source key and listing key.
- Analyze one stored listing on demand with Ollama and Qwen3 4B.
- Retrieve active listings with pagination and view the current analysis for a specific listing in the FastAPI response.

## Technology stack

| Component | Role |
| --- | --- |
| Python 3.12 | Application and command-line scripts |
| FastAPI and Uvicorn | HTTP endpoints and interactive Swagger documentation |
| Pydantic 2 | Validation of imported records, model output, and API responses |
| Scrapy | Listing discovery, detail page requests, and JSONL export |
| PostgreSQL 16, SQLAlchemy 2, and psycopg 3 | Persistent storage, SQL queries, and upserts |
| Alembic | Versioned database migrations |
| Ollama and `qwen3:4b` | Local structured seniority analysis |
| Docker Compose | Local PostgreSQL service and data volume |

## Architecture

```mermaid
flowchart TD
    Source["Fake Python Jobs"] --> Scraper["Scrapy spider"]
    Scraper --> Export["JSONL export"]
    Export --> Import["Import command"]
    Import --> DB[("PostgreSQL")]
    DB --> Analyze["Enrichment command"]
    Analyze <-->|"Description and structured result"| Ollama["Ollama"]
    Analyze --> DB
    API["FastAPI"] -->|"Read listings and saved analyses"| DB
    Client["Client or Swagger UI"] --> API
```

### Design decisions

| Decision | Why |
| --- | --- |
| JSONL between scraping and import | The export is easy to inspect and replay. An import can be retried from the same file without fetching the site again. |
| Source-specific listing identity | `job` is unique on `(source_key, source_job_key)`. PostgreSQL can update the corresponding row on repeat imports while preserving its internal ID and first-seen time. The demo spider uses the final component of the listing URL as `source_job_key`. |
| Separate table for AI results | `job_analysis` links to `job` and identifies a result by `(job_id, content_hash, model_version, prompt_version)`. The same combination can be updated in place. A changed input or version can have a separate analysis. |
| SHA-256 for input versioning | The hash covers the title, original location, and description. The detail endpoint displays an analysis only when its hash, model tag, and prompt version match the current values. The current model is identified by its configured Ollama tag. |
| Structured results with evidence | The model returns seniority and a short quote. Pydantic validates the response shape and allowed labels. For a known level, application code checks that the quote appears verbatim in the original description. |
| Analysis outside the HTTP request | A CLI command reads the description and saves the model result. API requests read prepared data from PostgreSQL for predictable request latency. |
| Alembic migrations | A fresh database can be brought to the same schema with the migration files committed to Git. |

### Data model

| Table | Responsibility |
| --- | --- |
| `job` | Source identity, listing URL, title, employer, location, description, content hash, activity status, and first/last-seen timestamps |
| `job_analysis` | Listing ID, input hash, model tag, prompt version, seniority, supporting quote, and analysis timestamp |

Seniority is one of `intern`, `junior`, `both`, `other`, or `unknown`.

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

### Analyze a saved listing

With Ollama running, download the configured model:

```bash
ollama pull qwen3:4b
```

Find **Backend Developer Intern** in Swagger or look up its ID in the database. The following selects that seeded listing and sends its saved description to the model:

```bash
job_id="$(docker compose exec -T db psql -U job_radar -d job_radar -At   -c "SELECT id FROM job WHERE source_key = 'demo' AND source_job_key = '2';")"

python -m app.enrichment "$job_id"
curl --fail-with-body "http://127.0.0.1:8001/api/v1/jobs/$job_id"
```

The CLI should report `intern` with evidence such as `Internship.`. The detail response shows the saved result under `analysis`. Repeat the command to verify that the current version uses the same analysis record.

## HTTP endpoints

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/health` | Basic API liveness response |
| GET | `/api/v1/jobs?page=1&page_size=20` | Paginated active listings, sorted by first-seen time and then ID, both descending |
| GET | `/api/v1/jobs/{job_id}` | Listing details, description, and current analysis or `analysis: null` |
| GET | `/docs` | Swagger UI |
| GET | `/openapi.json` | OpenAPI description |

The list response contains `items`, `page`, `page_size`, and `total`. Page numbers start at 1, and page size is limited to 100. Invalid path or query parameters return `422`. A valid ID with no matching listing returns `404`.

## Repository guide

| Path | Purpose |
| --- | --- |
| `app/main.py` | FastAPI app and router registration |
| `app/api/jobs.py` | Listing and detail endpoints and their response schemas |
| `app/db.py` | PostgreSQL engine and request-scoped sessions |
| `app/models.py` | SQLAlchemy models for listings and analyses |
| `app/jobs.py` | Content hashing and shared analysis configuration |
| `app/crawler/fake_jobs.py` | Scrapy callbacks for the list and detail pages |
| `app/seed.py` | Repeatable demo data setup |
| `app/import_jobs.py` | JSONL validation and PostgreSQL upsert |
| `app/enrichment.py` | Analysis of a single persisted listing |
| `migrations/` | Alembic configuration and revisions |
| `compose.yaml` | PostgreSQL for local development |

## Troubleshooting

| Symptom | Check |
| --- | --- |
| PostgreSQL connection fails | Run `docker compose ps` and check that `.env` uses the same host port as Compose. |
| A table is missing | Run `python -m alembic upgrade head` from the repository root. |
| Import says `source_key` or `source_job_key` is missing | Generate a fresh JSONL file with the current spider, then import that file. |
| Ollama connection or model error | Check that Ollama is running and `ollama list` includes `qwen3:4b`. |
| The detail response contains `analysis: null` | Run enrichment for that listing ID. Check that the saved analysis matches the current content hash, model tag, and prompt version. |

## Project status

The portfolio demo runs locally with a synthetic job source. It supports scraping, repeatable import, paginated retrieval, and on-demand AI analysis of a single stored listing.

## Roadmap and scaling plan

The next milestone is a searchable demo in Swagger. Each later phase builds on the same FastAPI and PostgreSQL backend.

### 1. Search and verify the portfolio demo

- [ ] Add `q`, `city`, and `seniority` to `GET /api/v1/jobs`. Search titles and descriptions, and use the current AI analysis for seniority. Apply the same filters to `items` and `total`.
- [ ] Add a bounded batch mode that selects listings without an analysis for the current content hash, model tag, and prompt version. Re-running the command should skip completed analyses. Changed descriptions should become eligible again.
- [ ] Add regression tests for duplicate imports, filtered pagination, missing analyses, and analyses that become stale after an edit. Verify the setup from a clean clone and show an example Swagger response.

### 2. Accept URLs and discover listings automatically

- [ ] Start with the URL of a single listing. Fetch the page and look for `JobPosting` structured data in JSON-LD. Map the fields into the same format accepted by the existing importer.
- [ ] Extend discovery to careers-page URLs. Find candidate listing links using sitemaps, pagination, and repeated card or link patterns, then check each detail page before importing it.
- [ ] Integrate one permitted real source and keep the synthetic spider for the demo. Prefer an official feed or API when available, and use source-specific selectors where they are more reliable.
- [ ] Add an optional AI fallback for detail pages with irregular markup. Pass cleaned page text to the model, validate the returned fields with Pydantic, and flag uncertain results for review.
- [ ] For configured sources, use allowed domains, bounded crawl depth and page counts, per-domain rate limits, and robots.txt rules. Keep crawl runs observable with counts for discovered, imported, skipped, and failed listings.

### 3. Expand enrichment and keep listings fresh

- [ ] Extract work mode, eligibility for remote work from Bulgaria, and required technologies. Use `unknown` when the source does not support a conclusion. Extend the filters so users can find junior or intern roles in Plovdiv or remotely from Bulgaria.
- [ ] Build a small labeled set of Bulgarian and English listings. Measure classification quality and check the extracted quotes before changing models or prompts.
- [ ] Schedule collection and enrichment separately. Record crawl outcomes and use last-seen timestamps and successful crawls to identify listings that may have expired.
- [ ] As the backlog grows, move enrichment to separate workers with bounded concurrency and retries. Keep the existing analysis version key so retrying a task does not create duplicate results.

### 4. Scale when measurements justify it

| Signal | Planned response |
| --- | --- |
| Search or count queries slow down | Inspect PostgreSQL query plans, add indexes for the measured filters, then evaluate PostgreSQL full-text search or trigram matching for text queries. |
| Deep pages become expensive | Consider cursor pagination using the existing sort keys, `first_seen_at` and `id`. |
| HTTP traffic grows | Run more FastAPI instances against the same PostgreSQL database. Size connection pools for the total number of instances. |
| AI inference falls behind | Scale analysis workers and model capacity independently of the API. Track backlog size, processing time, and failures. |
| More people use search | Add a simple search page. A later free-text interface can translate requests such as “junior Python role in Plovdiv or remote” into the same filters. |

See [LICENSE](LICENSE).
