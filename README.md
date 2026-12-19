# Junior Job Radar

Junior Job Radar is a Python portfolio project that collects job listings, stores them in PostgreSQL, and extracts seniority and work mode from their titles and descriptions with a local language model. A FastAPI service exposes the listings and their saved analyses through a JSON API and a small search page. The demo uses [Fake Python Jobs](https://realpython.github.io/fake-jobs/), local HTML fixtures for structured job posting discovery, the public Conga and Insurify job boards on Greenhouse, and public SmartRecruiters postings.

See the [case study](docs/case-study.md) for the problem, the design decisions, and the results.

Live demo: http://13.51.109.57

| Search for junior roles | Saved analysis with its quoted evidence |
| --- | --- |
| ![Search results filtered to junior roles](docs/images/search.png) | ![Job detail page with the level and the quote that supports it](docs/images/job-detail.png) |

## Features

- Scrape Fake Python Jobs or start from a listing URL with `JobPosting` JSON-LD.
- Discover candidate links on a careers page, follow them, and export normalized listings as JSON Lines (JSONL).
- Sync one or more Greenhouse boards or a SmartRecruiters company, import listings for Bulgaria, and mark removed listings inactive after a verified complete crawl.
- Run a multi-board refresh followed by one bounded AI batch from a single command or a local cron schedule. A failed board does not stop the other boards or the batch.
- Validate and import the export into PostgreSQL. Reimporting updates existing listings by source and listing key.
- Analyze a single job or a bounded batch with Ollama and Qwen3 4B. The model reads the title and description and returns seniority and work mode with separate supporting quotes.
- Search active jobs by text, city, seniority, and work mode in the browser or through the API. Open a job detail page with the full description, the saved analysis, its quoted evidence, and a link to the original posting.
- Check the analysis backlog and the last successful sync of each board with one status command.
- Measure the model on a labeled set of Bulgarian and English job ads before changing the model or prompt.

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
    SmartRecruiters["SmartRecruiters Posting API"] --> Sync["Board snapshot sync"]
    Scraper --> Export["JSONL export"]
    Export --> Sync
    Sync --> DB
    Export --> Import["Import command"]
    Import --> DB[("PostgreSQL")]
    DB --> Analyze["Enrichment command"]
    Analyze <-->|"Title, description, and structured result"| Ollama["Ollama"]
    Analyze --> DB
    API["FastAPI"] -->|"Read listings and saved analyses"| DB
    Client["Browser, client, or Swagger UI"] --> API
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
| Shared board snapshot | Greenhouse and SmartRecruiters save their verified Bulgarian jobs through `app/board_sync.py`. It takes a per-board advisory lock, upserts the snapshot, deactivates jobs missing from it, and records the success time in `board_sync`. A failed crawl writes nothing and keeps the previous success time. |
| Deferral on model timeouts | A read timeout from Ollama defers that job for 15 minutes instead of using one of its three attempts. Two timeouts in a row stop the batch, because they point to Ollama itself rather than to one job. |
| Alembic migrations | A fresh database can be brought to the same schema with the migration files committed to Git. |

### Data model

| Table | Responsibility |
| --- | --- |
| `job` | Source identity, listing URL, title, employer, location, description, content hash, activity status, and first/last-seen timestamps |
| `job_analysis` | Listing ID, input hash, model tag, prompt version, seniority, work mode, supporting quotes, and analysis timestamp |
| `job_analysis_failure` | Count of invalid model responses and an optional `retry_after` time per listing, input hash, model tag, and prompt version |
| `board_sync` | Last successful sync time per source and board |

Seniority is one of `intern`, `junior`, `both`, `mid`, `senior`, `other`, or `unknown`. A `junior`, `mid`, or `senior` label must quote a level marker. A title that starts with an explicit level, such as `Senior ML Engineer` or `Старши разработчик`, overrides the model. Work mode is `onsite`, `hybrid`, `remote`, or `unknown`. Older analysis rows can have a null work mode. An explicit `unknown` means the current analysis could not establish the mode.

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

Open the [search page](http://127.0.0.1:8001/) or [Swagger UI](http://127.0.0.1:8001/docs). The seed command creates two demo listings and can be run again without creating duplicate records.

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

# Sync two Greenhouse boards and one SmartRecruiters company,
# then analyze up to 10 pending active jobs across sources.
python -u -m app.refresh_jobs conga insurify smartrecruiters:BoschGroup --limit 10
```

A refresh prints one `Board: ...` summary per board and one `Selected ..., saved ..., failed ...` summary for enrichment. A job is eligible when its original location mentions `Bulgaria` or `България` or resolves to a known Bulgarian city, so `Sofia - Hybrid` is kept. Each successful full sync compares existing records against the eligible jobs in the board's verified export, then marks missing listings from that board inactive in the same transaction. A job that moves abroad is deactivated and is reactivated if it returns. A job whose title marks it as outside IT, such as sales, HR or payroll, is left out in the same way; mixed or unclear titles are kept. The rules are in `app/it_roles.py`. Empty, incomplete, or duplicate exports fail validation.

Every board is attempted even when an earlier one fails. Enrichment runs when at least one board succeeds. The command exits with a non-zero code and names each failed board. `--limit` must be between 1 and 100.

To schedule the refresh on Linux, open `crontab -e` and add a single line. Replace `/absolute/path/to/junior-job-radar` with your checkout path. This example runs daily at 09:00 in the cron daemon's time zone. Leave PostgreSQL and Ollama running at the scheduled time.

```cron
0 9 * * * cd /absolute/path/to/junior-job-radar && /usr/bin/flock -w 1800 "$HOME/.junior-job-radar-refresh.lock" .venv/bin/python -u -m app.refresh_jobs conga insurify smartrecruiters:BoschGroup --limit 10 >> "$HOME/junior-job-radar-refresh.log" 2>&1
```

`flock -w 1800` waits up to 30 minutes for a running analysis batch to finish, so the refresh is not skipped for the day.

Use `tail -n 40 ~/junior-job-radar-refresh.log` after the scheduled time to verify the two board summaries and the batch result.

### Sync SmartRecruiters postings

```bash
python -m app.sync_smartrecruiters BoschGroup --dry-run
python -m app.sync_smartrecruiters BoschGroup
```

The argument is the company identifier from its public careers URL, such as `jobs.smartrecruiters.com/BoschGroup`. Other companies with Bulgarian postings include `Experian`, `Ubisoft2`, and `Sutherland`. The available postings can change. The command fetches every public posting in Bulgaria page by page, then each posting's details. It writes nothing if the list changes during paging, an ID repeats or is malformed, or a posting is no longer active or in Bulgaria. Saved jobs go through the same board snapshot as Greenhouse. To include a company in the refresh, pass it as `smartrecruiters:<company>`. A name without a prefix is a Greenhouse board.

### Sync Recruitee offers

```bash
python -m app.sync_recruitee accedia --dry-run
python -m app.sync_recruitee accedia
```

The argument is the subdomain from the company's careers URL, such as `accedia.recruitee.com`. One request returns every published offer, and the command keeps those in Bulgaria. It writes nothing if an ID repeats or an offer has no title, description, or URL. To include a company in the refresh, pass it as `recruitee:<company>`.

### Check the backlog and board syncs

```bash
python -m app.status
```

The command prints JSON with the model tag and prompt version, how many active jobs are analyzed, pending, deferred after a timeout, waiting for a retry after a failed analysis, or exhausted, and the last successful sync time of each board. `pending` counts exactly the jobs the next batch may select.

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

The CLI should report `intern` with evidence such as `Internship.`. The detail response shows the saved result under `analysis`. Repeat the command to verify that the current version uses the same analysis record. The current prompt version is `seniority-v8`. It evaluates seniority and work mode independently and accepts evidence from the original title or description. For example, an explicit hybrid label can produce `work_mode: "hybrid"` even when seniority is `unknown`. A quote that only names a place, such as `Sofia, Bulgaria`, is not evidence of a work mode and resets it to `unknown`.

### Analyze a batch of pending listings

```bash
python -m app.enrich_batch --limit 20
curl --fail-with-body 'http://127.0.0.1:8001/api/v1/jobs?q=backend&seniority=intern'
curl --fail-with-body 'http://127.0.0.1:8001/api/v1/jobs?work_mode=hybrid'
```

The command processes up to 20 active jobs that have no analysis for the current hash, model, and prompt version. A subsequent run with no eligible listings reports `Selected 0, saved 0, failed 0`. After three invalid model responses for the same listing, input hash, model tag, and prompt version, the batch skips that combination. A timed-out job is deferred for 15 minutes and does not count as a failure. A refused connection or two timeouts in a row stop the batch with an error. Open Swagger to combine the search parameters or inspect the `analysis` field on a detail response.

### Evaluate the model

```bash
python -m app.evaluate_enrichment
```

The command analyzes 16 labeled Bulgarian and English job ads from `evaluations/enrichment.jsonl` and prints how many seniority labels, work modes, and quotes match. It exits with `1` when any case is wrong and `2` when Ollama is unreachable. Run it before changing the model or prompt version.

## Deploy to a server

`compose.prod.yaml` runs PostgreSQL and the web app on one Ubuntu server. The app applies migrations on start and serves the site on port 80. PostgreSQL listens only on the server itself. The laptop that runs Ollama reaches it through an SSH tunnel.

On the server, once:

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu   # log out and back in
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
git clone https://github.com/stakich/junior-job-radar.git && cd junior-job-radar
echo "POSTGRES_PASSWORD=$(openssl rand -hex 24)" > .env
docker compose -f compose.prod.yaml up -d --build
```

To deploy a new version: `git pull && docker compose -f compose.prod.yaml up -d --build`.

The swap file keeps a 1 GB server from running out of memory while it builds the image.

On the laptop that runs Ollama, add an SSH alias and start the tunnel. The refresh cron job and the analysis timer then write to the server database:

```bash
cat >> ~/.ssh/config <<'CONF'
Host junior-job-radar
    HostName <server IP>
    User ubuntu
    IdentityFile ~/.ssh/junior-job-radar.pem
    IdentitiesOnly yes
CONF
cp deploy/systemd/junior-job-radar-tunnel.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now junior-job-radar-tunnel.service
```

In the laptop's `.env`, set `DATABASE_URL=postgresql+psycopg://job_radar:<server password>@127.0.0.1:5435/job_radar`. The password is in the server's `.env`.

To back up the server database to the laptop every day and keep the last 14 dumps in `~/backups/junior-job-radar`:

```bash
cp deploy/systemd/junior-job-radar-backup.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now junior-job-radar-backup.timer
```

To restore a dump on the server: `ssh junior-job-radar 'docker exec -i junior-job-radar-db-1 pg_restore -U job_radar -d job_radar --clean --if-exists --no-owner' < ~/backups/junior-job-radar/<date>.dump`.

## HTTP endpoints

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/` | Search page with filters, pagination, and links to job details |
| GET | `/jobs/{job_id}` | Job detail page with the description, the saved analysis and its evidence, and a link to the original posting |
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
| `app/main.py` | FastAPI app, router registration, and HTML pages |
| `app/jobs.html` and `app/job_detail.html` | Search page and job detail page |
| `app/api/jobs.py` | Listing and detail endpoints and their response schemas |
| `app/db.py` | PostgreSQL engine and request-scoped sessions |
| `app/models.py` | SQLAlchemy models for listings and analyses |
| `app/jobs.py` | Content hashing and shared analysis configuration |
| `app/crawler/fake_jobs.py` | Synthetic job source with listing and detail callbacks |
| `app/crawler/job_posting.py` | JSON-LD extraction and listing normalization |
| `app/crawler/job_posting_spider.py` | URL-driven spider with detail and careers-page modes |
| `app/crawler/greenhouse_spider.py` | Public Greenhouse board importer source with location and export limits |
| `app/locations.py` | Shared Greenhouse and API city aliases |
| `app/sync_greenhouse.py` | Verified full Greenhouse board crawl |
| `app/sync_smartrecruiters.py` | Verified SmartRecruiters company sync for Bulgaria |
| `app/sync_recruitee.py` | Verified Recruitee company sync for Bulgaria |
| `app/board_sync.py` | Shared snapshot save, deactivation of missing listings, board lock, and sync time |
| `app/status.py` | Analysis backlog and board sync status as JSON |
| `app/refresh_jobs.py` | Sequential board syncs followed by a single enrichment batch |
| `app/seed.py` | Repeatable demo data setup |
| `app/import_jobs.py` | JSONL validation and PostgreSQL upsert |
| `app/enrichment.py` | Analysis of a single persisted listing |
| `app/enrich_batch.py` | Bounded analysis of active jobs with missing or stale results, retry limits, and timeout deferral |
| `app/evaluate_enrichment.py` | Model evaluation against the labeled set |
| `evaluations/` | Labeled Bulgarian and English job ads |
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

The portfolio demo runs locally with a synthetic job source, JSON-LD fixtures, the public Conga and Insurify boards on Greenhouse, and SmartRecruiters companies. It covers discovery, repeatable import, board-scoped deactivation, a search page with job details, AI analysis of seniority and work mode, a labeled model evaluation, and a status command. The full refresh has been verified manually. The first scheduled cron run is a separate local check.

## Roadmap and scaling plan

The next milestone is a demo that runs end to end from a clean clone. Add SmartRecruiters to the refresh command, run the scheduled refresh on the target machine, and record the search and detail pages. After that, extend the analysis to remote eligibility from Bulgaria and required technologies, and check each change against the labeled set.

### 1. Search and verify the portfolio demo

- [x] Add `q`, `city`, `seniority`, and `work_mode` filters to `GET /api/v1/jobs` and apply them to `items` and `total`.
- [x] Add a bounded batch that skips completed analyses and picks up changed descriptions.
- [x] Add regression tests for duplicate imports, filtered pagination, stale analyses, and the refresh command.
- [x] Add a search page with filters and pagination, and a job detail page with the saved evidence and a link to the original posting.
- [ ] Verify the full setup from a clean clone and include a recorded demo.

### 2. Accept URLs and discover listings automatically

- [x] Import a single listing URL with `JobPosting` JSON-LD.
- [x] Discover job links on a careers page using URL-path rules.
- [x] Integrate the public Greenhouse Job Board API and keep the synthetic spider for the demo.
- [x] Sync public SmartRecruiters postings for Bulgaria through the shared board snapshot.
- [ ] Let `refresh_jobs` take sources other than Greenhouse, starting with SmartRecruiters.
- [ ] Improve discovery with sitemaps, pagination, and repeated card or link patterns.
- [ ] Add an optional AI fallback for detail pages with irregular markup. Validate the returned fields with Pydantic and flag uncertain results for review.
- [ ] For configured sources, use allowed domains, bounded crawl depth and page counts, per-domain rate limits, and robots.txt rules. Report counts for discovered, imported, skipped, and failed listings.

### 3. Expand enrichment and keep listings fresh

- [x] Extract work mode with a supporting quote, show it in job details, and filter by it.
- [x] Classify `mid` and `senior` roles instead of folding them into `other`.
- [x] Build a labeled set of Bulgarian and English listings and measure labels and quotes.
- [x] Defer jobs that time out in Ollama instead of using up their attempts.
- [x] Record the last successful sync per board and report the analysis backlog with `app.status`.
- [ ] Extract eligibility for remote work from Bulgaria and required technologies. Use `unknown` when the source does not support a conclusion. Add both to the labeled set and the filters.
- [ ] Grow the labeled set as new sources are added, and track its score per prompt version.
- [ ] Verify the scheduled run on the target machine and alert when a board has not synced successfully for a set time.
- [ ] As the backlog grows, move enrichment to separate workers with bounded concurrency. Keep the existing analysis version key so retries do not create duplicate results.

### 4. Scale when measurements justify it

| Signal | Planned response |
| --- | --- |
| Search or count queries slow down | Inspect PostgreSQL query plans, add indexes for the measured filters, then evaluate PostgreSQL full-text search or trigram matching for text queries. |
| Deep pages become expensive | Consider cursor pagination using the existing sort keys, `first_seen_at` and `id`. |
| HTTP traffic grows | Run more FastAPI instances against the same PostgreSQL database. Size connection pools for the total number of instances. |
| AI inference falls behind | Scale analysis workers and model capacity independently of the API. Track backlog size with `app.status`, processing time, and failures. |
| Users need more flexible search | Evaluate natural-language queries after the search page and filters are in use. |

See [LICENSE](LICENSE).
