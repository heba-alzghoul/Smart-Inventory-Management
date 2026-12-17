from io import StringIO

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory

from app.db.incremental_migration import LATEST_REVISION


INDEXES_REVISION = "9d5a41c7b2e8"
MANAGED_FIELDS_REVISION = "6b83d4a19e27"
PRODUCT_LINKS_REVISION = "a47c91de503b"


def load_migration(revision: str = INDEXES_REVISION):
    config = Config("alembic.ini")
    scripts = ScriptDirectory.from_config(config)
    return scripts, scripts.get_revision(revision)


def render_migration_operation(
    operation_name: str,
    revision: str = INDEXES_REVISION,
) -> str:
    _, migration = load_migration(revision)
    output = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql",
        opts={"as_sql": True, "output_buffer": output},
    )

    with Operations.context(context):
        getattr(migration.module, operation_name)()

    return output.getvalue()


def test_inventory_movement_indexes_migration_precedes_managed_fields() -> None:
    scripts, indexes_migration = load_migration()
    _, managed_fields_migration = load_migration(MANAGED_FIELDS_REVISION)
    _, product_links_migration = load_migration(PRODUCT_LINKS_REVISION)

    assert indexes_migration.down_revision == "c7bac881ec22"
    assert managed_fields_migration.down_revision == INDEXES_REVISION
    assert product_links_migration.down_revision == MANAGED_FIELDS_REVISION
    assert scripts.get_heads() == [LATEST_REVISION]


def test_inventory_movement_indexes_migration_upgrade_and_downgrade_sql() -> None:
    upgrade_sql = render_migration_operation("upgrade")
    downgrade_sql = render_migration_operation("downgrade")

    assert (
        "CREATE INDEX idx_inventory_movements_product_date "
        "ON inventory_movements (product_id, created_at);" in upgrade_sql
    )
    assert (
        "CREATE INDEX idx_inventory_movements_user_id "
        "ON inventory_movements (user_id);" in upgrade_sql
    )
    assert "DROP INDEX idx_inventory_movements_user_id;" in downgrade_sql
    assert "DROP INDEX idx_inventory_movements_product_date;" in downgrade_sql


def test_managed_fields_migration_adds_only_expected_columns() -> None:
    upgrade_sql = render_migration_operation(
        "upgrade",
        MANAGED_FIELDS_REVISION,
    )

    assert (
        "ALTER TABLE categories ADD COLUMN is_active BOOLEAN DEFAULT true NOT NULL;"
        in upgrade_sql
    )
    assert (
        "ALTER TABLE categories ADD COLUMN updated_at TIMESTAMP WITHOUT TIME ZONE "
        "DEFAULT CURRENT_TIMESTAMP NOT NULL;" in upgrade_sql
    )
    assert (
        "ALTER TABLE suppliers ADD COLUMN updated_at TIMESTAMP WITHOUT TIME ZONE "
        "DEFAULT CURRENT_TIMESTAMP NOT NULL;" in upgrade_sql
    )
    assert "ALTER TABLE products" not in upgrade_sql
    assert "CREATE TABLE" not in upgrade_sql
    assert "DROP " not in upgrade_sql


def test_managed_fields_migration_downgrade_drops_only_added_columns() -> None:
    downgrade_sql = render_migration_operation(
        "downgrade",
        MANAGED_FIELDS_REVISION,
    )

    assert "ALTER TABLE suppliers DROP COLUMN updated_at;" in downgrade_sql
    assert "ALTER TABLE categories DROP COLUMN updated_at;" in downgrade_sql
    assert "ALTER TABLE categories DROP COLUMN is_active;" in downgrade_sql
    assert "ALTER TABLE products" not in downgrade_sql
    assert "DROP TABLE" not in downgrade_sql


def test_product_master_data_migration_backfills_links_without_losing_legacy_data() -> None:
    upgrade_sql = render_migration_operation(
        "upgrade",
        PRODUCT_LINKS_REVISION,
    )

    assert "ALTER TABLE products ADD COLUMN category_id BIGINT;" in upgrade_sql
    assert "ALTER TABLE products ADD COLUMN supplier_id BIGINT;" in upgrade_sql
    assert "SELECT DISTINCT" in upgrade_sql
    assert "ON CONFLICT ON CONSTRAINT categories_name_key DO NOTHING" in upgrade_sql
    assert "category ~ '^[[:space:]]*$'" in upgrade_sql
    assert "THEN 'Uncategorized'" in upgrade_sql
    assert "SET category_id = categories.id" in upgrade_sql
    assert "products.category" in upgrade_sql
    assert "lower(" not in upgrade_sql
    assert "DELETE FROM products" not in upgrade_sql
    assert "DROP TABLE products" not in upgrade_sql
    assert "SET supplier_id" not in upgrade_sql
    assert "ALTER TABLE products ALTER COLUMN category_id SET NOT NULL;" in upgrade_sql
    assert (
        "FOREIGN KEY(category_id) REFERENCES categories (id) ON DELETE RESTRICT"
        in upgrade_sql
    )
    assert (
        "FOREIGN KEY(supplier_id) REFERENCES suppliers (id) ON DELETE RESTRICT"
        in upgrade_sql
    )
    assert "CREATE INDEX ix_products_category_id ON products (category_id);" in upgrade_sql
    assert "CREATE INDEX ix_products_supplier_id ON products (supplier_id);" in upgrade_sql
    assert "DROP COLUMN category" not in upgrade_sql


