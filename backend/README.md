# Smart Inventory Backend

This directory contains the User, Product, Category, Supplier, and Inventory
Movement persistence models, authentication, role-based user account
management, Product Management, Inventory Adjustment/Audit History, internal
Sales Order, Dashboard, and product QR APIs. Forecasting is not implemented.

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

The Alembic chain is:

```text
b48ce1a72d06 -> 2c7e1ade1e19 -> 33d76aa6bc70 -> c7bac881ec22
  -> 9d5a41c7b2e8 -> 6b83d4a19e27 -> a47c91de503b
  -> d2af8c6e419b
```

`b48ce1a72d06` is the baseline migration. It creates the original 13-table
legacy schema and the two indexes required by the following migrations.
`2c7e1ade1e19` transforms the legacy `users` table, including replacing
`role_id` and `password_hash` with the current user fields.
`33d76aa6bc70` transforms the legacy `products` table to the current product
fields. `c7bac881ec22` adds the separate internal sales-order tables.
`9d5a41c7b2e8` adds inventory-movement indexes.
`6b83d4a19e27` adds managed fields to the existing categories and suppliers
tables. `a47c91de503b` backfills product category relationships, adds the
optional supplier relationship. `d2af8c6e419b` adds stock snapshots and a
constrained sales-order link to inventory movements, and is the current
Alembic head.

Alembic reads `DATABASE_URL` from application settings and imports the ORM
metadata. Autogeneration ignores existing database tables that are not
represented by ORM models; it does not replace these explicit migrations.
Do not use SQLAlchemy `create_all` or execute
`database/schema/create_tables.sql` as a substitute for migrations.

### Initialize a blank database

Point `DATABASE_URL` at a dedicated, empty PostgreSQL database. From the
`backend` directory, apply the full chain:

```powershell
alembic upgrade head
```

The baseline creates the legacy schema first; the subsequent revisions migrate
users and products and add the internal sales-order tables.

### Upgrade an existing database

Before upgrading an existing database, take an appropriate backup and inspect
its schema and `alembic_version` state. If it is already tracked at a revision
in the chain above, `alembic upgrade head` applies only the remaining
migrations through `d2af8c6e419b`.
The existing incremental test migration script is intentionally pinned to
the earlier category-link revision `a47c91de503b`; it does not apply the later
inventory-ledger migration.

Do not run `alembic upgrade head` directly against an existing, unversioned
legacy schema: the baseline would try to create tables that already exist. The
repository does not automatically detect or validate an unversioned schema.
Only if you have verified that the schema exactly matches the baseline,
including `idx_users_role_id` and `idx_products_category_id`, and that the
`users` and `products` tables meet the later migrations' empty-table
requirements, you can mark the baseline as applied and continue:

```powershell
alembic stamp b48ce1a72d06
alembic upgrade head
```

`alembic stamp` records a revision; it does not create or validate the schema.
The users and products migrations refuse to proceed when their respective
tables contain records, because the required username, role, and product-field
mappings cannot be inferred. Do not bypass these guards; define and review an
explicit data migration before proceeding with populated tables.

### Migrate the PostgreSQL test database

For the existing `smart_inventory_test_db` database at revision
`6b83d4a19e27`, use the repository-root
[`run_incremental_test_migration.ps1`](../run_incremental_test_migration.ps1).
It prompts for credentials, verifies the database, schema, parent revision,
product/category/supplier column state, and existing index definitions, then
upgrades and verifies revision `a47c91de503b`. The PostgreSQL test fixture
requires the current head `d2af8c6e419b`; the new head migration must therefore
be reviewed and applied separately before PostgreSQL integration tests can run.
Do not use the root `run_test_migrations.ps1` for this existing database; that
runner is only for a dedicated empty schema and applies the full migration
chain.

For later model changes, generate a revision with
`alembic revision --autogenerate -m "describe change"`, review it, and apply it
with `alembic upgrade head`. If a target has an unknown schema or migration
state, stop and resolve it before running migrations.

The initial User role values are `ADMIN`, `INVENTORY_MANAGER`, and `EMPLOYEE`.
Username and email uniqueness is enforced case-insensitively by database
indexes. PostgreSQL connectivity and migration application require a real
database URL and are not performed during application startup.

## Categories, suppliers, and products

Categories and suppliers are managed reference data. Any authenticated role
can list and retrieve them; Admins and Inventory Managers can create, update,
and deactivate them. Category names are unique with case-sensitive matching.
Supplier names may repeat.

- `/api/v1/categories` and `/api/v1/suppliers` support paginated `GET` and
  manager-only `POST`.
- `GET /api/v1/categories/{id}` and `GET /api/v1/suppliers/{id}` retrieve
  records, including deactivated reference data.
- Manager-only `PATCH /{id}` updates fields, and `DELETE /{id}` deactivates
  without physically deleting history.
- Categories with active products cannot be deactivated. Suppliers may be
  deactivated while products reference them; foreign keys restrict physical
  deletion.
- Product create/update uses `category_id` and optional `supplier_id`.
  Responses include `category_id`, `category_name`, `supplier_id`, and
  `supplier_name`. Referenced records must exist and be active when assigned.
- Product listing filters by `category_id`. The legacy `products.category`
  database column remains for downgrade safety and is not part of the API.

Migration `a47c91de503b` maps exact existing category text values to existing
or newly-created category records. Null, empty, and whitespace-only values map
to `Uncategorized`; exact duplicate values are inserted once, and distinct
case-sensitive names remain distinct. The migration does not assign existing
products to suppliers. Downgrade removes only the product relationship columns,
foreign keys, and indexes; it retains category records and the legacy product
text column to avoid discarding data. Downgrade is refused if products have
supplier assignments, because those new relationships have no legacy column.

