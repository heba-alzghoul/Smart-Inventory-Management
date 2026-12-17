from io import StringIO

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory


INDEXES_REVISION = "9d5a41c7b2e8"
MANAGED_FIELDS_REVISION = "6b83d4a19e27"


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

    assert indexes_migration.down_revision == "c7bac881ec22"
    assert managed_fields_migration.down_revision == INDEXES_REVISION
    assert scripts.get_heads() == [MANAGED_FIELDS_REVISION]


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
