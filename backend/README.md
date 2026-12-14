# Smart Inventory Backend

This directory contains the backend foundation, User and Product persistence
models, authentication, role-based user account management, and the Product
Management, Inventory Movement, and internal Sales Order APIs. Forecasting is
not implemented.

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

The application does not connect to PostgreSQL during startup. The database
engine is created on first use of the database dependency.

## Configuration

Copy the safe placeholder file:

```powershell
Copy-Item .env.example .env
```

Set `DATABASE_URL` in `.env` to a PostgreSQL connection URL that uses the
`psycopg` driver, for example
`postgresql+psycopg://<user>:<password>@localhost:5432/smart_inventory-db`.
Replace the placeholders locally; do not commit real credentials. The engine
uses connection pre-ping, does not echo SQL or bound parameters, and is shared
between requests. Database sessions are closed by the FastAPI dependency.
The application always loads `backend/.env` relative to the backend project,
regardless of the command's current working directory. Exported environment
variables still take precedence over values in the file.

Set `JWT_SECRET_KEY` in the ignored local `.env` to a random value of at least
32 characters. Generate one locally with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Copy the output into `.env`; do not put it in source control. The default
algorithm is HS256 and access tokens expire after 30 minutes.

## Database and migrations

Use the existing `smart_inventory-db` PostgreSQL database and configure the
local `.env` from the existing settings. Alembic reads those typed settings
and compares the imported ORM metadata, including the User model.
At this phase, autogeneration ignores existing database tables that are not
represented by ORM models, so the legacy schema is not dropped.

The initial migration, `2c7e1ade1e19_migrate_legacy_users.py`, was generated
against the existing legacy schema. It updates only the `users` table and
refuses to proceed if that table contains accounts, because usernames and
current role values cannot be inferred. It expects the legacy `users` table
with `role_id` and `password_hash`; it is not a blank-database bootstrap.
Apply it with:

```powershell
alembic upgrade head
```

For later model changes, generate a new revision with
`alembic revision --autogenerate -m "describe change"` command, review it, and
then apply it with `alembic upgrade head`. Do not use SQLAlchemy `create_all`
or execute the legacy `database/schema/create_tables.sql` as a substitute for
Alembic migrations. If the target database already contains tables, inspect its
schema and migration state before autogenerating or applying changes.

The initial User role values are `ADMIN`, `INVENTORY_MANAGER`, and `EMPLOYEE`.
Username and email uniqueness is enforced case-insensitively by database
indexes. PostgreSQL connectivity and migration application require a real
database URL and are not performed during application startup.

## Internal sales orders

The internal order API uses separate `internal_sales_orders` and
`internal_sales_order_items` tables. The existing `sales_orders` and
`sales_order_items` tables belong to the legacy external-integration/payment
schema and are left unchanged.

Authenticated employees can create, view, and edit their own draft orders and
cancel their own drafts, but cannot confirm orders. Admins and Inventory
Managers can access and manage any order, confirm any draft, and cancel any
draft. Confirmation locks its product rows in ascending ID order, validates all
stock, then updates stock, appends linked `OUT` movements, and records the
order transition in one transaction. Confirmed orders cannot be edited or
cancelled; cancellation applies only to drafts.

Order lines preserve product name and SKU snapshots. Monetary snapshots and
totals are omitted because no project currency is established. `total_quantity`
is derived from the order lines.

Endpoints:

- `POST /api/v1/sales-orders` — create a draft with distinct active products.
- `GET /api/v1/sales-orders` — list with pagination, status, and date filters.
- `GET /api/v1/sales-orders/{order_id}` — retrieve an order and its lines.
- `GET /api/v1/sales-orders/{order_id}/items` — retrieve order lines.
- `PATCH /api/v1/sales-orders/{order_id}` — edit a draft's note or lines.
- `POST /api/v1/sales-orders/{order_id}/confirm` — atomically fulfill a draft.
- `POST /api/v1/sales-orders/{order_id}/cancel` — cancel a draft without
  changing stock.

JWT and CORS settings use the existing typed configuration. JWT signing reads
`JWT_SECRET_KEY`, `JWT_ALGORITHM`, and `ACCESS_TOKEN_EXPIRE_MINUTES`.

## Authentication and staff accounts

Passwords are stored as Argon2id hashes. `POST /api/v1/auth/login` accepts a
`username` and password; the username field also accepts an email address, and
the legacy `login` JSON property is accepted. Invalid usernames and passwords
receive the same generic response. Use the returned bearer token for
`GET /api/v1/auth/me` and protected routes.

Only Admin users can use `/api/v1/users` to create, list, view, update, and
activate/deactivate staff accounts. New accounts default to Employee; Admins
may assign any defined role. The API never returns password hashes and
prevents deactivating or demoting the final active Admin.

Bootstrap the first Admin interactively after applying the database migration:

```powershell
python -m app.bootstrap_admin
```

The command prompts for account details and a password without echoing the
password. It refuses to create another Admin if one already exists.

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
