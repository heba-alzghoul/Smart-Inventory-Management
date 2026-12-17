# Backend Setup Specification

## Smart Inventory Management and Demand Forecasting System

**Purpose:** Give GitHub Copilot a complete, reviewable specification for implementing the backend of this graduation project. This is an internal inventory application for staff. It is not an online store.

## 1. Instructions for GitHub Copilot

Before changing files:

1. Inspect the complete repository, existing `AGENTS.md` instructions, dependency files, frontend/API conventions, database configuration, dataset files, model training code, saved model artifacts, and documentation. Treat project-synced files under `sources/` as read-only. Preserve existing work and conventions; do not replace or reorganize unrelated code.
2. Identify whether the repository already has a backend, database schema, sales history, trained model, preprocessing code, or artifact. Read and validate its input/output schema before integrating it. Never invent an artifact filename, feature list, product mapping, model accuracy, credentials, or source data.
3. Compare findings with this specification. This specification captures the user's final decisions. If repository evidence conflicts or an implementation-specific value is absent, preserve existing work where possible, choose the least surprising local-development default, and report the assumption. Ask only if a conflict makes safe implementation impossible.
4. Implement in small, runnable phases. Before each phase state its scope; after it report changed files, run/setup instructions, verification performed, assumptions, and remaining work. Do not claim checks that were not run. Do not stop at mock endpoints or disconnected features.
5. Use a modular monolith that a student can understand and defend. Do not add microservices, cloud deployment, an ecommerce storefront, customer accounts, payment processing, external supplier/POS integrations, multi-warehouse support, or automatic purchasing.

## 2. Confirmed product decisions

- Backend: Python 3 and FastAPI, modular architecture.
- Database: PostgreSQL database `smart_inventory-db`.
- Persistence: SQLAlchemy ORM and Alembic migrations.
- Authentication: JWT access tokens; login accepts email **or** username; passwords are securely hashed.
- Roles: Admin, Inventory Manager, Employee, with server-enforced permissions below.
- Products exclude **brand** and **creation date** as product fields. Standard system timestamps may still be used for audit/history.
- Categories are managed in the application. Online Retail II has `StockCode` and `Description` but no trustworthy category field. Do not claim its products have ground-truth categories. Seed only generic, clearly marked starter categories; category assignments for imported items must be explicitly mapped or left unassigned.
- Supplier management is included as internal reference data; no supplier integration or purchase-order workflow.
- Internal multi-item sales orders: draft, confirm, cancel. Confirmation checks and deducts stock transactionally, writes inventory movements and history. No customer-facing ecommerce or payment gateway.
- QR generation and scanning identify products; backend authorizes every operation.
- Low-stock condition is `quantity_on_hand <= minimum_stock_level`; surface it on the dashboard only. No email/SMS/push or separate alert delivery system.
- ML: Random Forest inference runs in-process in FastAPI by loading a saved `joblib` artifact. Forecast horizon is seven days.
- Copilot is expected to build the backend end-to-end, first inspecting the repository and reporting unresolved implementation-specific values.

## 3. Scope and system boundaries

Implement authentication/account administration, products, categories, suppliers, stock ledger, receiving, issuing, adjustments, internal sales orders, QR support, dashboard/report APIs, and seven-day forecasts. Forecast output and restock estimates are advisory and never mutate stock.

Do not implement frontend UI unless the repository already makes a small API contract change necessary. Do not create customer identities, carts, checkout, payments, shipping, online catalog endpoints, external notifications, or a supplier purchasing integration. A sales order is an internal staff record and is not proof of payment.

Use one operational warehouse. Store quantities as nonnegative integer units. Use UTC timestamps in storage. Currency is unresolved: persist prices as decimal values with a configured/documented currency code only if the existing project establishes one; otherwise avoid calculated monetary totals and report counts/units. Do not invent a currency.

## 4. Architecture and repository layout

Fit the existing repository. If no backend exists, use a clear layout such as:

```text
backend/
  app/
    main.py
    api/v1/                 # routers and dependency wiring
    core/                   # settings, security, RBAC, errors, logging
    db/                     # engine, session, base, migrations config
    models/                 # SQLAlchemy models
    schemas/                # Pydantic request/response models
    services/               # business rules and transactions
    repositories/            # optional query helpers, only if useful
    ml/                      # artifact loading, preprocessing contract, inference
  alembic/
  tests/
  scripts/                  # safe seed/bootstrap utilities
  pyproject.toml or requirements files
.env.example
```

