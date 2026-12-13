<div align="center">

# 🌾 AGROINTEL-X Cloud

**Satellite crop-health monitoring, farm advisor and bilingual (English / ಕನ್ನಡ) What-if decision support for farmers**

`FastAPI` · `PostgreSQL + PostGIS` · `React + TypeScript` · `Docker` · `Sentinel-2`

*Mini project, Dept. of CSE, SVCE (2026-2027)*

</div>

---

## ✨ What it does

| | Feature | Summary |
|---|---|---|
| 🛰️ | **Satellite monitoring** | Draw a farm on the map; NDVI / NDRE / NDMI / EVI from Sentinel-2, cloud masking, stress areas, alerts in English and ಕನ್ನಡ |
| 🌦️ | **Weather and irrigation** | Observed weather and 7-day forecast (Open-Meteo), FAO-56 style weekly water need, weather alerts |
| 🌱 | **Farm Advisor, Soil, Yield, Crop photo check** | Plain advice cards with the evidence behind each one (measured / satellite / forecast / entered / estimated / synthetic) |
| 🔮 | **What-if scenarios** | Farmer-friendly results in plain English and Kannada: +30 mm rain, full irrigation, rain + irrigation, delay irrigation, inspect the field, and a side-by-side comparison. History, follow-up questions, read-aloud, microphone input, English/Kannada PDF, share. See [WHATIF.md](WHATIF.md) |
| 💬 | **AI Assistant** | Chat and voice assistant; rule-based unless an LLM key is set |
| ☁️ | **Cloud Control Center** | Storage explorer, jobs, backup and restore, monitoring, integrations, security and audit (Manage → Cloud) |
| 🐳 | **One-command local stack** | `docker compose up -d --build` starts db, api, worker and frontend. No AWS account needed |

## 📸 Screenshots

| What-if (English) | What-if (ಕನ್ನಡ) |
|---|---|
| ![What-if English](docs/screenshots/whatif-desktop-en.png) | ![What-if Kannada](docs/screenshots/whatif-desktop-kn.png) |

Screenshots in `docs/screenshots/` use **SYNTHETIC DEMO** data.

## 🧰 Technology

| Layer | Tools |
|---|---|
| Back end | Python 3.12, FastAPI, Uvicorn, psycopg 3, Pydantic, Argon2, PyJWT, httpx |
| Image and geo | NumPy, rasterio, Shapely, OpenCV, Pillow, pytesseract (OCR), pypdf, ReportLab (English PDF reports) |
| PDF in Kannada | fpdf2 + HarfBuzz (uharfbuzz) with bundled Noto Sans fonts (SIL OFL) |
| Database | PostgreSQL 16 + PostGIS. The job queue is a PostgreSQL table; no Redis |
| Front end | React 18, TypeScript, Vite, React Router, Leaflet (maps), Three.js (3D field view), browser Web Speech for voice |
| Data sources | Open-Meteo (weather), Sentinel-2 L2A via Earth Search or Copernicus Data Space, ISRIC SoilGrids (soil) |
| AI | Rule-based by default; optional LLM provider (Gemini or Anthropic) when a key is set |
| Run and deploy | Docker Compose (db, api, worker, Nginx frontend, optional MinIO); Terraform for AWS (written, not deployed) |
| Tests | pytest: 308 passing |

## 🗂️ Project structure

```
agrointel-x/
  backend/                 FastAPI app (app/), scripts/ (init_db, make_admin), tests/
    app/services/whatif.py       What-if engine (plain-language EN/KN results)
    app/services/whatif_pdf.py   English/Kannada PDF
    app/routers/whatif.py        /api/whatif endpoints
    app/assets/fonts/            Noto Sans + Noto Sans Kannada (OFL)
  frontend/                React + TypeScript + Vite
    src/components/whatif/       What-if page
  database/schema.sql      PostgreSQL + PostGIS schema (idempotent); 02_schema_complete.sql = full copy
  docker-compose.yml       db + api + worker + frontend (+ optional MinIO: --profile s3)
  .env.example             settings (copy to .env)
  scripts/                 backup.sh/.ps1, restore.sh/.ps1
  hardware/                ESP32 soil-sensor sketch
  infra/terraform/         AWS infrastructure (written, not deployed; see DEPLOY.md)
  docs/screenshots/        What-if screenshots
  *.md                     feature guides
```