def test_product_master_data_migration_downgrade_preserves_legacy_columns_and_rows() -> None:
    downgrade_sql = render_migration_operation(
        "downgrade",
        PRODUCT_LINKS_REVISION,
    )

    assert "WHERE supplier_id IS NOT NULL" in downgrade_sql
    assert "Cannot downgrade while products have supplier assignments." in downgrade_sql
    assert "DROP INDEX ix_products_supplier_id;" in downgrade_sql
    assert "DROP INDEX ix_products_category_id;" in downgrade_sql
    assert "DROP CONSTRAINT fk_products_supplier;" in downgrade_sql
    assert "DROP CONSTRAINT fk_products_category;" in downgrade_sql
    assert "CREATE INDEX ix_products_category ON products (category);" in downgrade_sql
    assert "ALTER TABLE products DROP COLUMN supplier_id;" in downgrade_sql
    assert "ALTER TABLE products DROP COLUMN category_id;" in downgrade_sql
    assert "DROP COLUMN category;" not in downgrade_sql
    assert "DROP TABLE categories" not in downgrade_sql


def test_inventory_adjustment_migration_is_the_single_head() -> None:
    scripts, migration = load_migration(LATEST_REVISION)

    assert migration.down_revision == PRODUCT_LINKS_REVISION
    assert scripts.get_heads() == [LATEST_REVISION]


def test_inventory_adjustment_migration_preserves_existing_movements() -> None:
    upgrade_sql = render_migration_operation("upgrade", LATEST_REVISION)

    assert "ALTER TABLE inventory_movements ADD COLUMN sales_order_id BIGINT;" in upgrade_sql
    assert "ALTER TABLE inventory_movements ADD COLUMN quantity_before INTEGER;" in upgrade_sql
    assert "ALTER TABLE inventory_movements ADD COLUMN quantity_after INTEGER;" in upgrade_sql
    assert "SET sales_order_id = reference_id" in upgrade_sql
    assert "WHERE reference_type = 'INTERNAL_SALES_ORDER'" in upgrade_sql
    assert "FOREIGN KEY(sales_order_id) REFERENCES internal_sales_orders (id) ON DELETE RESTRICT" in upgrade_sql
    assert "quantity_before IS NULL AND quantity_after IS NULL" in upgrade_sql
    assert "quantity_before - quantity_after = quantity" in upgrade_sql
    assert "quantity_after - quantity_before = quantity" in upgrade_sql
    assert "movement_type != 'ADJUSTMENT' OR" in upgrade_sql
    assert "length(trim(notes)) > 0" in upgrade_sql
    assert "sales_order_id IS NULL OR movement_type = 'OUT'" in upgrade_sql
    assert (
        "CREATE INDEX idx_inventory_movements_type_date "
        "ON inventory_movements (movement_type, created_at);" in upgrade_sql
    )
    assert (
        "CREATE INDEX idx_inventory_movements_sales_order_id "
        "ON inventory_movements (sales_order_id);" in upgrade_sql
    )
    assert (
        "CREATE UNIQUE INDEX uq_inventory_movements_sales_order_product "
        "ON inventory_movements (sales_order_id, product_id) "
        "WHERE sales_order_id IS NOT NULL;" in upgrade_sql
    )
    assert "DROP TABLE inventory_movements" not in upgrade_sql
    assert "DELETE FROM inventory_movements" not in upgrade_sql
    assert "SET quantity_before" not in upgrade_sql
    assert "SET quantity_after" not in upgrade_sql


def test_inventory_adjustment_migration_downgrade_guards_new_history() -> None:
    downgrade_sql = render_migration_operation("downgrade", LATEST_REVISION)

    assert "Cannot downgrade while movement stock snapshots exist." in downgrade_sql
    assert "Cannot downgrade while unified adjustment movements exist." in downgrade_sql
    assert "SET reference_type = 'INTERNAL_SALES_ORDER'" in downgrade_sql
    assert "DROP CONSTRAINT fk_inventory_movements_sales_order;" in downgrade_sql
    assert "DROP CONSTRAINT ck_inventory_movements_snapshot_delta;" in downgrade_sql
    assert "DROP COLUMN quantity_after;" in downgrade_sql
    assert "DROP COLUMN quantity_before;" in downgrade_sql
    assert "DROP COLUMN sales_order_id;" in downgrade_sql
    assert "DROP TABLE inventory_movements" not in downgrade_sql
