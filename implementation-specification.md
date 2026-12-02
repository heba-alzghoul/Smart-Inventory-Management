# Implementation Specification: Smart Inventory Management and Demand Forecasting System

## 1. Instructions to the coding agent

Build a working, explainable graduation project for a solo computer science student with an approximately three-month schedule. Implement it in small, reviewable phases. Before each phase, summarize the files and behavior to be added; after each phase, explain how to run and manually verify it. Do not generate the whole application in one step.

Keep the design simple enough for the student to understand, present, and defend. Do not add microservices, cloud deployment, payment processing, an ecommerce storefront, supplier integrations, barcode hardware integrations, or sophisticated forecasting infrastructure unless explicitly requested. Do not use Firebase. Use a conventional React JavaScript frontend, Python backend, and relational database. Keep secrets in environment variables and provide a safe example configuration.

If an existing repository is provided, inspect it first and preserve its conventions. Otherwise create a clear monorepo layout. Do not invent credentials, external services, or project-specific facts. Treat decisions marked **Confirm** as open questions; for local development, use the stated conservative default and document it.

## 2. Product summary and scope

Create a browser-based warehouse inventory application for an online store. Staff manage products and stock movements (receiving, issuing, and sales), identify products using QR codes, monitor low stock, and review demand forecasts and restocking suggestions. It is an internal warehouse tool, not a customer-facing shopping site.

### Goals

- Maintain a reliable current quantity for each product.
- Record who changed stock, when, why, and by how much.
- Help staff find products and record receiving/issuing operations quickly.
- Make low-stock items visible and provide a dashboard for routine monitoring.
- Demonstrate a small genuine ML/statistical demand-forecasting component using the public Online Retail dataset, with transparent limitations.
- Give a manager a forecast-based restocking estimate that can be reviewed before any purchase decision.

### In scope

- Login and role-based permissions for Admin, Inventory Manager, and Warehouse Employee.
- Product catalog and QR code generation/scanning.
- Stock receiving, issuing, and sales records with an auditable movement history.
- Low-stock thresholds and alerts in the application.
- Dashboard, basic filters/search, inventory and movement views.
- Importing and preparing the public Online Retail dataset for model development/demo.
- seven-day Random Forest forecasting and restocking recommendations for eligible products.

### Out of scope

- Customer accounts, product browsing, checkout, payments, shipping, or an ecommerce storefront.
- Live synchronization with an online store, POS, supplier, or external warehouse system.
- Purchase orders, advanced supplier management, supplier integrations or communications, multiple warehouses, stock transfers, returns workflows, or financial accounting. Basic internal supplier reference records and product associations are in scope as specified below.
- Email/SMS/push alerts, unless confirmed later. Initial alerts are in-app only.
- Cloud hosting, production SSO, multi-tenant support, or hardware-specific scanner integration.

## 3. Confirmed decisions and precedence

The decisions in `backend-setup.md` are authoritative and are not open questions. This document supplies implementation detail and must remain consistent with it. Inspect the actual repository and preserve existing frontend, dataset, ML training code, preprocessing, model artifacts, and conventions. Do not overwrite or reorganize unrelated work. If repository evidence conflicts with a confirmed decision, report the conflict before making an irreversible choice.

- Use PostgreSQL database `smart_inventory_db`, SQLAlchemy 2.x, and Alembic migrations. SQLite is not the project default.
- Login accepts email or username. Roles are Admin, Inventory Manager, and Employee.
- Product master data excludes brand and product creation date; audit timestamps on records are allowed. `minimum_stock_level` is the canonical threshold field.
- Categories are application-managed because Online Retail II provides no trusted category labels. Suppliers are limited to basic internal reference records associated with products, with minimal create/view/update/deactivate functionality; no advanced supplier management, integrations, purchasing, or communications.
- Sales are internal multi-item orders with draft, confirm, and cancel states. Only Admin and Inventory Manager can confirm or cancel; Employees cannot. Confirmation snapshots each line's selling price and deducts stock atomically; no ecommerce or payments.
- Low-stock items appear on the dashboard only. The condition is active product quantity less than or equal to its minimum stock level.
- Forecasts use the existing Random Forest in-process in FastAPI and return exactly seven daily predictions. Do not substitute a baseline or other model for this confirmed model. If its trusted artifact, schema, preprocessing, data, or SKU mapping is missing or incompatible, report forecast unavailable/insufficient data while inventory features remain usable.
- Preserve the existing frontend. Do not implement or scaffold frontend UI; make only necessary API contract changes and coordinate them with existing conventions.