## 🚀 Quick start with Docker (recommended)

1. Install **Docker Desktop** and start it.
2. In the project folder (PowerShell):

```powershell
copy .env.example .env        # then edit .env: set JWT_SECRET and BOOTSTRAP_ADMIN_EMAIL
docker compose up -d --build
docker compose ps             # db, api, worker, frontend should be Up (db/api/worker healthy)
```

3. Open **http://localhost:8081** (API health: http://localhost:8000/api/health).
4. Register an account, add a farm (draw the boundary on the map), then open **What-if scenarios**.

```powershell
docker compose logs -f api    # watch the API log
docker compose down           # stop; your data stays in Docker volumes
docker compose down -v        # stop and DELETE all data
```

To open the admin pages of the Cloud Control Center, set `BOOTSTRAP_ADMIN_EMAIL` in `.env` to your e-mail and run `docker compose restart api`, or run
`docker compose exec api python scripts/make_admin.py you@example.com`.

The `api` container applies the database schema on every start (idempotent), so tables added in a new version appear in an existing database.
**Port 8081** is used for the site because 8080 is often taken on Windows. Change it in `docker-compose.yml` (`frontend` → `ports`) and add the new origin to `CORS_ORIGINS`.
The Docker stack was built and run on Windows. It was not run on Linux or macOS.

## 🛠️ Run without Docker

**1. Database.** Install PostgreSQL 16+ with PostGIS, create a database and user (`agriagent` / `agriagent`), or start only the database container: `docker compose up -d db` (published on **localhost:5433**).

**2. Backend** (terminal 1):
```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
python scripts\init_db.py          # safe to re-run; run again after every update
uvicorn app.main:app --reload --port 8000
```
Check http://localhost:8000/api/health and the API docs at http://localhost:8000/docs.

**3. Frontend** (terminal 2):
```powershell
cd frontend
npm install
npm run dev                         # http://localhost:5173
```

## 🔮 What-if scenarios in one minute

Open **What-if scenarios**, pick a scenario card, and read the result in sections: current field condition, selected scenario, expected changes, impact on the crop, recommended actions, warning, and why (which saved data was used). Percentages appear only under **Technical details**.

- **Bilingual:** English / ಕನ್ನಡ switch, remembered per user.
- **Honest data:** every statement is tagged measured, satellite, forecast, entered, model estimate or SYNTHETIC DEMO. Predictions are never shown as observations.
- **Missing data:** the page says exactly *"Not enough information is available to make a reliable prediction. Please update your farm information or inspect your field."*
- **No yield promise:** the model is not calibrated on yield data, so no yield or income number is given.
- **Extras:** comparison view, scenario history, follow-up questions (rule-based unless an LLM is configured), read-aloud, microphone input, PDF in English or Kannada, share.

Details, API and test list: [WHATIF.md](WHATIF.md).

## 🛰️ Satellite data sources

Real Sentinel-2 L2A imagery can be fetched from two public sources. `SATELLITE_PROVIDER` in `.env` is `auto`, `earth_search`, `cdse` or `none`. In `auto`, Earth Search is used, or Copernicus Data Space when its credentials are set.

| | Option 1: Earth Search | Option 2: Copernicus Data Space (CDSE) |
|---|---|---|
| Account | None needed | Free account and an OAuth client |
| Scene search | STAC API: `earth-search.aws.element84.com/v1` | STAC API: `stac.dataspace.copernicus.eu/v1` |
| Pixels | Cloud Optimized GeoTIFFs on AWS, clipped to the farm | Sentinel Hub Process API |
| Bands | B02, B04, B05, B08, B11 and the Scene Classification Layer | same |
| Settings | `SATELLITE_PROVIDER=earth_search` | `CDSE_CLIENT_ID`, `CDSE_CLIENT_SECRET` |
| Code | `backend/app/services/earthsearch.py` | `backend/app/services/cdse.py` |

