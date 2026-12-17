# Backend Implementation Specification: Smart Inventory Management and Demand Forecasting System

## 1. Instructions to GitHub Copilot

Implement the backend for the Smart Inventory Management and Demand Forecasting System described below.

**This task is backend-only. Do not create, modify, delete, or reorganize frontend files.** The frontend is being developed separately by a teammate. Provide clear API contracts and OpenAPI documentation for frontend integration.

Before making changes:

1. Inspect the complete repository, existing `AGENTS.md` files, backend and frontend conventions, dependency files, database configuration, dataset files, model training and preprocessing code, saved model artifacts, and documentation.
2. Preserve existing work. Do not overwrite or reorganize unrelated code, frontend files, datasets, ML code, or model artifacts.
3. Verify the actual Random Forest artifact, its preprocessing, features, expected input and output, and product mapping before integrating it. Do not invent artifact paths, feature lists, SKU mappings, credentials, data, or model performance.
4. Compare repository findings with this specification. These confirmed decisions take precedence over conflicting older project documents. Preserve existing work where possible and report assumptions or unresolved implementation-specific details.
5. Implement in small, reviewable backend phases. Keep the backend runnable as it develops. At each phase, report what changed, how to run it, what verification was actually performed, and any unresolved issues.
6. Do not stop at mock endpoints or disconnected functionality. Do not claim tests or checks passed unless they were run.

Use a modular monolith that the student can explain and defend. Do not add microservices, cloud deployment, an ecommerce storefront, customer accounts, payments, shipping, purchase orders, external supplier integrations, multiple warehouses, or a frontend implementation.

## 2. Confirmed decisions and scope

### Technology and authentication

- Use Python and FastAPI.
- Use PostgreSQL with database name `smart_inventory-db`.
- Use SQLAlchemy ORM and Alembic migrations.
- Authenticate with JWTs. Login accepts a username or an email address.
- Hash passwords using a maintained password-hashing library.
- Enforce the Admin, Inventory Manager, and Employee roles on the server.

### Inventory and business functions

- Support products with a supplier association, managed categories, QR identification, purchase price, and selling price.
- Products do not have a brand field or a product creation-date field. Standard system timestamps may be used for audit and record history.
- Support five inventory operation types: receiving, issuing, sales, adjustments, and sales-order fulfillment movements.
- Record an immutable movement history. Correct mistakes through authorized compensating movements with a reason; do not edit or erase historical movements.
- Support internal multi-item sales orders with draft, confirmation, and cancellation lifecycle. Confirmation must check and deduct all line-item stock atomically and create corresponding movements.
- Define low stock as `quantity_on_hand <= minimum_stock_level`. Show low-stock information on the dashboard only. Do not create separate alert-delivery features or endpoints.
- Use one operational warehouse and integer stock quantities. Store timestamps in UTC.

### Demand forecasting

- Integrate the existing Random Forest model by loading its verified saved artifact into the FastAPI process.
- Generate a fixed seven-day forecast. Do not offer unsupported horizons.
- Verify the model artifact, preprocessing, features, product mapping, and prediction units against repository evidence before using the model.
- If the artifact or required compatible inputs are missing, report forecasting as unavailable. Do not fabricate predictions, substitute a different model, or claim unverified accuracy.
- Forecasting and restocking estimates are advisory. They must never alter stock or place orders.

### Explicit exclusions

Do not implement:

- Customer-facing ecommerce, product browsing, carts, checkout, payments, or shipping.
- Customer accounts or customer identity management.
- Purchase orders or automated purchasing.
- External supplier, POS, or online-store integrations.
- Multiple warehouses or stock transfers.
- Frontend screens, forms, components, navigation, CSS, or frontend project setup.

The sales-order feature is an internal staff workflow. It is not proof of payment or an online-store order.

## 3. Repository inspection and preservation

Before coding, report the existing repository layout and identify relevant existing backend, database, sales-history, dataset, model, and preprocessing assets. Determine the Python version and dependency-management conventions, and locate any existing API conventions.

Inspect artifacts and data rather than assuming filenames or formats. In particular:

- Identify the exact available Online Retail II data file/version, if present.
- Identify the actual Random Forest artifact, its provenance, metadata, feature schema, preprocessing pipeline, target units, and product key.
- Determine whether there is a reliable mapping from dataset product keys to application products.
- Check whether existing prices establish a currency. Do not infer or invent a currency.
- Preserve the teammate’s frontend. Do not modify any frontend file, even to make an API change; document API requirements for the teammate instead.

If required model files, data, product mappings, credentials, or project-specific values are unavailable, document the gap. Inventory functionality must remain usable if forecasting is unavailable.

## 4. Architecture and configuration

Use a modular monolith. API routes should validate requests, apply authentication and authorization dependencies, and delegate business logic to services. Services own business rules, transactions, and stock updates. ORM models define persistence; Pydantic schemas define API input and output.

Fit the existing repository layout. If there is no backend structure, a suitable starting point is:

```text
backend/
  app/
    main.py
    api/v1/          # routers and dependency wiring
    core/            # settings, security, permissions, errors, logging
    db/              # engine, session, base
    models/          # SQLAlchemy models
    schemas/         # request and response models
    services/        # inventory, orders, users, dashboard, forecasting
    ml/              # verified artifact loading and inference
  alembic/
  tests/
  scripts/           # safe bootstrap and seed utilities
  pyproject.toml or requirements files
.env.example
README.md
```

Expose versioned JSON REST endpoints under `/api/v1`. Keep model loading centralized and cached per application process. Do not train or retrain a model at API startup or during an ordinary API request.

Use environment-based typed configuration. Provide `.env.example` with placeholders only, such as:

```dotenv
APP_ENV=development
API_V1_PREFIX=/api/v1
DATABASE_URL=postgresql+psycopg://<user>:<password>@localhost:5432/smart_inventory-db
JWT_SECRET_KEY=replace-with-a-long-random-secret
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30
CORS_ORIGINS=http://localhost:3000,http://localhost:5173
MODEL_ARTIFACT_PATH=path-to-verified-artifact
```

The artifact path above is illustrative, not an assertion that a file exists. Discover the actual path, if any. Never commit real secrets or credentials. Reject placeholder secrets in production-like configuration. Restrict CORS to configured origins; do not use wildcard origins with credentials.

Use Alembic for schema changes. Do not use `create_all` as a substitute for migrations in normal startup.

## 5. Authentication, roles, and user lifecycle

### Authentication requirements

- Login accepts a single `login` value that can be either a username or email, plus a password.
- Normalize usernames and emails consistently and enforce case-insensitive uniqueness.
- Return the same generic authentication failure for an unknown account and an incorrect password.
- Hash passwords using Argon2id through a maintained library, unless an existing project convention requires another maintained secure algorithm.
- Issue a signed JWT access token with a short configurable lifetime (default 30 minutes), user subject, expiry, and only necessary claims. Do not include secrets or unnecessary personal data.
- Provide current-user and logout behavior. Document that JWT logout invalidates the client token; if server-side revocation is implemented, document its mechanism.
- No public user registration.
- Provide a safe documented way to bootstrap the first Admin. Never ship a hard-coded production password.
- Admins can create users, assign roles, activate/deactivate accounts, and initiate a controlled password reset. Do not claim email delivery unless a configured delivery system exists.
- Never return password hashes or existing passwords.
- Prevent deactivation or demotion of the final active Admin, including protection against changing the currently authenticated final Admin account.

### Role permissions

Every protected endpoint must enforce permissions on the server. Hiding a frontend control is not authorization.