## 4. Technology and architecture

- **Frontend:** Existing React application; preserve its files and conventions. Backend work only, except necessary API contract coordination.
- **Backend:** Python 3, FastAPI, Pydantic, SQLAlchemy 2.x; versioned REST API under `/api/v1`.
- **Database:** PostgreSQL `smart_inventory_db`, configured by environment. Use Alembic migrations; do not make SQLite the default.
- **ML:** Load the existing trained Random Forest `joblib` artifact in-process. Reuse its exact training preprocessing/feature schema. Do not train or substitute a model on API requests.
- **QR:** Encode stable SKU or safe product lookup URL; retain manual SKU lookup.
- **Run:** Follow the repository package manager, frontend port, and existing setup. Document environment and migrations without exposing secrets.

Suggested layout (adapt to existing repository; do not reorganize it):

```text
project/
  frontend/                 # React application
  backend/
    app/
      api/                  # routes and dependencies
      models/               # ORM models
      schemas/              # request/response validation
      services/             # inventory, alert, forecast logic
      ml/                   # data preparation, training, prediction
      core/                 # settings, authentication, permissions
    tests/
  data/                     # documented local dataset location; do not commit licensed/private data
  README.md
  .env.example
```

Use a modular monolith. API routes validate and delegate to services; services own business rules; ORM models represent persistence. Forecasting code must not directly mutate inventory. The frontend must not decide authoritative stock quantities.

## 5. Roles and permissions

Implement three roles with server-side authorization on every protected endpoint. Hiding a button is not authorization.

| Capability | Admin | Inventory Manager | Warehouse Employee |
|---|---:|---:|---:|
| View dashboard, products, stock, movements, alerts | Yes | Yes | Yes |
| Create/update products and set reorder threshold | Yes | Yes | No |
| Deactivate products | Yes | Yes | No |
| Receive stock | Yes | Yes | Yes |
| Record issue or sale | Yes | Yes | Yes |
| View demand forecasts/recommendations | Yes | Yes | No |
| Create and edit draft internal sales orders | Yes | Yes | Yes |
| Confirm or cancel internal sales orders | Yes | Yes | No |
| View basic supplier reference records | Yes | Yes | Yes |
| Create, update, or deactivate suppliers | Yes | Yes | No |
| Manage user accounts and roles | Yes | No | No |
| Change application-wide settings | Yes | No | No |

Do not permit deletion of users or products that have movement history; deactivate them instead. Admin user creation can be seeded for local development. Provide a documented way to create the first admin; do not ship a hard-coded production password.

## 6. Functional requirements and screens

### 6.1 Authentication

- Login with username or email and password.
- Hash passwords using a standard password-hashing algorithm (Argon2 or bcrypt via a maintained library); never store plaintext passwords.
- Authenticate with short-lived JWT access tokens and document their configured expiry. Client-side logout discards the token, but a copied or stolen token remains usable until expiry. Do not add server-side token revocation unless a suitable mechanism already exists in the repository.
- Show clear unauthorized/expired-session behavior.
- No public user registration.

### 6.2 Dashboard (`/dashboard`)

Show, at minimum:

- Number of active products.
- Products at or below reorder threshold.
- Total units on hand (sum across active products).
- Recent stock movements (latest 10).
- Low-stock product list with SKU, name, quantity, and threshold.
- Forecast summary only for users permitted to see forecasts; show the forecast horizon and the date it was generated.

