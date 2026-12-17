from dataclasses import replace

import pytest

from app.db.incremental_migration import (
    CURRENT_REVISION,
    LATEST_REVISION,
    TARGET_REVISION,
    ColumnDefinition,
    ForeignKeyDefinition,
    IndexDefinition,
    MigrationSafetyError,
    validate_post_migration_state,
    validate_pre_migration_state,
)


MOVEMENT_INDEXES = [
    IndexDefinition(
        name="idx_inventory_movements_product_date",
        schema="public",
        table_schema="public",
        table="inventory_movements",
        columns=("product_id", "created_at"),
        unique=False,
        valid=True,
        ready=True,
        column_count=2,
        key_column_count=2,
    ),
    IndexDefinition(
        name="idx_inventory_movements_user_id",
        schema="public",
        table_schema="public",
        table="inventory_movements",
        columns=("user_id",),
        unique=False,
        valid=True,
        ready=True,
        column_count=1,
        key_column_count=1,
    ),
]

PRE_INDEXES = [
    *MOVEMENT_INDEXES,
    IndexDefinition(
        name="ix_products_category",
        schema="public",
        table_schema="public",
        table="products",
        columns=("category",),
        unique=False,
        valid=True,
        ready=True,
        column_count=1,
        key_column_count=1,
    ),
]

POST_INDEXES = [
    *MOVEMENT_INDEXES,
    IndexDefinition(
        name="ix_products_category_id",
        schema="public",
        table_schema="public",
        table="products",
        columns=("category_id",),
        unique=False,
        valid=True,
        ready=True,
        column_count=1,
        key_column_count=1,
    ),
    IndexDefinition(
        name="ix_products_supplier_id",
        schema="public",
        table_schema="public",
        table="products",
        columns=("supplier_id",),
        unique=False,
        valid=True,
        ready=True,
        column_count=1,
        key_column_count=1,
    ),
]

PRE_COLUMNS = [
    ColumnDefinition("categories", "is_active", "boolean", False, "true"),
    ColumnDefinition(
        "categories",
        "updated_at",
        "timestamp without time zone",
        False,
        "CURRENT_TIMESTAMP",
    ),
    ColumnDefinition(
        "suppliers",
        "updated_at",
        "timestamp without time zone",
        False,
        "CURRENT_TIMESTAMP",
    ),
    ColumnDefinition("products", "category", "character varying", False, None),
]

POST_COLUMNS = [
    *PRE_COLUMNS,
    ColumnDefinition("products", "category_id", "bigint", False, None),
    ColumnDefinition("products", "supplier_id", "bigint", True, None),
]

POST_FOREIGN_KEYS = [
    ForeignKeyDefinition(
        "fk_products_category",
        "public",
        "products",
        "category_id",
        "public",
        "categories",
        "id",
        "RESTRICT",
    ),
    ForeignKeyDefinition(
        "fk_products_supplier",
        "public",
        "products",
        "supplier_id",
        "public",
        "suppliers",
        "id",
        "RESTRICT",
    ),
]


def test_incremental_revisions_match_the_current_migration_chain() -> None:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    scripts = ScriptDirectory.from_config(Config("alembic.ini"))
    target = scripts.get_revision(TARGET_REVISION)

    assert target.down_revision == CURRENT_REVISION
    latest = scripts.get_revision(LATEST_REVISION)
    assert latest.down_revision == TARGET_REVISION
    assert scripts.get_heads() == [LATEST_REVISION]


def test_pre_migration_validation_accepts_expected_state() -> None:
    validate_pre_migration_state(
        "smart_inventory_test_db",
        "public",
        ["public"],
        [CURRENT_REVISION],
        ["categories", "suppliers", "products", "inventory_movements"],
        PRE_COLUMNS,
        PRE_INDEXES,
    )