| Capability                                                            | Admin | Inventory Manager |                                                                Employee |
| --------------------------------------------------------------------- | ----: | ----------------: | ----------------------------------------------------------------------: |
| View dashboard, products, stock, movements, categories, and suppliers |   Yes |               Yes |                                                                     Yes |
| Create and update products and managed categories                     |   Yes |               Yes |                                                                      No |
| Manage supplier reference records                                     |   Yes |               Yes |                                                                      No |
| Deactivate products, categories, and suppliers                        |   Yes |               Yes |                                                                      No |
| Receive, issue, and record customer returns                            |   Yes |               Yes |                                                                     Yes |
| Perform manual stock adjustments with a reason                         |   Yes |               Yes |                                                                      No |
| Create and edit draft internal sales orders                           |   Yes |               Yes |                                                                     Yes |
| Confirm draft internal sales orders                                   |   Yes |               Yes |                                                                      No |
| Cancel draft internal sales orders                                    |   Yes |               Yes |                                                            Own drafts |
| View seven-day forecasts and restock estimates                        |   Yes |               Yes |                                                                      No |
| Manage user accounts and roles                                        |   Yes |                No |                                                                      No |
| Change application-wide settings                                      |   Yes |                No |                                                                      No |
| Correct stock through compensating movements                          |   Yes |               Yes |                                                                      No |

Use explicit permission dependencies or equivalent centralized authorization. Return `401` for unauthenticated requests and `403` for authenticated users lacking permission.

## 6. Operational data model

Use integer IDs or UUIDs consistently. Add foreign keys, database constraints, and indexes for unique values and common filters. Preserve historical records by deactivating referenced master data rather than deleting it.

### Users

Include:

- `id`
- `username` (required, unique case-insensitively)
- `email` (required, normalized, unique case-insensitively)
- `full_name`
- `password_hash`
- `role` (`ADMIN`, `INVENTORY_MANAGER`, `EMPLOYEE`)
- `is_active`
- `created_at`, `updated_at` (system timestamps)

### Categories

Categories are managed application data. Include an ID, unique name, optional description, active status, and system timestamps. Category assignments are maintained by staff. Do not invent categories from the public dataset or imply that its products have ground-truth category labels.

### Suppliers

Supplier records are internal reference data only. Include an ID, name, optional contact/reference fields as justified by the project, active status, and system timestamps. Do not add external integration or purchasing workflows. Avoid collecting unnecessary personal data.

### Products

Include:

- `id`
- `sku` (required, unique case-insensitively after trimming; immutable after creation)
- `name` (required)
- `description` (optional)
- `category_id` (optional or required only if the existing project establishes that requirement)
- `supplier_id` (required if established by project decisions; otherwise nullable and report the choice)
- `purchase_price` and `selling_price` using an exact decimal representation suitable for prices; do not use floating-point storage
- `unit_label` (default `unit`)
- `quantity_on_hand` (nonnegative integer, authoritative backend value)
- `minimum_stock_level` (nonnegative integer)
- `is_active`
- `updated_at` (system timestamp)

Do not add brand or product creation date. Do not allow ordinary product create/update endpoints to set `quantity_on_hand`; stock changes only through inventory operations. Do not calculate or display currency totals unless the project establishes the currency. Store price values without inventing a currency and document that unresolved value.

### Inventory movements

Movements are append-only and include:

- `id`
- `product_id` (foreign key)
- `actor_user_id` (foreign key; preserve actor reference)
- `movement_type`: `IN`, `OUT`, `RETURN`, or `ADJUSTMENT` (legacy adjustment values remain readable)
- `quantity` (positive integer magnitude)
- `quantity_before` and `quantity_after` (nullable for legacy rows whose snapshots are unknown)
- `reason` (required for adjustments and compensating corrections)
- `reference` and `note` (optional, bounded length)
- `sales_order_id` (nullable restrictive foreign key where the movement fulfills an order)
- `created_at` (UTC system timestamp)

The signed `quantity_delta` is derived from before/after snapshots. Never invent
snapshots for existing movements. Sales-order fulfillment is recorded as `OUT`
and must have at most one movement per order/product.

The backend computes signed effect, before/after values, actor, and timestamp. Do not accept authoritative before/after values or actor identity from clients. Never edit or delete an existing movement through ordinary API operations.

### Sales orders and lines

An internal sales order contains an ID, human-readable unique order reference, status (`DRAFT`, `CONFIRMED`, `CANCELLED`), actor/creator reference, optional note, lifecycle timestamps and actor references, and system timestamps.