Dashboard values must come from API data, not frontend sample constants. Loading, empty, and error states are required.

### 6.3 Products (`/products`, `/products/new`, `/products/:id`)

- Search by SKU or product name; filter active/inactive and low-stock.
- Product fields: SKU, name, optional description/category, unit label (default `unit`), current quantity (read-only derived value), reorder threshold, active status, created/updated timestamps.
- Create and edit product metadata. SKU is unique and immutable after creation in the first version.
- Product detail shows current quantity, threshold, QR code, and paginated movement history.
- Allow printing/downloading a QR label as a simple browser-friendly image/PDF only if straightforward; QR display is required, print layout is optional.
- Deactivation blocks new movement entry but retains historical records.

### 6.4 Stock receiving (`/inventory/receive`)

- Select product by search or QR scan.
- Enter a positive integer quantity and optional reference/note.
- Submit creates a `RECEIVE` movement and increases available stock in one database transaction.
- Show success with product, quantity, resulting stock, and movement reference.

### 6.5 Stock issuing and sales (`/inventory/issue`)

- Select product by search or QR scan.
- Enter a positive integer quantity, movement type (`ISSUE` or `SALE`), and optional reference/note.
- Submit creates the movement and decreases stock atomically.
- Reject if quantity exceeds current available stock. Do not silently clamp or permit negative stock.
- A manual sale is a warehouse record only; it does not imply payment/order integration.

### 6.6 Movements (`/movements`)

- Paginated, newest-first ledger with product, SKU, movement type, signed quantity, before/after quantities, timestamp, actor, and note/reference.
- Filters: product/SKU, type, user, date range.
- Movement records are immutable through ordinary UI/API; correcting an error requires a new compensating movement with a reason, performed by an authorized manager/admin. If this correction workflow is too large for the timeline, omit editing and document correction through a new reverse movement.

### 6.7 Low stock

Show low-stock products on the dashboard only. Do not add a separate alerts page or endpoint. A product is low stock when active and `quantity_on_hand <= minimum_stock_level`.

### 6.8 Forecasts (`/forecasts`)

- Restrict to Admin and Inventory Manager.
- Use a fixed seven-day horizon only. Return results from the existing in-process Random Forest using its verified artifact and exact training preprocessing. If required data or artifacts are missing/incompatible, report forecast unavailable or insufficient data; do not substitute a different model or fabricate results.
- Show seven daily predictions, expected total, generated timestamp, model/version and data window, plus limitations. Any restock estimate is advisory and never changes stock.

### 6.9 User administration (`/users`, Admin only)

- List users, create users, assign role, activate/deactivate, and reset a password through an admin-controlled flow.
- Do not expose password hashes or existing passwords.
- Protect against deactivating the currently logged-in final active admin.

### 6.10 Suppliers

- Maintain basic internal supplier reference records and associate products with a supplier where applicable.
- Support only minimal create, view, update, and deactivate operations. Admin and Inventory Manager may create, update, or deactivate records; Employees may view them.
- Do not add advanced supplier management, external integrations, purchasing workflows, or supplier communications. Avoid collecting unnecessary contact or personal data.

### 6.11 Internal sales orders

- Support multi-item orders with draft, confirmed, and cancelled states. Staff may create and edit draft orders; Employees cannot confirm or cancel orders.
- Only Admin and Inventory Manager may confirm or cancel a draft order. Confirmation validates every line, captures a mandatory snapshot of each product's selling price on its order line, deducts all stock, and writes linked movements atomically.
- Later changes to a product's selling price must not change the stored price snapshot on a confirmed order. Cancellation is limited to draft orders and has no stock effect; do not erase a confirmed order's stock effects.
- An internal order is not proof of payment. Do not calculate currency totals unless the project establishes the currency.

## 7. Data model

Use integer IDs (or UUIDs consistently) and UTC timestamps. Add database constraints and indexes for unique SKU, email, foreign keys, and common filters. Use soft deactivation where history must remain.

### `users`

