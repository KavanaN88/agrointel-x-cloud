# AGROINTEL-X Cloud (AgriAgent Cloud)

A web platform for crop-health monitoring and farmer advisory. It combines Sentinel-2 satellite imagery, weather data, soil information and the farmer's own records to show how a crop is doing, explain why, and suggest what to check or do next, in English and Kannada (ಕನ್ನಡ).

AGROINTEL-X and AgriAgent Cloud are the same project. The database is still named `agriagent`.

## Contents

1. [Overview](#1-overview)
2. [Features](#2-features)
3. [Technology](#3-technology)
4. [Architecture](#4-architecture)
5. [Project structure](#5-project-structure)
6. [Requirements](#6-requirements)
7. [Run with Docker (recommended)](#7-run-with-docker-recommended)
8. [Run without Docker](#8-run-without-docker)
9. [Configuration (.env)](#9-configuration-env)
10. [Using the application](#10-using-the-application)
11. [Satellite data sources](#11-satellite-data-sources)
12. [API overview](#12-api-overview)
13. [Database](#13-database)
14. [Tests](#14-tests)
15. [Status: what works and what does not](#15-status-what-works-and-what-does-not)
16. [Security](#16-security)
17. [Troubleshooting](#17-troubleshooting)
18. [Optional: AWS deployment](#18-optional-aws-deployment)
19. [More documentation](#19-more-documentation)
20. [Licence and credits](#20-licence-and-credits)

## 1. Overview

Small farmers rarely see problems in a field until they are visible from the ground. AGROINTEL-X Cloud lets a farmer draw a farm on a map, then:

- watches the crop from space (vegetation indices from Sentinel-2) and flags weak areas;
- adds weather, forecast, soil and irrigation information;
- explains each result with the evidence behind it and how sure the system is;
- answers "what if it rains?" or "what if I irrigate?" in plain language;
- keeps everything on the farmer's own computer or server (PostgreSQL), with a control center for files, jobs and backups.

The platform gives decision support, not guarantees. Each value is labelled by where it came from: measured, satellite, forecast, entered by the farmer, model estimate, or **SYNTHETIC DEMO**. Satellite greenness alone cannot confirm a disease or pest, so the app always asks the farmer to inspect the field.

## 2. Features

| Area | What it does |
|---|---|
| **Accounts** | Registration and login, Argon2id password hashing, JWT access tokens with rotating refresh tokens, sessions, password reset, login lock after repeated failures |
| **Farms and maps** | Draw farm boundaries on a Leaflet map (stored as PostGIS polygons), area calculation, 3D field view, crop type and planting date, irrigation method, soil values |
| **Satellite monitoring** | Sentinel-2 L2A imagery, cloud masking (Scene Classification Layer), NDVI / NDRE / NDMI / EVI, NDVI overlay on the map, stress-area detection, anomaly states (new, ongoing, worsening, improving, resolved) |
| **Crop health and alerts** | Stress likelihood and evidence confidence kept separate; below the confidence floor the result is "insufficient evidence"; one alert per stress episode, in English and Kannada |
| **Weather** | Observed weather and a 7-day forecast (Open-Meteo), heat, rain and storm alerts, fetched live when the network allows |
| **Farm Advisor** | Plain advice cards (irrigation, weather, crop, soil, sensors), each with an evidence label and a confidence level, in English and Kannada |
| **Irrigation** | Weekly crop water need from reference evapotranspiration, crop stage and effective rain, using farmer-entered or sensor soil moisture; never an instruction to irrigate on a weather estimate alone |
| **Soil** | Farmer-entered values, ISRIC SoilGrids (modelled, labelled), soil-report OCR, soil photo and soil colour checks |
| **Yield** | Yield estimate from stored records, with a clear note when data is not enough |
| **Crop photo check** | Upload a crop photo for a visual check; results are suggestions to verify in the field |
| **What-if scenarios** | Plain-language English and Kannada answers for rain, irrigation, delayed irrigation and field inspection, with a comparison view, history, follow-up questions, read-aloud, microphone input and English or Kannada PDF (see [WHATIF.md](WHATIF.md)) |
| **AI Assistant** | Chat and voice assistant that answers from the farmer's own data; rule-based unless an LLM provider is configured |
| **Intelligence and agents** | Persistent monitoring workflow with a logged step list: satellite, stress detection, alert decision, weather, soil, uncertainty, investigation, recommendations |
| **Reports** | PDF farm reports (English), stored in the file manager |
| **Cloud Control Center** | Storage explorer (upload, preview, verify, trash, quota), job center (retry, cancel), backup and restore, monitoring history, integration status, database overview, security and audit log, settings |
| **Hardware** | ESP32 soil-moisture sensor sketch (`hardware/esp32_soil_sensor`) that posts readings to the API |
| **Languages** | Full English and Kannada interface, language switcher, remembered preference |

Application pages: Dashboard, Farms (list, add, edit, 3D), Maps, Crop Health, Soil, Soil Color, Weather, Yield, Assistant, Reports, Alerts, Advisor, Intelligence, Agents, What-if, Cloud, Settings, plus Privacy and Terms.

## 3. Technology

| Layer | Tools |
|---|---|
| Back end | Python 3.12, FastAPI, Uvicorn, psycopg 3 with a connection pool, Pydantic, Argon2 (argon2-cffi), PyJWT, httpx, boto3 (only for optional S3) |
| Image and geo | NumPy, rasterio, Shapely, OpenCV (headless), Pillow, pytesseract (OCR), pypdf, pypdfium2 |
| PDF | ReportLab (English reports); fpdf2 with HarfBuzz (uharfbuzz) and bundled Noto Sans fonts for Kannada PDFs |
| Database | PostgreSQL 16 with PostGIS. The job queue is a PostgreSQL table; Redis is not used |
| Front end | React 18, TypeScript, Vite, React Router, Leaflet / react-leaflet, Three.js; browser Web Speech for voice |
| Data sources | Open-Meteo (weather), Sentinel-2 L2A via Earth Search or Copernicus Data Space, ISRIC SoilGrids |
| AI | Rule-based by default; optional LLM provider (Gemini or Anthropic) when a key is set |
| Run and deploy | Docker Compose (db, api, worker, Nginx front end, optional MinIO); Terraform for AWS (written, not deployed) |
| Tests | pytest, Node test runner for front-end utilities |

## 4. Architecture

```
Browser (React)  --->  Nginx (frontend container)  --/api-->  FastAPI (api)  --->  PostgreSQL + PostGIS
                                                                  |                     ^
                                                                  v                     |
                                                       job queue (monitor_jobs)  <--  worker (python -m app.worker)
                                                                  |
                          Open-Meteo, Earth Search / Copernicus, SoilGrids (outbound HTTPS)
```

- The **api** serves the REST API and applies the database schema on start.
- The **worker** claims queued jobs with `FOR UPDATE SKIP LOCKED`, retries temporary failures with backoff, and recovers stuck jobs.
- The **scheduler** (inside the api or worker) queues monitoring jobs every `MONITOR_INTERVAL_MINUTES` for active farms.
- Files, NDVI images and GeoTIFFs are stored in PostgreSQL (`bytea`) by default; a local folder, MinIO or S3 can be used instead.
- Monitoring workflow, each step logged: farm monitoring, satellite indices, stress detection, alert decision, weather, soil, uncertainty, investigation, recommendations.

## 5. Project structure

```
agriagent-cloud/
  backend/
    app/
      main.py                  FastAPI application and router registration
      config.py                settings read from environment variables
      db.py, deps.py, security.py, audit.py
      domain.py                crop table, growth stages, early-risk model
      routers/                 API endpoints (auth, farms, intelligence, advisor, soil, cloud, whatif, ...)
      services/                satellite, weather, forecast, irrigation, advisor, yield, soil, reports, whatif, ...
      ai/                      LLM service, orchestrator, speech-to-text, image analyser
      cloud/                   storage, queue, backup, jobs, metrics for the Cloud Control Center
      assets/fonts/            Noto Sans and Noto Sans Kannada (SIL OFL)
      worker.py                background worker
    scripts/                   init_db.py, make_admin.py, healthcheck_worker.py, migrate_artifacts.py
    tests/                     pytest suite
    requirements.txt, requirements-dev.txt, Dockerfile, .env.example
  frontend/
    src/pages/                 application pages
    src/components/            shared and feature components
    src/i18n/                  en.json, kn.json, language provider
    Dockerfile, nginx.conf, package.json
  database/
    01_create_database.sql     creates the database (manual setup)
    schema.sql                 idempotent PostgreSQL + PostGIS schema
    02_schema_complete.sql     full copy of the schema
  docker-compose.yml           db + api + worker + frontend (+ optional MinIO)
  .env.example                 settings for Docker (copy to .env)
  scripts/                     backup.sh/.ps1, restore.sh/.ps1
  hardware/esp32_soil_sensor/  ESP32 sketch
  infra/terraform/             AWS infrastructure (not deployed)
  *.md                         feature guides (see section 19)
```

## 6. Requirements

**For Docker (recommended):** Docker Desktop (Windows or macOS) or Docker Engine with the Compose plugin. About 4 GB of free disk space for images.

**Without Docker:** Python 3.12+, Node.js 20+, PostgreSQL 16+ with PostGIS, optional Tesseract OCR (for soil-report images).

**Network:** internet access is needed only for live weather, forecast, satellite and soil-map data. Without it the app still runs and says which data is unavailable.

## 7. Run with Docker (recommended)

1. Install Docker Desktop and start it.
2. In the project folder (PowerShell):

```powershell
copy .env.example .env         # then edit .env: set JWT_SECRET and BOOTSTRAP_ADMIN_EMAIL
docker compose up -d --build
docker compose ps              # db, api, worker, frontend should be Up (db, api, worker healthy)
```

3. Open **http://localhost:8081**. API health: http://localhost:8000/api/health, API docs: http://localhost:8000/docs.
4. Register an account.

Common commands:

```powershell
docker compose logs -f api      # follow the API log
docker compose restart api      # after changing .env
docker compose down             # stop; data stays in Docker volumes
docker compose down -v          # stop and DELETE all data
docker compose up -d --build    # rebuild after code changes
docker compose --profile s3 up  # also start MinIO (S3-compatible storage emulator)
```

Notes:
- The site uses **port 8081** because 8080 is often taken on Windows. To change it, edit `frontend` → `ports` in `docker-compose.yml` and add the new origin to `CORS_ORIGINS`.
- The database is published on `127.0.0.1:5433` (not 5432, to avoid clashing with a local PostgreSQL).
- The `api` container runs `scripts/init_db.py` on every start, so tables added in a newer version are created in an existing database.
- To open the admin pages of the Cloud Control Center, set `BOOTSTRAP_ADMIN_EMAIL` in `.env` to your e-mail and run `docker compose restart api`, or run `docker compose exec api python scripts/make_admin.py you@example.com`.
- The Docker stack was built and run on Windows. It was not run on Linux or macOS.

## 8. Run without Docker

**1. Database.** Install PostgreSQL 16+ with PostGIS, create a database and user (`agriagent` / `agriagent`), or start only the database container with `docker compose up -d db` (published on `localhost:5433`). With a manual install, run `database/01_create_database.sql` and then `python scripts/init_db.py`.

**2. Back end** (terminal 1):
```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env          # edit DATABASE_URL if your user or password differ
python scripts\init_db.py       # safe to re-run; run it again after every update
uvicorn app.main:app --reload --port 8000
```
Check http://localhost:8000/api/health.

**3. Front end** (terminal 2):
```powershell
cd frontend
npm install
npm run dev                      # http://localhost:5173
```

Windows: if "Run now" fails with a `proj.db` message, PostGIS from Stack Builder has set `PROJ_LIB`; `backend/app/__init__.py` points rasterio at its bundled data to avoid this.

## 9. Configuration (.env)

Copy `.env.example` to `.env` next to `docker-compose.yml` (Docker) or `backend/.env.example` to `backend/.env` (no Docker). Every value is optional for a first local run. Never commit `.env`.

| Variable | Default | Meaning |
|---|---|---|
| `JWT_SECRET` | placeholder | Secret for signing tokens. Set a long random value |
| `BOOTSTRAP_ADMIN_EMAIL` | empty | The account with this e-mail becomes administrator at API start |
| `DATABASE_URL` | local PostgreSQL | Set automatically in Docker |
| `CORS_ORIGINS` | localhost origins | Allowed browser origins (set in `docker-compose.yml` for Docker) |
| `SATELLITE_PROVIDER` | `auto` | `auto`, `earth_search`, `cdse` or `none` |
| `CDSE_CLIENT_ID`, `CDSE_CLIENT_SECRET` | empty | Copernicus Data Space OAuth client (only for CDSE) |
| `ALLOW_SYNTHETIC` | `true` | Allow labelled synthetic demo data |
| `SCHEDULER_ENABLED`, `MONITOR_INTERVAL_MINUTES` | `true`, `360` | Automatic monitoring of active farms |
| `WORKER_ENABLED`, `WORKER_CONCURRENCY`, `JOB_MAX_ATTEMPTS` | `true`, `2`, `3` | Background job processing |
| `STORAGE_BACKEND` | `database` (`local` in Docker) | `database`, `local` or `s3` |
| `BACKUP_SCHEDULE`, `BACKUP_KEEP` | `manual`, `7` | Backups: manual, daily, weekly or monthly; how many scheduled ones to keep |
| `STORAGE_QUOTA_MB`, `MAX_UPLOAD_MB` | `1024`, `25` | Per-user file quota and upload limit |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | empty | E-mail alerts. Without them, e-mail shows as not configured |
| `SOILGRIDS_ENABLED` | `true` | Use ISRIC SoilGrids |
| `SOIL_OCR_ENGINE`, `TESSERACT_CMD` | `auto`, empty | Soil-report OCR; set the path to `tesseract.exe` on Windows if needed |
| `LLM_PROVIDER`, `LLM_URL`, `LLM_API_KEY`, `LLM_MODEL` | `anthropic`, empty | Optional language model for free-form answers. Empty means rule-based answers |
| `STT_URL`, `STT_API_KEY`, `STT_MODEL` | empty | Optional server-side speech-to-text |
| `S3_BUCKET_NAME`, `S3_ENDPOINT_URL`, `AWS_REGION`, `QUEUE_BACKEND`, `SQS_QUEUE_URL` | empty / `database` | Only for the optional S3 / SQS setup |

Anything not configured is shown in the app as "not configured". No secret is ever sent to the browser.

## 10. Using the application

1. **Register and sign in.** Choose English or ಕನ್ನಡ in the header.
2. **Add a farm.** Farms → Add farm. Draw the boundary on the map, then enter crop, planting date, irrigation method, and soil values or soil moisture if you know them.
3. **See satellite results.** Open the farm and run monitoring. With live mode on, the app fetches recent Sentinel-2 scenes and computes indices; otherwise use **Create demo history** and choose **Synthetic demo data** (always labelled **SYNTHETIC DEMO**).
4. **Read the Advisor.** Each card shows the advice, the evidence type and the confidence.
5. **Check weather and irrigation.** Weather shows observed data, the 7-day forecast and alerts. The advisor gives the weekly water need.
6. **Try What-if scenarios.** Choose a scenario card, or compare all of them.
7. **Ask the Assistant** about your farm in English or Kannada.
8. **Manage data.** Manage → Cloud: files, jobs, backups, monitoring (admin pages need an admin account).

## 11. Satellite data sources

Real Sentinel-2 L2A imagery can be fetched from two public sources. In `auto` mode Earth Search is used, or Copernicus Data Space when its credentials are set.

| | Option 1: Earth Search | Option 2: Copernicus Data Space (CDSE) |
|---|---|---|
| Account | None | Free account and an OAuth client |
| Scene search | STAC API: `earth-search.aws.element84.com/v1` | STAC API: `stac.dataspace.copernicus.eu/v1` |
| Login | Not needed | Token from `identity.dataspace.copernicus.eu` |
| Pixels | Cloud Optimized GeoTIFFs on AWS, clipped to the farm | Sentinel Hub Process API |
| Bands | B02, B04, B05, B08, B11 and the Scene Classification Layer | same |
| Settings | `SATELLITE_PROVIDER=earth_search` | `CDSE_CLIENT_ID`, `CDSE_CLIENT_SECRET` |
| Code | `backend/app/services/earthsearch.py` | `backend/app/services/cdse.py` |

Both use the `sentinel-2-l2a` collection, skip scenes that are too cloudy, and mask clouds with the Scene Classification Layer.

**Status:** Earth Search live mode was run once on a local Docker setup, and the Cloud page showed one real Sentinel-2 observation saved. That is a single check, not a validation of accuracy or of continuous monitoring. CDSE has not been run live. Demo data is always labelled **SYNTHETIC DEMO**.

## 12. API overview

Interactive documentation: http://localhost:8000/docs. Main groups:

| Prefix | Purpose |
|---|---|
| `/api/auth` | register, login, refresh, logout, password reset, profile |
| `/api/farms` | farms, boundaries, observations, weather, early risk, reports |
| `/api/monitoring`, `/api/intelligence` | monitoring jobs, agent runs, investigations, ground reports |
| `/api/alerts` | alerts and preferences |
| `/api/farms/{id}/advisor` | Farm Advisor cards and weather alerts |
| `/api/soil` | soil analysis, soil colour, soil scan |
| `/api/farm-intel` | farm intelligence overview and yield |
| `/api/chatbot` | assistant conversations, voice, preferences |
| `/api/cloud`, `/api/cloud-center` | storage, jobs, backups, monitoring, settings |
| `/api/whatif` | What-if scenarios, comparison, history, follow-up questions, PDF |
| `/api/health`, `/api/ready` | health and readiness checks |

## 13. Database

PostgreSQL 16 with PostGIS; the schema defines 53 tables. Main groups:

- **Accounts:** users, sessions, refresh tokens, audit logs.
- **Farms:** farms (PostGIS polygons), crop and soil values, sensor readings, ground reports, yield records.
- **Satellite:** satellite observations (indices, NDVI images, GeoTIFFs), crop-health results, weather.
- **Alerts and agents:** alerts, delivery logs, monitor jobs, agent runs and events, investigations.
- **Assistant:** conversations and messages, preferences.
- **Cloud Control Center:** managed files, jobs, backups, events, settings.
- **What-if:** runs, recommendations, follow-up questions, feedback, preferences.

`database/schema.sql` is idempotent. Apply it with `python backend/scripts/init_db.py` (Docker does this on start). No migration tool (Alembic) is used.

## 14. Tests

```powershell
cd backend
pip install -r requirements-dev.txt
python -m pytest             # 308 tests; database tests skip if PostgreSQL is unreachable
```

- Stop the running api and worker before testing, because they would pick up test jobs from the shared queue.
- Backup and restore tests need `pg_dump` and `pg_restore` on PATH (or `PG_BIN_DIR`).
- Front end: `cd frontend && npm run build` (type-check and build) and `npm test` (geometry, geocoding and yield utilities).
- External services (weather, forecast, satellite) are mocked in the tests; no test calls the network.

## 15. Status: what works and what does not

| Part | Status |
|---|---|
| Accounts, sessions, farms, PostGIS boundaries | Working, tested |
| NDVI / NDRE / NDMI / EVI, cloud masking, stress areas | Working, tested with synthetic imagery; one live Earth Search observation seen |
| Stress states, severity, alert de-duplication | Rule and score model with configurable assumptions. **Not a trained ML model** |
| Monitoring "agents" | Deterministic, tool-limited services with logged steps. **Not LLM-driven** |
| Advisor, irrigation, What-if | Rule and model based on stored data; irrigation uses an FAO-56 style estimate; the early-risk model is **not calibrated on yield data**, so no yield or income is promised |
| AI Assistant | Rule-based answers from the farmer's own data; optional LLM rephrase when a key is set |
| Weather, forecast, SoilGrids | Implemented; availability depends on network access |
| Alerts | Stored in the app (English and Kannada). E-mail only if `SMTP_*` is set. **SMS and push are not connected** (logged as `not_configured`) |
| Voice (read-aloud, microphone) | Uses the browser. Kannada read-aloud needs a Kannada voice on the device |
| Kannada text | Needs review by a native speaker |
| Backup and restore | Tested on a scratch database; restore of the live database through the UI was not exercised |
| S3 / MinIO storage, SQS queue | Implemented and unit-tested with mocks; not run against real services |
| Copernicus (CDSE) live download | Implemented from public documentation; **not run live** |
| AWS deployment (Terraform) | Written, **never validated or applied** |
| Docker stack | Built and run on Windows only |

Not implemented: Redis or Celery (replaced by the PostgreSQL queue), Alembic migrations, Landsat, SAVI / MSAVI, SMS and push providers, automated equipment control (every recommendation needs the farmer), a trained crop-disease model.

Estimates may be wrong. Thresholds depend on crop, stage, season and sensor.

## 16. Security

- Passwords are hashed with Argon2id; tokens are short-lived JWTs with rotating refresh tokens; repeated failed logins lock the account for a while.
- Every farm, file, job, report and history query is scoped to the signed-in user in SQL. Admin pages need the admin role.
- No secret is stored in the code or sent to the browser. The AI key stays on the server.
- Uploads are limited by size and checked by content type; files can be verified by SHA-256.
- Important actions are written to an audit log.
- **Never commit `.env`.** Only `.env.example` belongs in the repository; `.gitignore` already excludes `.env`, backups and dumps.
- Before real use: set a strong `JWT_SECRET`, set `DEV_RETURN_RESET_CODE=false`, and serve the site over HTTPS.

## 17. Troubleshooting

| Problem | Fix |
|---|---|
| 502 on login (Docker) | `docker compose ps`. If `frontend` is missing, port 8081 is probably in use: `netstat -ano \| findstr :8081`, or change the port |
| A service is `unhealthy` | `docker compose logs --tail 60 api` |
| Page shows an old version | `docker compose up -d --build`, then press Ctrl+F5 |
| Cannot reach the database (no Docker) | Check `DATABASE_URL`; the Docker database is on port 5433, a local install is on 5432 |
| No admin pages in Cloud | Set `BOOTSTRAP_ADMIN_EMAIL` and restart the api, or run `make_admin.py` |
| Live satellite data does not appear | Check internet access and `SATELLITE_PROVIDER`; look at the Cloud page, Services tab |
| No Kannada read-aloud | Install a Kannada text-to-speech voice in the operating system, or read the text and PDF |
| Soil-report OCR does nothing | Install Tesseract and set `TESSERACT_CMD` |
| Tests hang or fail strangely | Stop the api and worker, and clear queued `monitor_jobs` |

## 18. Optional: AWS deployment

`infra/terraform/` describes CloudFront and S3 for the site, ECS Fargate for the api and worker, RDS PostgreSQL with PostGIS, SQS for jobs, and Secrets Manager. It has **not been validated or applied**, and AWS resources cost money. Read `DEPLOY.md` and the output of `terraform plan` before applying anything. Nothing in this project requires AWS.

## 19. More documentation

| File | Topic |
|---|---|
| `START_HERE.md`, `RUN.md` | Step-by-step manual setup on Windows |
| `DEPLOY_WINDOWS.md`, `DEPLOY.md` | Windows deployment notes, cloud deployment guide |
| `ADVISOR.md` | Farm Advisor and weather alerts |
| `WHATIF.md` | What-if scenarios |
| `ASSISTANT_AI.md` | AI Assistant |
| `CLOUD_CENTER.md` | Cloud Control Center, backup and restore |
| `SOIL_2.md`, `SOIL_AI.md` | Soil analysis |
| `YIELD_2.md`, `INTEL_2.md` | Yield and farm intelligence |
| `TRAINING.md` | Notes on model training |

Some of these guides still mention port 8080; with the current `docker-compose.yml` the site is on 8081.

## 20. Licence and credits

- Fonts in `backend/app/assets/fonts/` are Noto Sans and Noto Sans Kannada under the SIL Open Font License (`OFL-NotoSans.txt`).
- Satellite data: Copernicus Sentinel-2 (via Earth Search or Copernicus Data Space). Weather: Open-Meteo. Soil maps: ISRIC SoilGrids.
- Add a licence for the project code before publishing it publicly if you want others to reuse it.