## Inventory adjustments and audit history

Inventory changes use the existing append-only movement ledger. New operations
lock the product row and commit the stock update and movement in one transaction.
Receiving and issuing remain available through `POST /api/v1/movements` to
authenticated staff. `POST /api/v1/movements/returns` records incoming customer
returns. Admins and Inventory Managers only can use
`POST /api/v1/movements/adjustments`, which requires a positive quantity,
`direction` (`INCREASE` or `DECREASE`), and a nonblank reason. Employees cannot
make arbitrary stock adjustments.

Movement history is available through:

- `GET /api/v1/movements` with pagination and optional product, type, employee,
  sales-order, and timestamp filters.
- `GET /api/v1/movements/{movement_id}` for a movement detail.
- `GET /api/v1/products/{product_id}/movements` for a product's history with
  the same filters and pagination.

Responses include the authenticated employee, quantity magnitude, before/after
stock, derived signed quantity delta, reason/notes, timestamp, and optional
sales-order link. Historical movements retain `null` before/after values when
their original stock snapshots are unknown; the migration does not infer them.
Sales-order confirmation records one movement per product with a direct
restrictive foreign key and a database uniqueness guard. It remains atomic with
stock updates and cannot be repeated after confirmation.

Migration `d2af8c6e419b` preserves existing movements, backfills valid legacy
sales-order references, and aborts if it finds orphaned or duplicate order
movement links. Its downgrade refuses to discard recorded stock snapshots or
unified adjustment movements. No migration is run automatically by the
application or test fixture.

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

## Dashboard and product QR codes

`GET /api/v1/dashboard/summary` is available to every authenticated role. It
returns active product, category, and supplier counts; the count of active
products where `quantity_on_hand <= minimum_stock_level`; and the sum of
on-hand quantities for active products. The response also includes the
paginated low-stock products with category and optional supplier display names.
Use `page` (default 1), `page_size` (default 50, maximum 100), and `search`
(case-insensitive product name or SKU match) to browse that list. Inactive
products are excluded from both the summary and low-stock results.

`GET /api/v1/products/{product_id}/qr` returns an authenticated `image/png`
for any active product. The image contains only the product's existing opaque
QR token; it does not embed product details or grant access. Scan clients can
use that token with the existing authenticated
`GET /api/v1/products/qr/{qr_token}` lookup endpoint.

## Seven-day demand forecasts

Forecasting is restricted to Admins and Inventory Managers. The API supports:

- `GET /api/v1/forecasts/{product_id}?horizon_days=7` — seven daily predictions.
- `GET /api/v1/forecasts/{product_id}/total` — the seven-day total.
- `POST /api/v1/forecasts/batch` with `{"product_ids":[...]}` — per-product
  available/unavailable results, up to 100 products.

The horizon is fixed at seven consecutive days. The inference model is a
direct multi-output `RandomForestRegressor`; it predicts all seven days from
one historical feature row, avoiding recursive error accumulation. Features
are the notebook's lags, rolling means, and calendar values, built only from
information available before the forecast date. Predictions are nonnegative
expected units and never change inventory.

Application demand history is derived from `OUT` inventory movements. A
product is eligible only when its SKU exactly matches a `StockCode` in the
training metadata and it has 90 complete calendar days of history. Missing
movement dates are treated as zero. Products with at least 80% zero-demand
days in that window receive `FORECAST_UNAVAILABLE`: chronological validation
showed the Random Forest had substantially worse WAPE for that intermittent
group than a last-value baseline. Products without a mapping or enough history
receive typed unavailable/insufficient-data errors. `OUT` movements may
include non-customer issues, so these estimates are advisory.

The seven-day model and its schema/StockCode metadata are
`demand-forecasting/models/random_forest_7d.joblib` and
`demand-forecasting/models/random_forest_7d.json`. The API validates the
metadata, feature order, horizon, StockCode set, and scikit-learn version, and
loads the trusted local artifact once during application startup. A missing
or incompatible artifact leaves other APIs available and returns
`FORECAST_UNAVAILABLE` for forecast requests. Set `FORECAST_MODEL_PATH` only
to a trusted local artifact path; the matching JSON sidecar must be adjacent.

To reproduce training and chronological evaluation from the repository root,
activate the backend environment with the declared dependencies and run:

```powershell
python .\demand-forecasting\src\train_seven_day_model.py
```

The script uses a fixed random seed, samples training origins at seven-day
intervals with staggered product offsets, and holds out twenty weekly origins
starting 2011-07-17. On the available Online Retail II data (2009-12-15 through
2011-12-08; 4,984 StockCodes), the direct Random Forest scored MAE 4.409,
RMSE 29.308, and WAPE 114.907%. The last-value baseline scored MAE 4.574,
RMSE 32.245, and WAPE 119.198%; the existing next-day model applied
recursively scored MAE 4.664, RMSE 29.362, and WAPE 121.547%. For intermittent
products, the direct model's WAPE was 188.320% versus 138.078% for last value;
for more frequent products it was 102.051% versus 115.892%. These historical
holdout results do not establish current accuracy; the training data is old,
and current forecasts depend on recent, correctly mapped application movement
history.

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

## Backend tests

```powershell
pytest
```

PostgreSQL integration tests must use the process environment variable
`TEST_DATABASE_URL`, targeting exactly `smart_inventory_test_db`. The
`postgres_test_engine` fixture validates both the configured URL and the
connected database name. It does not fall back to `DATABASE_URL`, read the
application `.env`, create the database, or run migrations. Existing unit tests
continue to use in-memory SQLite and do not require this variable.