Each order line contains an ID, order ID, product ID, positive integer quantity, and a snapshot of the selling price at order creation/confirmation if price history is needed. Do not imply that a sale has been paid. Do not calculate currency totals without a known currency.

Only draft orders can be edited. A confirmed or cancelled order cannot be edited or confirmed again. Cancelling a draft has no stock effect. Do not cancel a confirmed order by erasing its effects; use a documented authorized compensating inventory workflow if reversal is required.

### Audit events

Record important administrative and lifecycle actions, including user creation/role/activation changes, product/category/supplier deactivation, stock adjustments/corrections, and sales-order confirmation/cancellation. Capture actor, action, target, timestamp, and safe relevant details. Do not store secrets or passwords. Audit events should not expose sensitive information through normal user APIs.

### Forecast runs (optional)

Persist forecast metadata only if useful. Suggested fields include product, horizon, model name/version, generated time, training-data window, status, and prediction data. Do not store raw customer data. Never return internal exception details to API clients.

## 7. Inventory operations and data integrity

All stock changes must execute in a database transaction that locks or conditionally updates the affected product rows. Concurrent requests must not oversell, produce negative stock, or create duplicate effects. Insert the movement and update the product quantity in the same transaction. If either action fails, neither should persist.

1. **Receiving and returns:** active product and positive integer quantity required. `after = before + quantity`; record `IN` or `RETURN`.
2. **Issuing:** active product and positive integer quantity required. `after = before - quantity`; reject if this would be negative and record `OUT`.
3. **Adjustment:** Admins and Inventory Managers increase or decrease by a positive quantity with a required reason. The server computes the resulting quantity, rejects negative stock, and records an `ADJUSTMENT` movement with before/after values.
4. **Sales-order fulfillment:** confirming a draft order checks all product lines and deducts all quantities atomically. Create one linked movement per order line. If any product is inactive, missing, or short of stock, roll back the entire confirmation with no stock changes or movements.

Use row locking where supported by PostgreSQL or a conditional update that prevents stale quantity writes. Keep transactions short. Prevent repeated order confirmation from deducting stock twice. Support an idempotency mechanism for stock mutation requests if appropriate; at minimum enforce state transitions and handle client retries safely.

Corrections to errors require a new compensating movement, an authorized actor, and a reason. Historical movement rows remain unchanged.

## 8. Product identification and managed master data

- Generate QR codes for products using a stable SKU or internal product lookup identifier. Do not encode credentials or private data.
- Provide an API lookup that resolves a scanned/manual SKU to product details.
- QR image generation may be included if straightforward; do not build camera scanning UI because this task is backend-only.
- Unknown or inactive products return clear, recoverable errors.
- Manage categories through authorized backend endpoints. Do not assign dataset-derived categories without explicit, reliable mapping.
- Manage suppliers as internal references only; no supplier API integration, purchase orders, or automated communication.

## 9. Dashboard and low-stock rule

Provide dashboard API data for the teammate’s frontend. At minimum, include:

- Count of active products.
- Total units on hand across active products.
- Count and list of active low-stock products.
- Ten most recent movements.
- Recent confirmed sales-order summary if supported.
- Seven-day forecast summary only for Admin and Inventory Manager, and only when the verified model and required data are available.
- Forecast unavailable/insufficient-data state where relevant.

A product is low stock exactly when:

```text
is_active = true AND quantity_on_hand <= minimum_stock_level
```

This is a derived dashboard condition. Do not create a notification service, external alert delivery, or separate `/alerts` feature. Any product filtering needed for dashboard integration should not become a separate alert product feature.

Dashboard values must come from persisted backend data, not hard-coded samples. Do not return monetary sums unless currency is known.

## 10. Internal sales-order lifecycle

Implement multi-item internal sales orders with these states:

- **Draft:** staff can create an order with multiple product lines and edit its lines. Creating or editing a draft does not change inventory.
- **Confirmed:** an authorized user confirms the order. The backend validates every line, verifies available stock, and deducts all line quantities in one transaction. Successful confirmation records the confirmer, timestamp, and one immutable movement per item.
- **Cancelled:** an authorized user cancels a draft. Record actor, timestamp, and reason if provided. No stock changes occur.

