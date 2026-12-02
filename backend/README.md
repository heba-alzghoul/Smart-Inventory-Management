# Smart Inventory Backend - Phase 2 Foundation

This directory contains the backend foundation only. Authentication, master data,
inventory operations, sales orders, and forecasting are not implemented.

## Python environment

The repository's verified interpreter is Python 3.14.6. Before runtime use,
install dependencies from this directory:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[test]"
```

The foundation does not connect to PostgreSQL during startup or testing.

## Configuration

Copy the safe placeholder file:

```powershell
Copy-Item .env.example .env
```

Set `DATABASE_URL` only when preparing a real application database. Do not
use placeholder credentials against the existing database. The backend must not
drop or recreate `smart_inventory_db`; this phase makes no database changes.

JWT and CORS settings are typed foundation configuration. JWT behavior is not
implemented in this phase.

## Run locally

From the `backend` directory:

```powershell
uvicorn app.main:app --reload
```

Open:

- Health: `http://127.0.0.1:8000/api/v1/health`
- OpenAPI: `http://127.0.0.1:8000/docs`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

## Foundation tests

```powershell
pytest
```
