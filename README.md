# DataX

**Your Data. Diagnosed. Understood. Trusted.**

DataX is a free, open-source web application, usable by anyone without an account, for checking the health of tabular data. Upload a CSV, TSV, Excel, JSON or Parquet file and it profiles every column, scores data quality, flags unusual rows, detects drift between samples, and suggests repairs. Nothing is changed until you approve a preview, and the newest repair can always be rolled back. If you have a history of pipeline runs with known outcomes, it can also learn which runs are likely to fail.

## What it does

| Area | Details |
|---|---|
| Datasets | CSV, TSV, Excel (.xlsx and .xls), JSON and Parquet upload with a choice of Excel sheet, and size, row and column limits. The original file is never modified |
| Profiling | Types, missing and distinct values, duplicates, summary statistics, distributions |
| Quality score | Completeness, uniqueness, validity and consistency, with weights and rules you set |
| Anomalies | IQR bounds per column and an Isolation Forest over whole rows, with a comparison of the two |
| Drift | PSI, Kolmogorov-Smirnov and chi-square tests between two datasets or two periods |
| Pipeline risk | Random Forest trained on your labelled run history and evaluated on later runs |
| Diagnostics | Rule-based findings, each with a reason, a suggestion and its side effects |
| Repair | Preview, approval, versioning, rollback and an audit log |
| Pipeline graph | An editable map of stages, linked to datasets and to real run records |
| Reports | PDF and CSV |

## Quick start

You need Python 3.14 and Node.js 26, the versions this project was tested with.

Download the code with **Code > Download ZIP** on GitHub, or clone it:

```powershell
git clone https://github.com/Richal14/DataX.git
cd DataX
```

**1. API** (first terminal)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

**2. Web app** (second terminal)

```powershell
cd frontend
npm ci
npm run dev
```

**On Windows, after this first setup,** double-click `start-datax.bat` instead. It starts whichever parts are not running and opens the browser. Close the two DataX windows to stop.

Open <http://localhost:5173> and upload a dataset. There is no sign-up: files belong to a private session in that browser and are removed after 7 days. **Settings > Delete my data** removes them at once. On macOS or Linux, use `.venv/bin/python` instead of `.venv\Scripts\python`.

No configuration is needed for development: DataX uses SQLite and generates a signing key in `backend/storage/`.

Interactive API documentation is at <http://localhost:8000/docs>.

## Run with Docker

```bash
cp .env.example .env      # then fill in the two secrets; the file says how
docker compose up --build
```

Open <http://localhost:8080>. This starts PostgreSQL, the API and an nginx server for the web app.

> The Docker and PostgreSQL setup has not yet been run end to end; development used SQLite. The table definitions were checked against SQLAlchemy's PostgreSQL dialect, and the pinned packages install on Windows with Python 3.14.

For anything beyond your own machine, put it behind HTTPS.

## Tests

```powershell
cd backend
.venv\Scripts\python -m pytest -n 4
```

The tests cover ingestion, statistics checked against hand calculations or a second method, repairs, the risk model, and the API including access control between users. The interface has no automated tests.

## Sample data

Everything in `backend/sample_data/` is **synthetic** and marked as such in the app. `ground_truth.json` records the defects that were planted. Regenerate it with `python -m scripts.generate_samples` from `backend/`.

## Configuration

Variables go in `backend/.env` for development, or in `.env` for the ones Docker Compose passes on.

| Variable | Default | Meaning |
|---|---|---|
| `DATAX_ENVIRONMENT` | `development` | `production` makes the secret key mandatory |
| `DATAX_SECRET_KEY` | generated in development | Signs session tokens, at least 32 bytes |
| `DATAX_DATABASE_URL` | SQLite in the storage folder | For example `postgresql+psycopg://user:pass@host/db` |
| `DATAX_STORAGE_DIR` | `backend/storage` | Uploaded files, versions and models |
| `DATAX_CORS_ORIGINS` | `http://localhost:5173`, `http://127.0.0.1:5173` | Comma-separated origins |
| `DATAX_GUEST_DAYS` | `7` | How long a visitor's session and files are kept |
| `DATAX_GUEST_MAX_PER_WINDOW` | `60` | New visitors allowed from one address every 5 minutes |
| `DATAX_MAX_UPLOAD_MB` | `50` | Largest upload |
| `DATAX_MAX_STORAGE_MB` | `0` (no limit) | Space per visitor for uploads, repaired versions and models. Set one, such as `500`, on a public server |
| `DATAX_MAX_ROWS`, `DATAX_MAX_COLUMNS` | `1000000`, `500` | Largest table |
| `DATAX_MAX_UNCOMPRESSED_MB` | `1024` | Largest Parquet or Excel file once decompressed |

## Project layout

```
backend/
  app/api/        HTTP routes
  app/services/   analysis, repair and report logic
  app/models/     database tables
  scripts/        sample data generator and evaluation
  sample_data/    synthetic datasets
  tests/
frontend/
  src/pages/      one file per screen
  src/components/ shared interface parts
  src/charts/     chart components
docs/
```

## Documentation

- [Architecture and methods](docs/ARCHITECTURE.md): how results are calculated, design decisions, known limitations
- [Evaluation](docs/EVALUATION.md): measured results on the synthetic data

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

[MIT](LICENSE)