- `id`
- `email` (unique, normalized lowercase)
- `full_name`
- `password_hash`
- `role` (`ADMIN`, `MANAGER`, `EMPLOYEE`)
- `is_active`
- `created_at`, `updated_at`

### `products`

- `id`
- `sku` (unique, required, immutable after creation)
- 
ame` (required)
- `description` (nullable)
- `category` (nullable; free text is sufficient)
- `unit_label` (default `unit`)
- `quantity_on_hand` (integer, nonnegative)
- `reorder_threshold` (integer, nonnegative)
- `supplier_id` (nullable FK to an internal supplier reference, where applicable)
- `purchase_price`, `selling_price` (exact decimal representation; do not use floating-point storage)
- `is_active`
- `created_at`, `updated_at`

### `suppliers`

- `id`
- `name` (required)
- Minimal optional contact/reference fields only, if needed
- `is_active`
- `created_at`, `updated_at`

Supplier data is limited to internal reference records and product associations. Provide minimal create/view/update/deactivate operations only; exclude advanced supplier management, integrations, purchasing, and communications.

### `sales_orders` and `sales_order_lines`

- An order stores its reference, status (`DRAFT`, `CONFIRMED`, `CANCELLED`), creator, lifecycle timestamps/actors, and optional note.
- Each line stores its product, positive quantity, and a mandatory exact-decimal snapshot of the product selling price when the order is confirmed. This snapshot remains unchanged if the product price changes later.
- Only Admin and Inventory Manager may confirm or cancel; Employees may create/edit drafts but cannot confirm or cancel.
- Do not imply payment or calculate currency totals unless the currency is established.

### `inventory_movements`

- `id`
- `product_id` (FK)
- `user_id` (FK; retain actor reference)
- `movement_type` (`RECEIVE`, `ISSUE`, `SALE`, optionally `ADJUSTMENT` only if explicitly supported)
- `quantity` (positive integer magnitude)
- `quantity_before` (nonnegative integer)
- `quantity_after` (nonnegative integer)
- `reference` (nullable short external/manual reference)
- 
ote` (nullable)
- `created_at`

Movement rows are append-only. The product quantity is updated in the same transaction as movement insertion. Add concurrency-safe update/locking or conditional update so two simultaneous issues cannot oversell.

### `forecast_runs` (persist runs only if useful)

- `id`
- `product_id` (FK)
- `horizon_days`
- `model_name`, `model_version`
- `generated_at`
- `training_data_start`, `training_data_end`
- `predictions_json` or normalized daily forecast rows
- `metrics_json` (nullable)
- `status`, `error_message` (avoid returning internal error details to users)

Do not store raw dataset rows in the operational products table. The public dataset can be processed from a local file or imported into separate sales-history tables if a repeatable in-app demo requires it.

### Optional `sales_history` table

Only add if required to make forecasting reproducible without re-reading the source file on every request. Fields: `id`, `product_sku` or nullable `product_id`, `sale_date`, `quantity_sold` (positive units), `source` (`PUBLIC_DATASET` or `MANUAL`), `source_reference` (nullable). Document SKU mapping and exclusions. Avoid importing customer identifiers or personally identifying dataset fields; forecasting needs dates, product key, and quantities only.

## 8. Business rules

1. All stock operations require an active product and positive integer quantity.
2. Receiving: `after = before + quantity`.
3. Issue/sale: `after = before - quantity`; reject if `after < 0`.
4. Persist movement and update product quantity in one transaction. On any failure, persist neither change.
5. Only the backend computes before/after values. Client-supplied quantities-on-hand are ignored/rejected.
6. Reorder threshold is a nonnegative integer. Low stock means `on_hand <= threshold`, including zero.
7. SKU uniqueness is case-insensitive after trimming and normalization. Do not silently change user-provided SKU.
8. Movement history is append-only. Product deactivation must not erase movements.
9. Use pagination with a bounded maximum page size. Validate and cap date ranges and query parameters.
10. Every movement records the authenticated actor and UTC creation time.
11. QR encodes SKU or a stable internal product route; it contains no credentials or private data. A missing/unknown SKU produces a recoverable error and manual search option.
12. For demo seeds, clearly identify generated data; never mix it silently with imported historical sales.
13. Internal sales-order confirmation and cancellation are restricted to Admin and Inventory Manager; Employees cannot perform either action.
14. Each confirmed sales-order line retains a mandatory selling-price snapshot taken at confirmation, independent of later product price changes.
15. Supplier functionality is limited to basic internal reference records, product associations, and minimal create/view/update/deactivate operations; no advanced management, integrations, purchasing, or communications.