Rules:

- Reject empty orders, nonpositive quantities, duplicate lines unless the service deliberately consolidates them, inactive products, and invalid state transitions.
- A confirmation that cannot fulfill any line must fail as a whole. No partial deduction is allowed.
- Repeated confirmation must not apply stock effects again.
- Draft order cancellation has no stock effect. A confirmed order’s stock effect cannot be erased; use compensating movements under the correction rules.
- Employees may create, view, and edit their own draft orders and cancel their own drafts, but cannot confirm orders. Admins and Inventory Managers may view and manage all orders, confirm any draft, and cancel any draft. Apply this consistently in routes, services, tests, and documentation.
- Keep customer identity, payment, shipping, and storefront concepts out of this internal order model.

## 11. Random Forest integration and dataset boundaries

### Dataset versus operational data

The public Online Retail II dataset is historical transaction data for model development or a clearly labeled demonstration. It is not live operational inventory, a point-of-sale integration, or the application’s own sales history.

Inspect the exact available dataset version and columns before processing it. Do not fetch data at runtime. Do not import customer identifiers or other unnecessary customer data into the operational database. Do not invent mappings between dataset stock codes and application SKUs or categories.

If there is no trustworthy mapping, the forecast may operate only for explicitly identified demo products mapped through documented configuration or a deliberate import mapping. If such a mapping cannot be verified, report forecasting as unavailable for those application products.

### Artifact and preprocessing verification

Before inference is connected to an API, verify and document:

- The actual saved Random Forest artifact and its provenance.
- The artifact’s expected feature names, types, ordering, and preprocessing.
- Whether preprocessing is bundled in the artifact or must be applied separately.
- Product-key mapping and the forecast target units.
- The expected output shape and how seven daily predictions are obtained.
- Model version or available metadata.

Do not train a replacement model, substitute a baseline, fabricate features, or silently use different preprocessing to make an incompatible artifact appear to work. If required components are absent or incompatible, return a clear `FORECAST_UNAVAILABLE` result and keep inventory features operational.

Load a verified artifact in-process in FastAPI, once per process or on first authorized inference, with safe error handling. Do not execute training during startup or requests. Restrict forecast endpoints to Admin and Inventory Manager.

### Seven-day forecast behavior

- Support exactly a seven-day horizon.
- Return daily predicted demand for the next seven days, total expected demand, generation timestamp, model name/version where verified, data basis/window where known, and concise limitations.
- Prevent future data leakage. Do not claim an evaluation metric unless produced by the project’s actual evaluation pipeline.
- If a product lacks required history or has no verified mapping, return an explicit insufficient-data or unavailable result, not a fabricated number.
- Forecasts must not change on-hand stock or create inventory movements.

If a restock estimate is exposed, label it advisory and show the inputs and formula. With no confirmed lead time or service-level target, do not invent safety stock. A defensible default estimate is:

```text
recommended_quantity =
  max(0, ceil(sum(max(0, daily_forecast)) - quantity_on_hand))
```

Do not create a purchase order.

## 12. API contracts

Use JSON request and response bodies, except optional QR image output. Publish exact schemas through FastAPI OpenAPI. Use a consistent error envelope, for example:

```json
{
  "error": {
    "code": "INSUFFICIENT_STOCK",
    "message": "Not enough stock is available.",
    "details": { "available": 3 }
  }
}
```

Use appropriate status codes: `200` for successful reads/updates, `201` for creation, `204` only for a successful action with no response body, `400` for invalid state transitions, `401` for unauthenticated requests, `403` for insufficient permission, `404` for missing resources, `409` for conflicts such as insufficient stock or duplicate state changes, and `422` for schema validation errors.

At minimum, document and implement endpoints equivalent to:

### Authentication and users