Routes validate requests, require authentication/permissions, and call services. Services own business rules and transactions. ORM models represent persistence; Pydantic schemas control API input/output. Keep model loading centralized and lazy/singleton so it is loaded once per application process, not on every request. Do not train the model during API startup or in a request.

Expose versioned REST routes under `/api/v1`. Generate and maintain FastAPI OpenAPI documentation. Use dependency injection for DB sessions and current user. Avoid circular imports and giant route modules.

## 5. Configuration and environment

Read configuration from environment variables using typed settings. Supply a safe `.env.example` with placeholders only:

```dotenv
APP_ENV=development
API_V1_PREFIX=/api/v1
DATABASE_URL=postgresql+psycopg://<user>:<password>@localhost:5432/smart_inventory-db
JWT_SECRET_KEY=replace-with-a-long-random-secret
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30
PASSWORD_HASH_SCHEME=argon2
CORS_ORIGINS=http://localhost:3000,http://localhost:5173
MODEL_ARTIFACT_PATH=./artifacts/random_forest.joblib
MODEL_METADATA_PATH=./artifacts/model_metadata.json
```

The artifact paths above are examples, not assertions that these files exist. Discover and use actual repository paths; document unresolved paths and keep forecasts unavailable with a clear response until valid compatible artifacts are provided. Never commit secrets or real credentials. Restrict CORS to configured development frontend origins. Validate production-like settings on startup (for example, reject a placeholder JWT secret outside development).

## 6. Authentication, lifecycle, and authorization

### Authentication

- Normalize email to lowercase and trim whitespace. Normalize usernames consistently and enforce case-insensitive uniqueness for both.
- `POST /api/v1/auth/login` accepts `{ "login": "email-or-username", "password": "..." }`. Return the same generic failure for unknown account and wrong password.
- Hash passwords with Argon2id through a maintained library (bcrypt is acceptable only if existing project dependency/convention requires it). Never store or return plaintext passwords or hashes.
- Issue a signed JWT access token with subject user ID, role/version claims as appropriate, issued-at, expiry, and unique token ID where useful. Keep lifetime short (default 30 minutes). Do not place secrets or unnecessary personal data in claims. Protect signing key via environment.
- `POST /api/v1/auth/refresh` only if implementing a safe refresh-token strategy; store/revoke refresh tokens securely and avoid indefinite bearer tokens. Otherwise require login after access-token expiry.
- `POST /api/v1/auth/logout` documents stateless-token behavior; implement revocation if the app's chosen token storage supports it. Do not claim a stateless JWT is invalidated unless there is a revocation mechanism.
- `GET /api/v1/auth/me` returns safe current-user fields and role.
- No public registration. Bootstrap the first admin through an explicit one-time CLI/script that prompts for credentials or reads a secure interactive input; never seed a hard-coded production password.
- Apply basic login throttling/failed-attempt protection if practical and avoid logging credentials/tokens.

### User lifecycle

Admin can list, create, activate/deactivate, change role, and initiate password reset. New accounts should receive an admin-set temporary password or a generated one-time password shown once; require change at next login if that flow is implemented. Admin cannot retrieve an existing password. Prevent deactivating the current user if that would leave no active Admin. Prevent removal/demotion of the final active Admin. Prefer deactivation over deletion. Deactivated users cannot authenticate; their existing movements/orders retain actor references.

### Roles and explicit permissions

Enforce these on every backend endpoint and relevant service operation (UI hiding is not security):