## 9. API contracts

All endpoints use JSON except QR image output if implemented. Use consistent error shape:

```json
{"error":{"code":"INSUFFICIENT_STOCK","message":"Not enough stock is available.","details":{"available":3}}}
```

Use appropriate HTTP statuses: `200` read/update, `201` create, `204` delete/deactivate if used, `400` invalid operation, `401` unauthenticated, `403` unauthorized, `404` missing resource, `409` unique/conflicting stock change, `422` schema validation.

### Authentication

- `POST /api/v1/auth/login` — `\{login,password\} (email or username)` → authenticated user/session.
- `POST /api/v1/auth/logout` — client discards its JWT; the API does not revoke copied/stolen tokens, which remain usable until expiry unless an existing suitable revocation mechanism is available.
- `GET /api/v1/auth/me` — current user and role.

### Dashboard and products

- `GET /api/v1/dashboard/summary` → product count, low-stock count, units on hand, recent movements, low-stock items.
- `GET /api/v1/products?query=&low_stock=&active=&page=&page_size=` → paginated products.
- `POST /api/v1/products` → create product metadata; quantity starts at zero.
- `GET /api/v1/products/{id}` → details and optionally recent movements.
- `PATCH /api/v1/products/{id}` → update permitted metadata/threshold/status; SKU and quantity immutable.
- Supplier reference endpoints → minimal create, view, update, and deactivate operations, with product associations; no purchasing or external integrations.
- `GET /api/v1/products/sku/{sku}` → product lookup for scanner/manual entry.
- `GET /api/v1/products/{id}/qr` → optional PNG/SVG QR image.

### Inventory and movement history

- `POST /api/v1/inventory/receive` — `{product_id,quantity,reference?,note?}` → movement with before/after.
- `POST /api/v1/inventory/issue` — `{product_id,quantity,movement_type:"ISSUE"|"SALE",reference?,note?}` → movement with before/after.
- `GET /api/v1/movements?product_id=&sku=&type=&user_id=&from=&to=&page=&page_size=` → paginated ledger.
- `POST /api/v1/sales-orders` and `PATCH /api/v1/sales-orders/{id}` → create or edit draft orders; all three roles may create/edit drafts.
- `GET /api/v1/sales-orders` and `GET /api/v1/sales-orders/{id}` → list and view orders.
- `POST /api/v1/sales-orders/{id}/confirm` and `POST /api/v1/sales-orders/{id}/cancel` → Admin and Inventory Manager only. Confirmation stores each line's mandatory selling-price snapshot and deducts all line quantities atomically. Employees receive `403` for either action.
- `(No standalone low-stock endpoint; include low-stock data in dashboard summary)` → active products where quantity is at or below threshold.

### Forecasting

- `GET /api/v1/forecasts/{product_id}?horizon_days=7` → forecast and restock recommendation, or typed insufficient-history response.
- `POST /api/v1/forecasts/run` — optional manager/admin-triggered generation; avoid expensive retraining on each read.
- `GET /api/v1/forecasts/runs/{run_id}` — optional run details.

### Admin users

- `GET /api/v1/users?page=&page_size=` — Admin only.
- `POST /api/v1/users` — Admin creates account with one-time/reset password flow or generated temporary password shown once.
- `PATCH /api/v1/users/{id}` — Admin changes name, role, or active status.
- `POST /api/v1/users/{id}/password-reset` — Admin initiates reset; never retrieve existing password.