- `POST /api/v1/auth/login` — `{ "login": "username-or-email", "password": "..." }`
- `POST /api/v1/auth/logout`
- `GET /api/v1/auth/me`
- `GET /api/v1/users` — Admin only, paginated
- `POST /api/v1/users` — Admin only
- `PATCH /api/v1/users/{id}` — Admin only, permitted profile/role/active changes
- `POST /api/v1/users/{id}/password-reset` — Admin only, safe reset workflow

### Products, categories, and suppliers

- `GET /api/v1/products?query=&active=&low_stock=&category_id=&supplier_id=&page=&page_size=`
- `POST /api/v1/products`
- `GET /api/v1/products/{id}`
- `PATCH /api/v1/products/{id}` — metadata only; no direct quantity or SKU changes
- `GET /api/v1/products/sku/{sku}`
- Optional `GET /api/v1/products/{id}/qr`
- CRUD/deactivation endpoints for managed categories and supplier reference records, guarded by role

### Inventory and movements

- `POST /api/v1/movements` — authenticated `IN` or `OUT`.
- `POST /api/v1/movements/returns` — authenticated customer return (`RETURN`).
- `POST /api/v1/movements/adjustments` — Admin/Inventory Manager only; direction, positive quantity, and required reason.
- `GET /api/v1/movements?product_id=&movement_type=&employee_id=&sales_order_id=&from=&to=&page=&page_size=`
- `GET /api/v1/movements/{movement_id}` and `GET /api/v1/products/{product_id}/movements`

Mutation responses should include movement ID/type, product, signed effect or magnitude, before/after quantities, timestamp, and actor/order reference as appropriate. Validate and bound page sizes, date ranges, and text lengths.

### Internal sales orders

- `GET /api/v1/sales-orders?status=&from=&to=&page=&page_size=`
- `POST /api/v1/sales-orders` — create a draft with lines
- `GET /api/v1/sales-orders/{id}`
- `PATCH /api/v1/sales-orders/{id}` — edit draft only
- `POST /api/v1/sales-orders/{id}/confirm` — transactional confirmation
- `POST /api/v1/sales-orders/{id}/cancel` — cancel draft

### Dashboard and forecasts

- `GET /api/v1/dashboard/summary` — dashboard values and low-stock list
- `GET /api/v1/forecasts/{product_id}?horizon_days=7` — Admin/Inventory Manager only; seven-day forecast or typed unavailable/insufficient-data response
- Optional `POST /api/v1/forecasts/run` — explicit inference refresh only; no training

### Health

- `GET /api/v1/health` — safe health check without disclosing secrets or configuration

Never return password hashes, token secrets, raw internal exceptions, or unnecessary customer data.

## 13. Security, privacy, and reliability

- Enforce authentication and role permissions for every protected endpoint and service operation.
- Validate all inputs server-side. Use ORM parameterization; do not build SQL from request strings.
- Normalize usernames, emails, and SKUs consistently and enforce database uniqueness constraints.
- Protect against repeated failed logins or apply reasonable throttling if straightforward.
- Keep JWT signing secrets in environment configuration; never log passwords, tokens, secrets, or sensitive environment values.
- Set CORS origins explicitly. If bearer tokens are used, document safe frontend handling and short token expiry. Do not store long-lived credentials in localStorage.
- Use safe structured logs and avoid exposing stack traces or internal exception details to clients.
- Keep operational customer data out of scope. Do not use Online Retail II customer IDs for forecasting.
- Use database transactions and concurrency-safe stock updates.
- Provide health checks without revealing database credentials or other secrets.
- Document local database creation, migrations, and safe reset/backup practices for development. Do not claim production backup guarantees.

## 14. Testing expectations

Create focused automated backend tests using an isolated test database/configuration. Do not point tests at the user’s development database. Use synthetic fixtures; the ordinary backend test suite must not require the full public dataset or model artifact.

Cover at minimum:

- Login by username and email, password hashing, inactive-user rejection, generic failure behavior, and role authorization.
- Protection against deactivating/demoting the final active Admin.
- Product validation, case-insensitive SKU uniqueness, and rejection of direct quantity changes.
- Category/supplier references and safe deactivation behavior.
- Receiving, issuing, sales, and adjustments update quantity and movement history correctly.
- Invalid zero, negative, or fractional quantities are rejected.
- Insufficient-stock operations leave both quantity and movement history unchanged.
- Concurrent/conflicting issues cannot make quantity negative.
- Low-stock equality boundary: exactly at minimum is low stock; above minimum is not.
- Movements are immutable and corrections create compensating records with reasons.
- Draft order creation/editing has no stock effect.
- Multi-item confirmation deducts all lines and writes movements atomically.
- A failing order line rolls back all stock changes and movement inserts.
- Repeated confirmation cannot deduct twice; invalid lifecycle transitions fail.
- Dashboard counts and low-stock data use the defined rule.
- QR lookup resolves valid SKU and handles unknown or inactive SKU safely.
- Forecast authorization and exact seven-day horizon behavior.
- Missing/incompatible artifact and mapping return unavailable results without affecting inventory.
- When a valid artifact exists, predictions follow verified preprocessing, are nonnegative for display, and do not mutate inventory.
- Alembic migration works against a clean test database.

Do not include frontend tests or modify frontend files as part of this backend task. Report only tests actually run and their results.

## 15. Implementation sequence

Keep the backend runnable after each phase and report findings before making changes where noted.

1. **Repository and artifact inspection:** report existing layout, conventions, PostgreSQL configuration, dataset/model findings, mappings, and conflicts. No edits in this phase.
2. **Backend foundation:** backend structure fitted to repository, typed settings, DB session, health endpoint, error handling, safe logs, CORS, OpenAPI.
3. **Schema and migrations:** users, products, categories, suppliers, inventory movements, sales orders and lines, audit events as needed; constraints, indexes, and initial Alembic migration.
4. **Authentication and authorization:** bootstrap Admin path, JWT issue/validation, username/email login, current-user/logout behavior, role enforcement, user lifecycle.
5. **Master data APIs:** products, managed categories, supplier references; protect against direct quantity edits and preserve history on deactivation.
6. **Inventory ledger:** receive, issue, sale, adjustment, corrections, atomic transactions, concurrency safeguards, movement history.
7. **Internal sales orders:** draft/edit/confirm/cancel lifecycle; all-or-nothing multi-item confirmation and linked movement history.
8. **QR and dashboard APIs:** product lookup/QR response, dashboard metrics and dashboard-only low-stock data, movement queries.
9. **Forecast integration:** validate actual Random Forest artifact and mapping; implement compatible cached in-process inference for seven days, or return an explicit unavailable state with inventory features unaffected.
10. **Handoff:** focused backend tests, migration/setup instructions, OpenAPI/API summary, assumptions, limitations, and actual run/verification results.

Do not modify frontend files during any phase. Provide the teammate with endpoint contracts and integration notes instead.

## 16. Setup and documentation deliverables

Provide documentation for:

- Creating/configuring PostgreSQL database `smart_inventory-db`.
- Installing backend dependencies and configuring `.env` from `.env.example`.
- Generating a secure JWT secret for local use.
- Applying Alembic migrations.
- Creating the first Admin safely.
- Starting the FastAPI backend and accessing its OpenAPI documentation.
- Running backend tests against an isolated test database.
- Roles and permissions.
- Product, category, supplier, inventory, adjustment, movement, sales-order, dashboard, QR, and forecast API contracts.
- Price/currency limitations if currency is not established.
- Dataset provenance and its separation from operational inventory and internal sales orders.
- Verified model artifact contract, preprocessing, product mapping, seven-day limit, and forecast limitations.
- Any missing artifacts, unresolved mappings, assumptions, or unsupported forecast cases.

Seed data, if provided, must be clearly identified as demo data. Do not silently mix generated demo products or public dataset rows with operational data.

## 17. Completion report

At each phase, report:

- What was implemented and which backend files changed.
- How to configure and run the backend.
- Verification performed and exact test results, only when actually run.
- Unresolved repository-specific details and limitations.
- The next smallest backend phase.

Do not mark a feature complete when it is only represented by a mock response, hard-coded data, or an unconnected endpoint. Keep the final report concise and make it clear how the teammate can integrate with the documented APIs.
