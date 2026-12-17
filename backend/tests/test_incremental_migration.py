from dataclasses import replace

import pytest

from app.db.incremental_migration import (
    ColumnDefinition,
    CURRENT_REVISION,
    IndexDefinition,
    MigrationSafetyError,
    TARGET_REVISION,
    validate_post_migration_state,
    validate_pre_migration_state,
)


EXPECTED_INDEXES = [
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

EXPECTED_COLUMNS = [
    ColumnDefinition(
        table="categories",
        name="is_active",
        data_type="boolean",
        nullable=False,
        default="true",
    ),
    ColumnDefinition(
        table="categories",
        name="updated_at",
        data_type="timestamp without time zone",
        nullable=False,
        default="CURRENT_TIMESTAMP",
    ),
    ColumnDefinition(
        table="suppliers",
        name="updated_at",
        data_type="timestamp without time zone",
        nullable=False,
        default="CURRENT_TIMESTAMP",
    ),
]


def test_incremental_revisions_match_the_current_migration_chain() -> None:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    scripts = ScriptDirectory.from_config(Config("alembic.ini"))
    target = scripts.get_revision(TARGET_REVISION)

    assert target.down_revision == CURRENT_REVISION
    assert scripts.get_heads() == [TARGET_REVISION]


def test_pre_migration_validation_accepts_expected_state() -> None:
    validate_pre_migration_state(
        "smart_inventory_test_db",
        "public",
        ["public"],
        [CURRENT_REVISION],
        ["categories", "suppliers", "inventory_movements"],
        [],
        EXPECTED_INDEXES,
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
            ["categories", "suppliers", "inventory_movements"],
            [],
            EXPECTED_INDEXES,
        ),
        (
            "smart_inventory_test_db",
            "private",
            ["private"],
            [CURRENT_REVISION],
            ["categories", "suppliers", "inventory_movements"],
            [],
            EXPECTED_INDEXES,
        ),
        (
            "smart_inventory_test_db",
            "public",
            ["public", "private"],
            [CURRENT_REVISION],
            ["categories", "suppliers", "inventory_movements"],
            [],
            EXPECTED_INDEXES,
        ),
        (
            "smart_inventory_test_db",
            "public",
            ["public"],
            ["another_revision"],
            ["categories", "suppliers", "inventory_movements"],
            [],
            EXPECTED_INDEXES,
        ),
        (
            "smart_inventory_test_db",
            "public",
            ["public"],
            [CURRENT_REVISION],
            ["categories", "suppliers", "inventory_movements"],
            [("categories", "is_active")],
            EXPECTED_INDEXES,
        ),
        (
            "smart_inventory_test_db",
            "public",
            ["public"],
            [CURRENT_REVISION],
            ["categories", "inventory_movements"],
            [],
            EXPECTED_INDEXES,
        ),
        (
            "smart_inventory_test_db",
            "public",
            ["public"],
            [CURRENT_REVISION],
            ["categories", "suppliers", "inventory_movements"],
            [],
            EXPECTED_INDEXES[:1],
        ),
    ],
)
def test_pre_migration_validation_rejects_unsafe_state(
    database: str,
    schema: str,
    effective_schemas: list[str],
    revisions: list[str],
    tables: list[str],
    columns: list[tuple[str, str]],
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


def test_post_migration_validation_accepts_expected_columns_and_indexes() -> None:
    validate_post_migration_state(
        "smart_inventory_test_db",
        "public",
        ["public"],
        [TARGET_REVISION],
        EXPECTED_COLUMNS,
        EXPECTED_INDEXES,
    )


@pytest.mark.parametrize(
    "columns",
    [
        EXPECTED_COLUMNS[:2],
        [
            replace(EXPECTED_COLUMNS[0], data_type="text"),
            *EXPECTED_COLUMNS[1:],
        ],
        [
            replace(EXPECTED_COLUMNS[0], nullable=True),
            *EXPECTED_COLUMNS[1:],
        ],
        [
            replace(EXPECTED_COLUMNS[0], default=None),
            *EXPECTED_COLUMNS[1:],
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
            EXPECTED_INDEXES,
        )


@pytest.mark.parametrize(
    "indexes",
    [
        EXPECTED_INDEXES[:1],
        [
            EXPECTED_INDEXES[0],
            replace(
                EXPECTED_INDEXES[1],
                columns=("created_at", "product_id"),
            ),
        ],
        [EXPECTED_INDEXES[0], replace(EXPECTED_INDEXES[1], unique=True)],
        [
            EXPECTED_INDEXES[0],
            replace(EXPECTED_INDEXES[1], table_schema="other_schema"),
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
            EXPECTED_COLUMNS,
            indexes,
        )