| Capability | Admin | Inventory Manager | Employee |
|---|---:|---:|---:|
| Login and view own profile | Yes | Yes | Yes |
| View dashboard, products, categories, suppliers, inventory and movements | Yes | Yes | Yes |
| Create/edit/deactivate products and set minimum stock | Yes | Yes | No |
| Manage category records | Yes | Yes | No |
| Manage supplier records | Yes | Yes | No |
| Receive stock | Yes | Yes | Yes |
| Issue stock and create internal sales orders | Yes | Yes | Yes |
| Confirm any draft internal sales order | Yes | Yes | No |
| Cancel draft internal sales orders | Any draft | Any draft | Own drafts only |
| Perform stock adjustment with reason | Yes | Yes | No |
| View sales summaries and movement reports | Yes | Yes | Limited to operational views; deny sensitive aggregate reports unless required by existing project |
| View forecasts and stockout-risk estimates | Yes | Yes | No |
| Generate QR output / scan product identifiers | Yes | Yes | Yes |
| Create/manage users and assign roles | Yes | No | No |
| Change application-wide configuration | Yes | No | No |

Employees may create, view, and edit their own draft internal sales orders and cancel their own drafts. Employees cannot confirm any order. Admins and Inventory Managers may view and manage all orders, confirm any draft, and cancel any draft. Confirmation always revalidates stock and order state. Employees cannot edit product master data, adjust stock arbitrarily, or administer users.

## 7. Database entities and relationships

Use SQLAlchemy 2.x style and Alembic migrations. Use integer or UUID primary keys consistently with existing code. Add created/updated audit timestamps where useful; **do not add a product `creation_date` field**. System `created_at` timestamps on records are acceptable for audit/history. Add foreign keys, indexes, check constraints, and uniqueness at the database layer as well as request validation.

### `users`

- `id`, `username` (required, unique normalized), `email` (required, unique normalized), `full_name`, `password_hash`, `role` (`ADMIN`, `INVENTORY_MANAGER`, `EMPLOYEE`), `is_active`, `must_change_password` if supported, `created_at`, `updated_at`.
- Index role and active status if common filters require it.

### `categories`

- `id`, `name` (unique normalized), optional `description`, `is_active`, `created_at`, `updated_at`.
- Products may have nullable `category_id`. Do not force dataset categories from description heuristics without an explicit, documented mapping.
- Seed only a small generic set if useful, such as `Uncategorized`, `General Merchandise`, and `Other`; label these as starter categories, not dataset truth. Avoid silently assigning an imported product to a semantically inferred category.

### `suppliers`

- `id`, `name`, optional `contact_name`, `email`, `phone`, `address`, `notes`, `is_active`, `created_at`, `updated_at`.
- These are manually maintained references only. Use nullable `supplier_id` on products unless the project establishes a required supplier relationship. No supplier API integration or purchase-order module.

### `products`

- `id`, `sku` (required, trimmed, case-insensitively unique; immutable in initial version), `name` (required), optional `description`, nullable `category_id`, nullable `supplier_id`, optional `purchase_price` and `selling_price` as fixed-precision decimal if existing requirements need them, `unit_label` (default `unit`), `quantity_on_hand` (integer, nonnegative, initial value zero), `minimum_stock_level` (integer, nonnegative), `is_active`, `updated_at`.
- Do not include brand or a product creation-date field. Do not allow ordinary product update endpoints to set `quantity_on_hand`; stock changes only through inventory operations.
- Index SKU, name (appropriate search index if supported), category, supplier, active status. SKU uniqueness must be case-insensitive after normalization.

### `sales_orders`

- `id`, human-readable unique `order_number` generated safely, `status` (`DRAFT`, `CONFIRMED`, `CANCELLED`), optional internal reference/note, `created_by` FK, `confirmed_by` nullable FK, `created_at`, `updated_at`, `confirmed_at`, `cancelled_at`.
- No customer account/payment fields. Optional free-text `customer_reference` only if it is genuinely useful for an internal reference and does not imply customer-facing accounts.

### `sales_order_items`

- `id`, `sales_order_id` FK, `product_id` FK, positive integer `quantity`, unit selling-price snapshot only if price/currency are established. Unique `(sales_order_id, product_id)` or merge duplicate lines at service level.
- Preserve the confirmed order and its line items as history. Do not cascade-delete confirmed records.

### `inventory_movements`

- `id`, `product_id` FK, nullable legacy `user_id` FK (required for new operations), optional restrictive `sales_order_id` FK, `movement_type` (`IN`, `OUT`, `RETURN`, `ADJUSTMENT`; legacy `ADJUSTMENT_IN`/`ADJUSTMENT_OUT` remain readable), positive integer `quantity` magnitude, nullable legacy `quantity_before` and `quantity_after` snapshots, required adjustment reason stored in `notes`, optional reference/note, `created_at`. The signed quantity delta is derived from snapshots; do not infer snapshots for existing rows.
- Append-only through normal API. A correction is a new compensating adjustment with reason, never an edit/delete of old movement.
- Sales-order fulfillment is recorded as `OUT`, linked to the order and product. Enforce at most one movement per order/product on confirmation.