**Status:** Earth Search live mode was run once on a local Docker setup; the Cloud page showed one real Sentinel-2 observation saved. That is a single check, not a validation of accuracy or of continuous monitoring. **CDSE has not been run live** (no credentials were used). Demo data is always labelled **SYNTHETIC DEMO** and is not a real satellite image.

## ✅ What is real and what is not

| Part | Status |
|---|---|
| Accounts (Argon2id, JWT with rotating refresh tokens), farms, PostGIS boundaries | Working, tested |
| NDVI/NDRE/NDMI/EVI, cloud masking, stress areas | Working, tested with synthetic imagery; one live Earth Search observation seen |
| Stress / anomaly states, severity, alert de-duplication | Rule and score model with configurable assumptions, **not a trained ML model** |
| Monitoring "agents" | Deterministic, tool-limited services with logged steps, **not LLM-driven** |
| What-if module | Uses the early-risk model, FAO-56 irrigation estimate and stored farm data; **not calibrated on yield data** |
| Alerts | Stored in-app (EN/KN). E-mail only if `SMTP_*` is set. **SMS and push are not connected** (logged as `not_configured`) |
| Weather and soil services | Open-Meteo and SoilGrids implemented; availability depends on network access |
| Voice (read-aloud, microphone) | Uses the browser. Kannada read-aloud needs a Kannada voice on the device |
| Kannada text | Needs review by a native speaker |
| AWS deployment (Terraform) | Written, **never applied** |
| Docker stack | Built and run on Windows |

Estimates may be wrong. Thresholds depend on crop, stage, season and sensor. Satellite greenness alone cannot confirm a disease or pest: always inspect the field.

## 🧪 Tests

```powershell
cd backend
pip install -r requirements-dev.txt
python -m pytest              # 308 tests; the database ones skip if PostgreSQL is unreachable
```
Stop the running API and worker before testing, because they would pick up test jobs from the shared queue. Backup and restore tests need `pg_dump` / `pg_restore` on PATH.

## 🔐 Security notes

- **Never commit `.env`.** Only `.env.example` belongs in the repository. `.gitignore` already excludes `.env`.
- No secrets are stored in the code or sent to the browser; the AI key stays on the server.
- Every farm, run and history query is scoped to the signed-in user.

## 🩹 Troubleshooting

| Problem | Fix |
|---|---|
| **502 on login (Docker)** | `docker compose ps`; if `frontend` is missing, port 8081 is probably taken: `netstat -ano \| findstr :8081`, or change the port |
| **A service is `unhealthy`** | `docker compose logs --tail 60 api` |
| **Page shows old version** | `docker compose up -d --build`, then Ctrl+F5 |
| **No Kannada voice** | Install a Kannada text-to-speech voice in Windows, or use the PDF / text |
| **"Run now" returns 500 with a `proj.db` message (Windows, no Docker)** | PostGIS from Stack Builder sets `PROJ_LIB`; `backend/app/__init__.py` points rasterio at its bundled data |

## ☁️ Optional: AWS

`infra/terraform/` describes CloudFront + S3, ECS Fargate, RDS PostgreSQL/PostGIS, SQS and Secrets Manager. It has **not been validated or applied** and AWS costs money. Read `DEPLOY.md` before running `terraform plan`. Nothing in this project requires AWS.

## 📚 More guides

`WHATIF.md` · `ADVISOR.md` · `ASSISTANT_AI.md` · `CLOUD_CENTER.md` · `SOIL_2.md` · `SOIL_AI.md` · `YIELD_2.md` · `INTEL_2.md` · `DEPLOY.md` · `DEPLOY_WINDOWS.md` · `RUN.md` · `START_HERE.md`

## 📝 Notes

- AGROINTEL-X and AgriAgent Cloud are the same project. The database is still named `agriagent`.
- Not implemented: Redis/Celery (replaced by the PostgreSQL queue), Alembic migrations (`scripts/init_db.py` applies an idempotent schema), Landsat, SMS/push providers, automated equipment control. Every recommendation needs the farmer.

## 📄 Licence

Fonts in `backend/app/assets/fonts/` are Noto Sans under the SIL Open Font License (`OFL-NotoSans.txt`). Add a licence for the project code before publishing it publicly if you want others to reuse it.
