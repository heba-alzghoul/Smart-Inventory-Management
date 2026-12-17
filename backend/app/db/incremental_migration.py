from collections.abc import Sequence
from dataclasses import dataclass


TEST_DATABASE = "smart_inventory_test_db"
CURRENT_REVISION = "6b83d4a19e27"
TARGET_REVISION = "a47c91de503b"
LATEST_REVISION = "d2af8c6e419b"

_MOVEMENT_INDEX_COLUMNS = {
    "idx_inventory_movements_product_date": ("product_id", "created_at"),
    "idx_inventory_movements_user_id": ("user_id",),
}
_EXPECTED_PRE_INDEX_COLUMNS = {
    **_MOVEMENT_INDEX_COLUMNS,
    "ix_products_category": ("category",),
}
_EXPECTED_POST_INDEX_COLUMNS = {
    **_MOVEMENT_INDEX_COLUMNS,
    "ix_products_category_id": ("category_id",),
    "ix_products_supplier_id": ("supplier_id",),
}

_EXPECTED_PRE_COLUMNS = {
    ("categories", "is_active"): ("boolean", False, "true"),
    ("categories", "updated_at"): (
        "timestamp without time zone",
        False,
        "current_timestamp",
    ),
    ("suppliers", "updated_at"): (
        "timestamp without time zone",
        False,
        "current_timestamp",
    ),
    ("products", "category"): ("character varying", False, None),
}
_EXPECTED_POST_COLUMNS = {
    **_EXPECTED_PRE_COLUMNS,
    ("products", "category_id"): ("bigint", False, None),
    ("products", "supplier_id"): ("bigint", True, None),
}
_EXPECTED_FOREIGN_KEYS = {
    "fk_products_category": (
        "public",
        "products",
        "category_id",
        "public",
        "categories",
        "id",
        "RESTRICT",
    ),
    "fk_products_supplier": (
        "public",
        "products",
        "supplier_id",
        "public",
        "suppliers",
        "id",
        "RESTRICT",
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


@dataclass(frozen=True)
class ForeignKeyDefinition:
    name: str
    table_schema: str
    table: str
    column: str
    referred_schema: str
    referred_table: str
    referred_column: str
    on_delete: str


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


def _validate_indexes(
    indexes: Sequence[IndexDefinition],
    expected_index_columns: dict[str, tuple[str, ...]],
) -> None:
    indexes_by_name = {index.name: index for index in indexes}
    if len(indexes_by_name) != len(indexes) or set(indexes_by_name) != set(
        expected_index_columns
    ):
        raise MigrationSafetyError(
            "Expected migration indexes were not found exactly once."
        )

    for name, expected_columns in expected_index_columns.items():
        index = indexes_by_name[name]
        if (
            index.schema != "public"
            or index.table_schema != "public"
            or index.table
            != (
                "inventory_movements"
                if name in _MOVEMENT_INDEX_COLUMNS
                else "products"
            )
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


def _validate_columns(
    columns: Sequence[ColumnDefinition],
    expected_columns: dict[tuple[str, str], tuple[str, bool, str | None]],
    *,
    exact: bool = True,
) -> None:
    columns_by_name = {(column.table, column.name): column for column in columns}
    expected_names = set(expected_columns)
    if len(columns_by_name) != len(columns):
        raise MigrationSafetyError(
            "Expected migration columns were not found exactly once."
        )
    if exact and set(columns_by_name) != expected_names:
        raise MigrationSafetyError(
            "Expected migration columns were not found exactly once."
        )
    if not exact and not expected_names.issubset(columns_by_name):
        raise MigrationSafetyError(
            "Expected migration columns were not found exactly once."
        )

    for key, (data_type, nullable, default) in expected_columns.items():
        column = columns_by_name[key]
        normalized_default = "".join((column.default or "").lower().split())
        expected_default = "".join((default or "").lower().split())
        if (
            column.data_type.lower() != data_type
            or column.nullable is not nullable
            or normalized_default != expected_default
        ):
            raise MigrationSafetyError(
                f"Column {column.table}.{column.name} does not match the expected definition."
            )


def _validate_foreign_keys(
    foreign_keys: Sequence[ForeignKeyDefinition],
) -> None:
    foreign_keys_by_name = {foreign_key.name: foreign_key for foreign_key in foreign_keys}
    if len(foreign_keys_by_name) != len(foreign_keys) or set(
        foreign_keys_by_name
    ) != set(_EXPECTED_FOREIGN_KEYS):
        raise MigrationSafetyError(
            "Expected product category and supplier foreign keys were not found exactly once."
        )

    for name, expected in _EXPECTED_FOREIGN_KEYS.items():
        foreign_key = foreign_keys_by_name[name]
        actual = (
            foreign_key.table_schema,
            foreign_key.table,
            foreign_key.column,
            foreign_key.referred_schema,
            foreign_key.referred_table,
            foreign_key.referred_column,
            foreign_key.on_delete.upper(),
        )
        if actual != expected:
            raise MigrationSafetyError(
                f"Foreign key {name} does not match the expected definition."
            )


def validate_pre_migration_state(
    database: str,
    active_schema: str | None,
    effective_schemas: Sequence[str],
    revisions: Sequence[str],
    existing_tables: Sequence[str],
    existing_columns: Sequence[ColumnDefinition],
    indexes: Sequence[IndexDefinition],
) -> None:
    validate_database_context(database, active_schema, effective_schemas)
    _validate_revision(revisions, CURRENT_REVISION)

    required_tables = {
        "categories",
        "suppliers",
        "products",
        "inventory_movements",
    }
    if not required_tables.issubset(existing_tables):
        raise MigrationSafetyError("Required migration tables are missing.")

    _validate_columns(existing_columns, _EXPECTED_PRE_COLUMNS, exact=False)
    new_product_columns = {
        (column.table, column.name)
        for column in existing_columns
        if column.table == "products"
        and column.name in {"category_id", "supplier_id"}
    }
    if new_product_columns:
        raise MigrationSafetyError(
            "One or more target product relationship columns already exist."
        )

    _validate_indexes(indexes, _EXPECTED_PRE_INDEX_COLUMNS)


def validate_post_migration_state(
    database: str,
    active_schema: str | None,
    effective_schemas: Sequence[str],
    revisions: Sequence[str],
    columns: Sequence[ColumnDefinition],
    indexes: Sequence[IndexDefinition],
    foreign_keys: Sequence[ForeignKeyDefinition],
) -> None:
    validate_database_context(database, active_schema, effective_schemas)
    _validate_revision(revisions, TARGET_REVISION)
    _validate_columns(columns, _EXPECTED_POST_COLUMNS)
    _validate_indexes(indexes, _EXPECTED_POST_INDEX_COLUMNS)
    _validate_foreign_keys(foreign_keys)