### `audit_events` (recommended)

- Record security- or lifecycle-relevant events such as user role/status changes, product/category/supplier deactivation, order cancellation, and adjustments: actor, action, entity type/id, timestamp, safe structured metadata. Do not store passwords, tokens, or unnecessary personal data.

### `forecast_runs` (optional persistence)

- Persist only if needed: `id`, optional `product_id`, horizon, model name/version, generated time, data window, safe predictions JSON/child daily rows, status. Do not store raw customer data. If results are computed on demand, do not add an unused table.

### Constraints and indexes

- Check nonnegative product quantity and minimum stock, positive item/movement quantities, valid order status, valid price ranges if prices used.
- Unique case-insensitive username/email/SKU/category name/order number.
- Index movement `(product_id, created_at)`, `(movement_type, created_at)`, actor/time; order `(status, created_at)` and item order/product; products `(is_active, quantity_on_hand, minimum_stock_level)` as appropriate; forecast product/date if persisted.
- Use restrictive foreign-key behavior or soft deactivation to preserve history. Alembic migrations must be reversible where practical.

## 8. Inventory rules and transaction safety

1. Only active products can receive new stock operations or order lines.
2. Quantities are positive integers. Reject zero, negative, decimal, NaN, and excessively large values.
3. Receive or customer return: `after = before + quantity`; create an `IN` or `RETURN` movement.
4. Issue: `after = before - quantity`; reject if result is negative and create an `OUT` movement.
5. Adjustment: increase or decrease by a positive quantity only for Admin/Inventory Manager; require a nonblank reason; record `ADJUSTMENT` and the resulting before/after values. Never edit stock directly.
6. Update product quantity and append ledger row inside the same DB transaction. Roll back both on any error.
7. Prevent overselling under concurrent requests using row locks (`SELECT ... FOR UPDATE` on PostgreSQL) or an atomic conditional update and check affected row count. A conflict returns a clear 409 response.
8. The server computes before/after/delta. Ignore or reject client-supplied stock totals.
9. Ledger records are immutable. Every movement records authenticated actor and UTC time.
10. Low stock means active product with `quantity_on_hand <= minimum_stock_level`, including zero. It is a derived dashboard value, not a notification queue.

## 9. Internal sales order workflow

- Create a draft with one or more distinct product lines and positive integer quantities. Draft creation does not reserve or deduct stock.
- Read/list drafts and history with pagination and role enforcement.
- Edit draft lines/notes only while status is `DRAFT`. Disallow edits after confirmation or cancellation.
- Confirm only a `DRAFT` order. In one transaction: lock affected products in stable ID order to avoid deadlocks; ensure every product is active and sufficient stock exists for all lines; deduct each line; create one `SALE` movement per line with before/after and order reference; update order status, confirmer, and timestamps. If any line fails, roll back the entire order and all movements.
- Repeating confirmation must be idempotent in effect: a non-draft order cannot deduct stock again. Return conflict with current state.
- Cancel a draft without stock effects. A confirmed sale must not be cancelled by deleting history or restoring stock silently. If reversal is required, authorized manager/admin performs an explicit compensating inventory adjustment with reason and the order remains historically confirmed. Document this decision.
- No payment state, payment gateway, checkout, customer portal, or ecommerce catalog.
- Keep order audit/history (creation, confirmation, cancellation) and return explicit status and timestamps.

## 10. Categories and Online Retail II dataset handling

Online Retail II does not contain true product-category labels. It provides product codes/descriptions and transaction information. Therefore:

- Category CRUD is normal application master data managed by authorized users.
- Do not claim categories are supplied by the dataset. Do not automatically infer/assign categories from product descriptions unless an explicit mapping file and its provenance are found in the repository.
- Imported product records must preserve the source `StockCode` as an explicit mapped SKU only when a deliberate import mapping is configured. Mark imported/demo products as such in import metadata or documentation.
- Exclude cancellations/returns from demand quantity unless repository training logic has a deliberate, documented alternative. Do not infer current inventory from historic sales.
- Avoid storing or using dataset customer identifiers for forecasting.

