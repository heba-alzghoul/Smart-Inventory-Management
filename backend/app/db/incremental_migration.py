from collections.abc import Sequence
from dataclasses import dataclass


TEST_DATABASE = "smart_inventory_test_db"
CURRENT_REVISION = "9d5a41c7b2e8"
TARGET_REVISION = "6b83d4a19e27"

_EXPECTED_INDEX_COLUMNS = {
    "idx_inventory_movements_product_date": ("product_id", "created_at"),
    "idx_inventory_movements_user_id": ("user_id",),
}

_EXPECTED_MANAGED_COLUMNS = {
    ("categories", "is_active"): ("boolean", "true"),
    ("categories", "updated_at"): (
        "timestamp without time zone",
        "current_timestamp",
    ),
    ("suppliers", "updated_at"): (
        "timestamp without time zone",
        "current_timestamp",
    ),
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


@dataclass(frozen=True)
class ColumnDefinition:
    table: str
    name: str
    data_type: str
    nullable: bool
    default: str | None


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


def _validate_revision(revisions: Sequence[str], expected: str) -> None:
    if list(revisions) != [expected]:
        raise MigrationSafetyError(f"Expected exactly Alembic revision {expected}.")


def _validate_indexes(indexes: Sequence[IndexDefinition]) -> None:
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


def validate_pre_migration_state(
    database: str,
    active_schema: str | None,
    effective_schemas: Sequence[str],
    revisions: Sequence[str],
    existing_tables: Sequence[str],
    existing_columns: Sequence[tuple[str, str]],
    indexes: Sequence[IndexDefinition],
) -> None:
    validate_database_context(database, active_schema, effective_schemas)
    _validate_revision(revisions, CURRENT_REVISION)

    required_tables = {"categories", "suppliers", "inventory_movements"}
    if not required_tables.issubset(existing_tables):
        raise MigrationSafetyError("Required migration tables are missing.")

    if set(existing_columns).intersection(_EXPECTED_MANAGED_COLUMNS):
        raise MigrationSafetyError(
            "One or more target managed columns already exist."
        )

    _validate_indexes(indexes)


def _normalized_default(value: str | None) -> str:
    return "".join((value or "").lower().split())


def validate_post_migration_state(
    database: str,
    active_schema: str | None,
    effective_schemas: Sequence[str],
    revisions: Sequence[str],
    columns: Sequence[ColumnDefinition],
    indexes: Sequence[IndexDefinition],
) -> None:
    validate_database_context(database, active_schema, effective_schemas)
    _validate_revision(revisions, TARGET_REVISION)

    columns_by_name = {(column.table, column.name): column for column in columns}
    if len(columns_by_name) != len(columns) or set(columns_by_name) != set(
        _EXPECTED_MANAGED_COLUMNS
    ):
        raise MigrationSafetyError(
            "Expected managed category and supplier columns were not found exactly once."
        )

    for key, (expected_type, expected_default) in _EXPECTED_MANAGED_COLUMNS.items():
        column = columns_by_name[key]
        if (
            column.data_type.lower() != expected_type
            or column.nullable
            or _normalized_default(column.default) != expected_default
        ):
            raise MigrationSafetyError(
                f"Column {column.table}.{column.name} does not match the expected definition."
            )

    _validate_indexes(indexes)