@pytest.mark.parametrize(
    (
        "database",
        "schema",
        "effective_schemas",
        "revisions",
        "tables",
        "columns",
        "indexes",
    ),
    [
        (
            "smart_inventory-db",
            "public",
            ["public"],
            [CURRENT_REVISION],
            ["categories", "suppliers", "products", "inventory_movements"],
            PRE_COLUMNS,
            PRE_INDEXES,
        ),
        (
            "smart_inventory_test_db",
            "private",
            ["private"],
            [CURRENT_REVISION],
            ["categories", "suppliers", "products", "inventory_movements"],
            PRE_COLUMNS,
            PRE_INDEXES,
        ),
        (
            "smart_inventory_test_db",
            "public",
            ["public", "private"],
            [CURRENT_REVISION],
            ["categories", "suppliers", "products", "inventory_movements"],
            PRE_COLUMNS,
            PRE_INDEXES,
        ),
        (
            "smart_inventory_test_db",
            "public",
            ["public"],
            ["another_revision"],
            ["categories", "suppliers", "products", "inventory_movements"],
            PRE_COLUMNS,
            PRE_INDEXES,
        ),
        (
            "smart_inventory_test_db",
            "public",
            ["public"],
            [CURRENT_REVISION],
            ["categories", "suppliers", "products", "inventory_movements"],
            [*PRE_COLUMNS, ColumnDefinition("products", "category_id", "bigint", True, None)],
            PRE_INDEXES,
        ),
        (
            "smart_inventory_test_db",
            "public",
            ["public"],
            [CURRENT_REVISION],
            ["categories", "suppliers", "inventory_movements"],
            PRE_COLUMNS,
            PRE_INDEXES,
        ),
        (
            "smart_inventory_test_db",
            "public",
            ["public"],
            [CURRENT_REVISION],
            ["categories", "suppliers", "products", "inventory_movements"],
            PRE_COLUMNS,
            PRE_INDEXES[:2],
        ),
    ],
)
def test_pre_migration_validation_rejects_unsafe_state(
    database: str,
    schema: str,
    effective_schemas: list[str],
    revisions: list[str],
    tables: list[str],
    columns: list[ColumnDefinition],
    indexes: list[IndexDefinition],
) -> None:
    with pytest.raises(MigrationSafetyError):
        validate_pre_migration_state(
            database,
            schema,
            effective_schemas,
            revisions,
            tables,
            columns,
            indexes,
        )


def test_post_migration_validation_accepts_expected_columns_indexes_and_fks() -> None:
    validate_post_migration_state(
        "smart_inventory_test_db",
        "public",
        ["public"],
        [TARGET_REVISION],
        POST_COLUMNS,
        POST_INDEXES,
        POST_FOREIGN_KEYS,
    )


@pytest.mark.parametrize(
    "columns",
    [
        POST_COLUMNS[:-1],
        [
            replace(POST_COLUMNS[-2], data_type="text"),
            *POST_COLUMNS[:-2],
            POST_COLUMNS[-1],
        ],
        [
            *POST_COLUMNS[:-2],
            replace(POST_COLUMNS[-2], nullable=True),
            POST_COLUMNS[-1],
        ],
        [
            *POST_COLUMNS[:-2],
            replace(POST_COLUMNS[-1], nullable=False),
        ],
    ],
)
def test_post_migration_validation_rejects_incorrect_columns(
    columns: list[ColumnDefinition],
) -> None:
    with pytest.raises(MigrationSafetyError):
        validate_post_migration_state(
            "smart_inventory_test_db",
            "public",
            ["public"],
            [TARGET_REVISION],
            columns,
            POST_INDEXES,
            POST_FOREIGN_KEYS,
        )


@pytest.mark.parametrize(
    "indexes",
    [
        POST_INDEXES[:2],
        [
            *POST_INDEXES[:2],
            replace(POST_INDEXES[2], columns=("supplier_id",)),
            POST_INDEXES[3],
        ],
        [
            *POST_INDEXES[:2],
            replace(POST_INDEXES[2], unique=True),
            POST_INDEXES[3],
        ],
        [
            *POST_INDEXES[:2],
            replace(POST_INDEXES[2], table_schema="other_schema"),
            POST_INDEXES[3],
        ],
    ],
)
def test_post_migration_validation_rejects_incorrect_indexes(
    indexes: list[IndexDefinition],
) -> None:
    with pytest.raises(MigrationSafetyError):
        validate_post_migration_state(
            "smart_inventory_test_db",
            "public",
            ["public"],
            [TARGET_REVISION],
            POST_COLUMNS,
            indexes,
            POST_FOREIGN_KEYS,
        )


@pytest.mark.parametrize(
    "foreign_keys",
    [
        POST_FOREIGN_KEYS[:1],
        [
            POST_FOREIGN_KEYS[0],
            replace(POST_FOREIGN_KEYS[1], on_delete="NO ACTION"),
        ],
        [
            POST_FOREIGN_KEYS[0],
            replace(POST_FOREIGN_KEYS[1], referred_table="categories"),
        ],
    ],
)
def test_post_migration_validation_rejects_incorrect_foreign_keys(
    foreign_keys: list[ForeignKeyDefinition],
) -> None:
    with pytest.raises(MigrationSafetyError):
        validate_post_migration_state(
            "smart_inventory_test_db",
            "public",
            ["public"],
            [TARGET_REVISION],
            POST_COLUMNS,
            POST_INDEXES,
            foreign_keys,
        )
