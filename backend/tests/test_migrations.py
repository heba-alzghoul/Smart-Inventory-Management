from io import StringIO

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory


REVISION = "9d5a41c7b2e8"


def load_migration():
    config = Config("alembic.ini")
    scripts = ScriptDirectory.from_config(config)
    return scripts, scripts.get_revision(REVISION)


def render_migration_operation(operation_name: str) -> str:
    _, migration = load_migration()
    output = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql",
        opts={"as_sql": True, "output_buffer": output},
    )

    with Operations.context(context):
        getattr(migration.module, operation_name)()

    return output.getvalue()


def test_inventory_movement_indexes_migration_extends_current_head() -> None:
    scripts, migration = load_migration()

    assert migration.down_revision == "c7bac881ec22"
    assert scripts.get_current_head() == REVISION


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
