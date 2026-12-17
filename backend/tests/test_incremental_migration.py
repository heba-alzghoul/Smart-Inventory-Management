from dataclasses import replace

import pytest

from app.db.incremental_migration import (
    IndexDefinition,
    MigrationSafetyError,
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


def test_pre_migration_validation_accepts_expected_state() -> None:
    validate_pre_migration_state(
        "smart_inventory_test_db",
        "public",
        ["public"],
        ["c7bac881ec22"],
        [],
    )


@pytest.mark.parametrize(
    ("database", "schema", "effective_schemas", "revisions", "indexes"),
    [
        ("smart_inventory-db", "public", ["public"], ["c7bac881ec22"], []),
        ("smart_inventory_test_db", "private", ["private"], ["c7bac881ec22"], []),
        ("smart_inventory_test_db", "public", ["public", "private"], ["c7bac881ec22"], []),
        ("smart_inventory_test_db", "public", ["public"], ["another_revision"], []),
        (
            "smart_inventory_test_db",
            "public",
            ["public"],
            ["c7bac881ec22"],
            ["idx_inventory_movements_user_id"],
        ),
    ],
)
def test_pre_migration_validation_rejects_unsafe_state(
    database: str,
    schema: str,
    effective_schemas: list[str],
    revisions: list[str],
    indexes: list[str],
) -> None:
    with pytest.raises(MigrationSafetyError):
        validate_pre_migration_state(
            database,
            schema,
            effective_schemas,
            revisions,
            indexes,
        )


def test_post_migration_validation_accepts_expected_indexes() -> None:
    validate_post_migration_state(
        "smart_inventory_test_db",
        "public",
        ["public"],
        ["9d5a41c7b2e8"],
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
        [EXPECTED_INDEXES[0], replace(EXPECTED_INDEXES[1], table_schema="other_schema")],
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
            ["9d5a41c7b2e8"],
            indexes,
        )