## 11. QR generation and scanning support

- Encode only stable SKU or a safe internal product lookup URL; never encode credentials, private user data, or mutable stock values.
- Provide an authenticated product QR endpoint (for example PNG/SVG) and a product lookup by SKU endpoint. QR creation does not grant permission to view or change data.
- Scanning is normally a frontend camera operation. Backend receives decoded SKU/product lookup and applies normal role checks to any requested action. Manual SKU search must remain possible.
- Unknown/inactive products return recoverable 404/409 errors; avoid leaking unnecessary internal details.
- Do not claim hardware-scanner integration.

## 12. Random Forest forecasting contract

### Artifact-first implementation

Inspect the repository for the existing training pipeline, serialized artifact, metadata, and feature schema before writing integration code. Establish the actual artifact format and required inputs by inspecting the training code and metadata. Do not guess joblib filenames, expected feature columns, encoders, category maps, date columns, or target units.

If the artifact or its schema is absent/incompatible:

- Implement the forecast service interface and typed `FORECAST_UNAVAILABLE`/`INSUFFICIENT_DATA` responses.
- Keep inventory/auth APIs functional.
- Document exactly which artifact, metadata, training command, or schema is missing. Do not create a fake model artifact or silently substitute a different model. A training pipeline can be added only when it can be based on confirmed dataset/schema evidence and is clearly documented.

If a valid artifact exists:

- Load the joblib artifact safely from configured local path once at application startup/lifespan or on first forecast request with explicit cached state. Missing/failed load must not prevent non-forecast API startup.
- Verify required model metadata and feature schema; fail forecast requests with a safe unavailable error if validation fails. Do not expose internal stack traces or file paths.
- Build inference features through the same preprocessing implementation/version used at training. Avoid train/serve skew. If model pipeline includes preprocessing, use the full saved sklearn pipeline. Otherwise reuse shared deterministic preprocessing code and validate exact column order/dtypes.
- Input should use permitted historical demand data keyed to application product/SKU mapping, dates, and quantities. Do not assume a dataset StockCode is the same as an application SKU without explicit mapping.
- Return exactly seven daily nonnegative demand predictions, dates, total expected demand, generation timestamp, model name/version, source data window, and a concise limitation note. Maintain model's expected target units and do not overstate precision.
- No training/retraining on API requests. Forecasting never changes stock.
- Load model files only from trusted project-controlled paths; joblib deserialization can execute code and must not accept user-supplied artifact paths/uploads.

### Horizon and stockout risk

Default and required project horizon: seven consecutive days from the next forecast date. Do not expose arbitrary horizons unless the model is proven to support them and the user explicitly approves that extension.

Estimate stockout risk from current stock versus cumulative forecast. If lead time is unknown, use a seven-day risk window and label it as a heuristic. Restock suggestion may be `max(0, ceil(sum(daily_forecast) + safety_stock - quantity_on_hand))`; default safety stock is zero because lead time/service level are not established. Label as estimate only; never create orders automatically.

## 13. API inventory

All routes under `/api/v1`. Use consistent pagination (`page >= 1`, bounded `page_size`, e.g. max 100), input validation, typed OpenAPI schemas, and a consistent error body:

```json
{"error":{"code":"INSUFFICIENT_STOCK","message":"Not enough stock is available.","details":{"available":3}}}
```

### Health/auth/users

- `GET /health` — health status without secrets; optionally DB readiness separately.
- `POST /auth/login` — `{login,password}`; JWT response and safe user summary.
- `POST /auth/logout` — documented logout/revocation behavior.
- `GET /auth/me` — current safe user profile.
- `GET /users` — Admin only, paginated.
- `POST /users` — Admin creates account/role.
- `PATCH /users/{user_id}` — Admin updates name/role/active state with final-admin safeguards.
- `POST /users/{user_id}/password-reset` — Admin starts reset; never returns existing credential.

### Products/categories/suppliers

