# Backend implementation instructions

- Read `backend-setup.md` and `implementation-specification.md` before making changes. The confirmed decisions in `backend-setup.md` are authoritative if the documents differ.
- Inspect the actual repository before editing, including its backend, frontend conventions, database setup, datasets, model training/preprocessing code, and saved ML artifacts. Preserve existing work and project conventions. Report unresolved facts; do not invent credentials, data, mappings, artifact details, or model performance.
- Treat files under `sources/` as read-only. Do not edit, rename, move, or delete them.
- Implement the backend only. **Do not create, modify, delete, or reorganize frontend files.** Provide API contracts and OpenAPI documentation for the teammate developing the frontend.
- Use Python and FastAPI with PostgreSQL database `smart_inventory-db`, SQLAlchemy, and Alembic migrations. Use a modular monolith and versioned REST endpoints under `/api/v1`.
- Use JWT authentication; login must accept username or email. Hash passwords securely. Enforce Admin, Inventory Manager, and Employee permissions on the server for every protected operation.
- Products include purchase price, selling price, supplier association, managed category, and QR identification. Do not add brand or product creation date. Do not invent currency or dataset category mappings.
- Support receiving, issuing, sales, adjustments, and sales-order fulfillment movements. Movement history is append-only; correct errors with authorized compensating movements and a reason. Persist movement and stock changes atomically, prevent negative stock and overselling, and preserve history when records are deactivated.
- Support internal multi-item sales orders with draft, confirm, and cancel lifecycle. Confirmation must validate and deduct every line in one transaction and write linked movement records; a failure must roll back the entire confirmation. These are internal records, not ecommerce orders or proof of payment.
- Low stock is `quantity_on_hand <= minimum_stock_level` and is shown on the dashboard only. Do not build separate alert delivery or notification features.
- Integrate the existing Random Forest in-process in FastAPI for a fixed seven-day forecast only. Verify the actual artifact, preprocessing, features, output units, data, and product mapping before use. If anything required is missing or incompatible, report forecasting unavailable; never fabricate predictions or substitute another model. Forecasting must not change inventory.
- Do not implement an ecommerce storefront, customer accounts, payments, purchase orders, external supplier integrations, multiple warehouses, or frontend work.
- Implement in small, reviewable backend phases. Keep the backend runnable, document setup and migrations, maintain accurate OpenAPI schemas, and report changed files, assumptions, checks actually run, and limitations. Do not claim unrun tests or checks.
