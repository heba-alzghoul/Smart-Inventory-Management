from collections.abc import Sequence
from dataclasses import dataclass


TEST_DATABASE = "smart_inventory_test_db"
CURRENT_REVISION = "c7bac881ec22"
TARGET_REVISION = "9d5a41c7b2e8"

_EXPECTED_INDEX_COLUMNS = {
    "idx_inventory_movements_product_date": ("product_id", "created_at"),
    "idx_inventory_movements_user_id": ("user_id",),
}


class MigrationSafetyError(RuntimeError):
    pass


@dataclass(frozen=True)
class IndexDefinition:
    name: str
    schema: str
    table_schema: str
    table: str
    columns: tuple[str, ...]
    unique: bool
    valid: bool
    ready: bool
    column_count: int
    key_column_count: int


def validate_database_context(
    database: str,
    active_schema: str | None,
    effective_schemas: Sequence[str],
) -> None:
    if database != TEST_DATABASE:
        raise MigrationSafetyError("Connected database is not the test database.")
    if active_schema != "public":
        raise MigrationSafetyError("Active schema is not public.")
    if tuple(effective_schemas) != ("public",):
        raise MigrationSafetyError(
            "Effective search_path is not limited to public."
        )


def validate_pre_migration_revision(revisions: Sequence[str]) -> None:
    if list(revisions) != [CURRENT_REVISION]:
        raise MigrationSafetyError(
            f"Expected exactly Alembic revision {CURRENT_REVISION}."
        )


def validate_pre_migration_state(
    database: str,
    active_schema: str | None,
    effective_schemas: Sequence[str],
    revisions: Sequence[str],
    existing_index_names: Sequence[str],
) -> None:
    validate_database_context(database, active_schema, effective_schemas)
    validate_pre_migration_revision(revisions)

    existing = set(existing_index_names).intersection(_EXPECTED_INDEX_COLUMNS)
    if existing:
        raise MigrationSafetyError(
            "Target inventory movement indexes already exist."
        )


def validate_post_migration_state(
    database: str,
    active_schema: str | None,
    effective_schemas: Sequence[str],
    revisions: Sequence[str],
    indexes: Sequence[IndexDefinition],
) -> None:
    validate_database_context(database, active_schema, effective_schemas)

    if list(revisions) != [TARGET_REVISION]:
        raise MigrationSafetyError(
            f"Expected exactly Alembic revision {TARGET_REVISION}."
        )

    indexes_by_name = {index.name: index for index in indexes}
    if len(indexes_by_name) != len(indexes) or set(indexes_by_name) != set(
        _EXPECTED_INDEX_COLUMNS
    ):
        raise MigrationSafetyError(
            "Expected inventory movement indexes were not found exactly once."
        )

    for name, expected_columns in _EXPECTED_INDEX_COLUMNS.items():
        index = indexes_by_name[name]
        if (
            index.schema != "public"
            or index.table_schema != "public"
            or index.table != "inventory_movements"
            or index.columns != expected_columns
            or index.unique
            or not index.valid
            or not index.ready
            or index.column_count != len(expected_columns)
            or index.key_column_count != len(expected_columns)
        ):
            raise MigrationSafetyError(
                f"Index {name} does not match the expected definition."
            )