- `GET /products` — query by SKU/name, category, supplier, active, low-stock; paginated.
- `POST /products` — create metadata; stock begins at zero.
- `GET /products/{product_id}` — detail with current stock and references.
- `PATCH /products/{product_id}` — metadata/minimum threshold/active; no SKU or quantity mutation.
- `GET /products/sku/{sku}` — authenticated scanner/manual lookup.
- `GET /products/{product_id}/qr` — authenticated QR image.
- `GET, POST /categories`; `GET, PATCH /categories/{id}` — manager/admin management; employees read-only.
- `GET, POST /suppliers`; `GET, PATCH /suppliers/{id}` — manager/admin management; employees read-only.
- Do not hard delete referenced products/categories/suppliers; use deactivation or safe reassignment.

### Inventory, orders, ledger, dashboard

- `POST /api/v1/movements` — authenticated `IN` or `OUT` with product ID and positive quantity.
- `POST /api/v1/movements/returns` — authenticated employee, product ID, positive quantity, optional reason.
- `POST /api/v1/movements/adjustments` — Admin/Inventory Manager only; direction (`INCREASE` or `DECREASE`), positive quantity, and required reason.
- `GET /api/v1/movements/{movement_id}` and `GET /api/v1/products/{product_id}/movements` — authenticated audit detail and product history.
- `POST /sales-orders` — create draft with item lines.
- `GET /sales-orders` — paginated with status/date filters.
- `GET /sales-orders/{id}` — order and line details/history.
- `PATCH /sales-orders/{id}` — draft-only edits.
- `POST /sales-orders/{id}/confirm` — transactional confirmation and stock deduction.
- `POST /sales-orders/{id}/cancel` — draft cancellation only.
- `GET /movements` — filters for product/SKU/type/actor/date/order and pagination.
- `GET /dashboard/summary` — active product count, total units on hand, low-stock count/list, 10 recent movements, sales summary where meaningful, top sellers, seven-day forecasts/stockout risk only for authorized roles. Forecast section may be marked unavailable if artifact absent.
- Low-stock list is exposed only as part of dashboard endpoint (and product query filter if required for dashboard); do not add notification delivery endpoints.

### Forecasts/reports

- `GET /forecasts/{product_id}?horizon_days=7` — Manager/Admin only; returns seven-day forecast or typed insufficient/unavailable result.
- `POST /forecasts/run` — optional explicit refresh, manager/admin only; performs inference, not training.
- `GET /reports/sales-summary?from=&to=` — role guarded; quantities and order counts, monetary totals only when currency is known.
- `GET /reports/top-sellers?from=&to=&limit=` — rank by confirmed sold quantity, exclude drafts/cancelled.
- `GET /reports/stockout-risk` — Manager/Admin only; derived from current stock and available forecast; report unavailable entries explicitly.

Use status codes consistently: 200 read/update, 201 create, 204 only for a real no-body action, 400 invalid transition, 401 unauthenticated, 403 insufficient permission, 404 missing, 409 uniqueness/state/stock conflict, 422 request schema errors. Never return `password_hash`, token secrets, or raw internal exception detail.

## 14. Validation, errors, and security

- Pydantic schemas validate and normalize inputs; DB constraints remain authoritative.
- Use parameterized ORM queries. Do not build SQL from request strings.
- Protect against brute-force login, overlarge pages/date ranges, excessively long text fields, and malformed IDs.
- Add CSRF protection if tokens are placed in cookies. If bearer token is returned, document frontend storage guidance and use HTTPS in deployment; do not store long-lived credentials in localStorage.
- Configure allowed origins explicitly; no wildcard origins with credentials.
- Use safe structured logs with request/correlation IDs. Never log passwords, bearer tokens, JWT secrets, or dataset customer IDs.
- Return generic authentication failures and safe business errors. Log internal exceptions server-side without exposing traceback to clients.
- Add optional idempotency key handling for order confirmation/stock mutation if needed; at minimum ensure state checks prevent duplicate confirmation.
- Keep DB transactions short and use rollback on failures.
- Add `GET /api/v1/health` and a readiness check that does not disclose configuration.

## 15. Testing and verification expectations

Create focused automated tests using an isolated test database/configuration; do not point tests at the user's development database. Verify at least:

- Login with email and username, password hashing, inactive-user rejection, token expiry/current user, generic failure, role enforcement.
- User lifecycle final-active-admin protection.
- Product validation, case-insensitive SKU uniqueness, no direct quantity edit, category/supplier references.
- Receive, issue, and adjustment before/after values; failure rolls back both quantity and ledger.
- Insufficient stock and concurrent issue cannot produce negative quantity.
- Low-stock boundary includes equality to minimum and excludes above-threshold.
- Draft order does not change stock; confirmation deducts all lines and creates ledger rows atomically; one failing line rolls back all; repeated confirmation does not double deduct; cancellation of draft has no stock effect.
- Movement filters/history are append-only and actor/order links persist.
- Dashboard counts and sales summaries exclude drafts/cancelled orders.
- QR SKU lookup and unknown/inactive SKU handling.
- Forecast artifact missing/incompatible response; when valid artifact exists, preprocessing/schema consistency, exactly seven daily predictions, nonnegative result, role enforcement, no inventory mutation.
- Alembic upgrade on a clean test DB and migration downgrade where supported.

Use synthetic fixtures for ordinary tests; tests must not require the full Online Retail II dataset. Do not run tests unless requested by the user or the implementation task explicitly asks for verification; when implementing, report accurately what was run.

## 16. Local setup, migrations, seed data, and documentation

Provide:

- Dependency manifest with pinned/compatible direct dependencies.
- `.env.example` only; no real secrets.
- Instructions to create PostgreSQL database `smart_inventory-db`, configure `DATABASE_URL`, install dependencies, apply `alembic upgrade head`, and run FastAPI locally.
- Alembic configuration wired to application settings and model metadata; do not use `create_all` as a replacement for migrations in normal startup.
- Safe bootstrap-admin instructions; no hard-coded password.
- Optional seed script for demo categories/products/users that clearly labels demo data and never silently mixes it with imported dataset records.
- README section describing endpoints/docs, auth flow, role matrix, migrations, environment variables, dataset limitations/mapping, model artifact contract, seven-day forecast limits, and known unresolved values.
- CORS origins and local run instructions aligned with actual frontend port found in repository.
- Logging configuration and safe error examples.

## 17. Copilot implementation sequence

1. **Repository and artifact inspection:** report existing layout, stack, dataset/model findings, and conflicts. No changes in this phase.
2. **Foundation:** backend skeleton, settings, DB engine/session, health, error handling, logging, OpenAPI, CORS.
3. **Schema and migrations:** users, categories, suppliers, products, orders/items, inventory movements, audit events as needed; constraints/indexes and initial migration.
4. **Authentication and RBAC:** bootstrap path, JWT, hashing, login/me/logout behavior, user lifecycle, permission dependencies.
5. **Master data:** product/category/supplier CRUD with safe deactivation and no direct stock editing.
6. **Inventory ledger:** receiving, issuing, adjustments, atomic transactions/concurrency safeguards, movement history.
7. **Internal sales orders:** draft/edit/confirm/cancel lifecycle; multi-line all-or-nothing confirmation and movement history.
8. **QR and dashboard/report APIs:** lookup and QR output; dashboard-only low stock; movement/sales/top-seller/stockout reports.
9. **Forecast integration:** inspect and validate actual artifact/schema first; implement in-process cached joblib loading and consistent preprocessing; otherwise expose explicit unavailable state and report missing inputs.
10. **Handoff:** focused tests/verification, migration/setup docs, endpoint summaries, assumptions, limitations, and run instructions.

At each stage preserve a working backend and existing user changes. Conclude with a concise implementation report listing changed files, commands actually run, results, unresolved repository-specific values, and how to run the backend.

## 18. Unresolved implementation-specific values to discover, not invent

- Existing repository layout, Python version, package manager, and frontend origin/port.
- PostgreSQL host/user/password and whether the database already exists (use local environment configuration; do not include secrets in this file).
- Actual dataset path/version and explicit StockCode-to-application-SKU/product mapping.
- Saved Random Forest artifact path, its trust/provenance, metadata/version, required feature schema, target units, and training preprocessing.
- Whether product prices are needed and, if so, the project's currency.
- Password reset delivery mechanism. Until configured, use a safe admin-controlled local reset workflow; do not pretend email is sent.
- Any exact seed categories. Starter categories are placeholders and must not be misrepresented as dataset classifications.