Document exact request/response schemas with FastAPI OpenAPI. Never return `password_hash`.

## 10. Demand forecasting and dataset integration

The ML component must be real, small, reproducible, and honest about limitations. It should forecast unit demand by product and date; it must not change stock automatically.

### Data preparation

- Load the supplied public Online Retail dataset from a documented local path. Do not fetch or scrape data at runtime.
- Validate required columns and parse invoice dates. Exclude cancelled/invalid invoices according to documented rules; aggregate positive quantity by product stock code and calendar day.
- Exclude returns/negative quantities from demand training unless the student explicitly decides to model returns separately. Drop customer IDs and country from the forecasting feature set unless justified.
- Map dataset stock codes to application SKUs explicitly. If no reliable mapping exists, use a clearly labeled sample product catalog derived from stock codes; do not pretend those products match the real store catalog.
- Aggregate daily demand, including zero-demand days for the chosen training interval. Prevent future dates from leaking into training.
- Record data window and preprocessing choices with every model report/run.

### Baseline/model scope

- Start with a naïve baseline (recent average or same-weekday average) and compare it against one simple forecasting method such as moving average, exponential smoothing, or a small regression model. Pick one model the student can explain.
- Use a chronological train/validation split, never a random split for time-series evaluation.
- Report at least MAE; use a documented rule for zero-demand days if reporting MAPE (MAPE is undefined/unstable at zero).
- Do not claim the model is highly accurate or suitable for production. Display the evaluation window and metric.
- If individual product history is sparse, return “insufficient data” (default: at least 28 daily observations and at least 5 nonzero demand days; make threshold configurable). A simple fallback is allowed only if it is explicitly labeled as baseline.
- Clip predicted daily demand at zero and round only in the displayed/restock quantity, not during model evaluation.

### Recommendation rule

For horizon `H`, calculate `expected_demand = sum(max(0, daily_forecast))`. Recommend `max(0, ceil(expected_demand + safety_stock - quantity_on_hand))`. Default safety stock is 0 because lead time/service level are unknown. Display the formula and allow an authorized manager to inspect the inputs. Do not generate or send purchase orders.

**Confirm:** lead time and service-level target. If provided later, a defensible safety-stock rule can be added; do not invent one for this version.

### Runtime integration

- Provide a repeatable training/evaluation command or notebook and a small inference service/module callable by FastAPI.
- Keep training off the request path. Load a saved model/artifact when appropriate, or compute the transparent baseline on demand.
- Version model artifacts and store generation metadata. If model/artifact is unavailable, return a clear `FORECAST_UNAVAILABLE` response; inventory features must continue working.
- Add a README section explaining data provenance, preprocessing, model, evaluation, mapping, and limitations.

## 11. Security, privacy, and reliability

- Enforce authentication and role permissions in backend dependencies/services.
- Validate all inputs server-side; use ORM parameterization; avoid string-built SQL.
- Hash passwords, protect session/token secrets, and configure CORS only for the local frontend origin by default.
- JWT logout discards the token client-side. A copied or stolen token remains usable until its expiry; do not add server-side revocation unless a suitable mechanism already exists.
- Apply login throttling or basic repeated-failure protection if straightforward.
- Do not log passwords, tokens, raw customer data, or sensitive environment values.
- The forecasting pipeline should discard customer identifiers and use only product/time/quantity unless documented otherwise.
- Use transactions and concurrency-safe stock updates. Return conflicts clearly.
- Provide useful health endpoint (`GET /api/v1/health`) and structured application logs without secrets.
- Document local database backup/reset for demo use; no production backup guarantee is required.
- Avoid claims of production readiness. Secure defaults and understandable code matter more than adding infrastructure.

## 12. Testing and verification

Create automated tests for key business logic and API authorization. Keep tests focused and runnable with documented commands.

Minimum coverage:

- Product SKU normalization/uniqueness and validation.
- Receive increases quantity and creates correct movement.
- Issue/sale decreases quantity and creates correct movement.
- Issue exceeding stock is rejected without changing either stock or movement history.
- Invalid zero/negative/fractional quantities are rejected.
- Simultaneous or conflicting issues cannot make stock negative.
- Low-stock boundary includes exactly-at-threshold and excludes above-threshold.
- Role permissions enforced by API (including attempts to bypass frontend controls).
- Sales-order authorization rejects Employee confirmation/cancellation; confirmation snapshots each line's selling price and later product price changes do not alter confirmed-order history.
- Supplier endpoints provide only basic internal reference create/view/update/deactivate operations and product associations; advanced supplier workflows are out of scope.
- Deactivated product cannot receive new movements; prior history remains readable.
- Forecast aggregation, chronological evaluation, nonnegative output, insufficient-history behavior, and restock formula.
- QR lookup resolves a valid SKU and handles unknown SKU.
- Frontend smoke/manual flows: login, dashboard, create product, receive, scan/manual lookup, issue/sale, view movement history, low-stock view, manager forecast.

Use synthetic test fixtures; do not require the full public dataset to run the ordinary backend test suite. Do not present model accuracy numbers unless generated by the implemented evaluation pipeline.

## 13. Phased implementation plan

Deliver and review each phase before moving to the next. Keep the app runnable after each phase.

1. **Project skeleton:** repository layout, dependency files, configuration, health endpoint, React shell, README run instructions.
2. **Persistence and authentication:** database models, admin seed/create path, login/logout/me, role enforcement, initial navigation.
3. **Products and dashboard:** product CRUD (without quantity editing), search/filter, dashboard summary and empty/loading/error states.
4. **Inventory ledger:** transactional receive/issue/sale APIs and forms, movement history, validation, low-stock list.
5. **QR identification:** generated QR, scanner flow, manual fallback, permissions/error states.
6. **Forecast pipeline:** dataset preparation, product mapping, existing Random Forest artifact validation/inference and compatible evaluation, persisted or on-demand forecasts, transparent restock estimate.
7. **Polish and handoff:** authorization review, accessibility/basic responsive layout, error handling, tests, sample data instructions, final README/demo script.

Suggested three-month allocation: requirements/data review 1 week; skeleton and backend foundation 2 weeks; core inventory and frontend 4 weeks; QR and forecasting 3 weeks; verification, documentation, and presentation 2 weeks. Adjust after the first implementation review; prioritize a complete inventory workflow over extra analytics.

## 14. Acceptance criteria

The implementation is ready for the student’s project demonstration when all of the following hold:

1. A documented local setup starts frontend and backend and connects to the configured relational database.
2. An Admin can log in and manage users; employees cannot access manager/admin-only APIs.
3. Authorized users can create/search products, see current stock, and view movement history.
4. Receiving and issuing/sales update stock exactly once and create auditable movement records; insufficient stock is rejected atomically.
5. Products at or below minimum stock level appear on the dashboard only, and threshold boundaries are correct.
6. QR codes resolve products, while manual SKU lookup remains available.
7. The forecasting workflow can process the documented public dataset, evaluate a simple genuine model against a baseline, and return a forecast or explicit insufficient-data result.
8. The restock suggestion follows the documented formula and never changes stock or places an order.
9. The interface clearly identifies demo/imported data and forecast limitations.
10. Key tests pass, setup and test instructions are current, and the student can explain the architecture, stock rules, and forecasting pipeline.
11. Employees can create/edit draft internal sales orders but cannot confirm or cancel them; Admin and Inventory Manager can. Confirmed order lines preserve their selling-price snapshots after product price changes. Supplier features remain limited to basic internal reference records, product associations, and minimal create/view/update/deactivate operations.

## 15. Completion report expected from the coding agent

At each phase, report:

- What was implemented and which files changed.
- How to run it and how to verify the user-visible behavior.
- Tests run and results (only claim tests that were actually run).
- Open decisions, known limitations, and the next smallest phase.

Do not mark a feature complete when it is only represented by a mock screen, hard-coded response, or unconnected button. Clearly label any intentional demo fixture.
