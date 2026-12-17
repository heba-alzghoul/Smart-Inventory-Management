from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import app.db.session as database_session
from app.db.session import create_db_engine
from app.db.base import Base
from app.models import (
    Category,
    InventoryMovement,
    Product,
    SalesOrder,
    Supplier,
    UserRole,
)


def test_user_model_metadata_has_required_columns_and_constraints() -> None:
    users = Base.metadata.tables["users"]

    assert {
        "id",
        "full_name",
        "username",
        "email",
        "hashed_password",
        "role",
        "is_active",
        "created_at",
        "updated_at",
    } == set(users.columns.keys())
    assert UserRole.ADMIN.value == "ADMIN"
    assert UserRole.INVENTORY_MANAGER.value == "INVENTORY_MANAGER"
    assert UserRole.EMPLOYEE.value == "EMPLOYEE"
    assert users.c.role.type.enums == [
        "ADMIN",
        "INVENTORY_MANAGER",
        "EMPLOYEE",
    ]
    assert {index.name for index in users.indexes} >= {
        "uq_users_username_ci",
        "uq_users_email_ci",
    }
    assert {
        str(index.expressions[0].compile(compile_kwargs={"literal_binds": True}))
        for index in users.indexes
    } >= {"lower(username)", "lower(email)"}
    assert users.c.created_at.type.timezone
    assert users.c.id.identity is not None
    assert users.c.id.identity.always
    assert users.c.is_active.server_default is not None
    assert users.c.created_at.server_default is not None
    assert users.c.updated_at.onupdate is not None


def test_product_model_metadata_has_required_columns_and_constraints() -> None:
    products = Base.metadata.tables["products"]

    assert {
        "id",
        "name",
        "sku",
        "description",
        "category",
        "category_id",
        "supplier_id",
        "cost_price",
        "selling_price",
        "quantity_on_hand",
        "minimum_stock_level",
        "qr_token",
        "is_active",
        "created_at",
        "updated_at",
    } == set(products.columns.keys())
    assert products.c.id.identity is not None
    assert products.c.id.identity.always
    assert products.c.name.type.length == 200
    assert products.c.sku.type.length == 100
    assert products.c.category.type.length == 100
    assert not products.c.category.nullable
    assert not products.c.category_id.nullable
    assert products.c.supplier_id.nullable
    assert products.c.description.nullable
    assert products.c.cost_price.type.precision == 12
    assert products.c.cost_price.type.scale == 2
    assert products.c.selling_price.type.precision == 12
    assert products.c.selling_price.type.scale == 2
    assert products.c.created_at.type.timezone
    assert products.c.updated_at.type.timezone
    assert products.c.quantity_on_hand.default.arg == 0
    assert products.c.minimum_stock_level.default.arg == 0
    assert products.c.qr_token.default is not None
    assert products.c.is_active.default.arg is True
    assert products.c.created_at.server_default is not None
    assert products.c.updated_at.onupdate is not None
    assert {index.name for index in products.indexes} >= {
        "uq_products_sku_ci",
        "uq_products_qr_token",
        "ix_products_category_id",
        "ix_products_supplier_id",
    }
    assert {
        constraint.name: (
            constraint.elements[0].target_fullname,
            constraint.ondelete,
        )
        for constraint in products.foreign_key_constraints
    } == {
        "fk_products_category": ("categories.id", "RESTRICT"),
        "fk_products_supplier": ("suppliers.id", "RESTRICT"),
    }
    assert {
        str(index.expressions[0].compile(compile_kwargs={"literal_binds": True}))
        for index in products.indexes
        if index.name == "uq_products_sku_ci"
    } == {"lower(sku)"}
    assert {
        constraint.name for constraint in products.constraints
    } >= {
        "chk_products_cost_price",
        "chk_products_selling_price",
        "ck_products_quantity_on_hand_nonnegative",
        "ck_products_minimum_stock_level_nonnegative",
    }
    product_checks = {
        constraint.name: str(constraint.sqltext)
        for constraint in products.constraints
        if constraint.name and constraint.__class__.__name__ == "CheckConstraint"
    }
    assert product_checks["chk_products_cost_price"] == "cost_price >= 0"
    assert product_checks["chk_products_selling_price"] == "selling_price >= 0"
    assert Product.__table__ is products
    assert Product.__mapper__.attrs["category"].mapper.class_ is Category
    assert Product.__mapper__.attrs["supplier"].mapper.class_ is Supplier
    assert Category.__mapper__.attrs["products"].mapper.class_ is Product
    assert Supplier.__mapper__.attrs["products"].mapper.class_ is Product
    assert not Product.category.property.cascade.delete
    assert not Product.supplier.property.cascade.delete
    assert not Category.products.property.cascade.delete
    assert not Supplier.products.property.cascade.delete


def test_category_model_maps_existing_table_and_preserves_metadata() -> None:
    categories = Base.metadata.tables["categories"]

    assert {
        "id",
        "name",
        "description",
        "created_at",
        "is_active",
        "updated_at",
    } == set(categories.columns.keys())
    assert Category.__table__ is categories
    assert categories.c.id.type.python_type is int
    assert categories.c.id.identity is not None
    assert categories.c.id.identity.always
    assert categories.c.name.type.length == 100
    assert not categories.c.name.nullable
    assert categories.c.description.nullable
    assert categories.c.created_at.type.timezone is False
    assert categories.c.created_at.nullable
    assert categories.c.created_at.server_default is not None
    assert not categories.c.is_active.nullable
    assert categories.c.is_active.server_default is not None
    assert categories.c.is_active.default.arg is True
    assert categories.c.updated_at.type.timezone is False
    assert not categories.c.updated_at.nullable
    assert categories.c.updated_at.server_default is not None
    assert categories.c.updated_at.onupdate is not None
    name_constraints = {
        constraint.name: tuple(column.name for column in constraint.columns)
        for constraint in categories.constraints
        if constraint.__class__.__name__ == "UniqueConstraint"
    }
    assert name_constraints["categories_name_key"] == ("name",)


def test_supplier_model_maps_existing_table_without_name_uniqueness() -> None:
    suppliers = Base.metadata.tables["suppliers"]

    assert {
        "id",
        "name",
        "contact_person",
        "email",
        "phone",
        "address",
        "is_active",
        "created_at",
        "updated_at",
    } == set(suppliers.columns.keys())
    assert Supplier.__table__ is suppliers
    assert suppliers.c.id.type.python_type is int
    assert suppliers.c.id.identity is not None
    assert suppliers.c.id.identity.always
    assert suppliers.c.name.type.length == 150
    assert not suppliers.c.name.nullable
    assert suppliers.c.contact_person.type.length == 100
    assert suppliers.c.contact_person.nullable
    assert suppliers.c.email.type.length == 255
    assert suppliers.c.email.nullable
    assert suppliers.c.phone.type.length == 30
    assert suppliers.c.phone.nullable
    assert suppliers.c.address.nullable
    assert suppliers.c.is_active.nullable
    assert suppliers.c.is_active.server_default is not None
    assert suppliers.c.created_at.type.timezone is False
    assert suppliers.c.created_at.nullable
    assert suppliers.c.created_at.server_default is not None
    assert suppliers.c.updated_at.type.timezone is False
    assert not suppliers.c.updated_at.nullable
    assert suppliers.c.updated_at.server_default is not None
    assert suppliers.c.updated_at.onupdate is not None
    assert not any(
        constraint.__class__.__name__ == "UniqueConstraint"
        and "name" in {column.name for column in constraint.columns}
        for constraint in suppliers.constraints
    )
    assert not any(
        index.unique and "name" in {column.name for column in index.columns}
        for index in suppliers.indexes
    )


def test_models_register_existing_category_and_supplier_tables_once() -> None:
    assert Base.metadata.tables["categories"] is Category.__table__
    assert Base.metadata.tables["suppliers"] is Supplier.__table__
    assert sum(
        table.name == "categories" for table in Base.metadata.sorted_tables
    ) == 1
    assert sum(
        table.name == "suppliers" for table in Base.metadata.sorted_tables
    ) == 1


def test_inventory_movement_metadata_has_expected_indexes() -> None:
    movements = Base.metadata.tables["inventory_movements"]
    indexes = {
        index.name: tuple(column.name for column in index.columns)
        for index in movements.indexes
    }

    assert indexes["idx_inventory_movements_product_date"] == (
        "product_id",
        "created_at",
    )
    assert indexes["idx_inventory_movements_user_id"] == ("user_id",)
    assert indexes["idx_inventory_movements_type_date"] == (
        "movement_type",
        "created_at",
    )
    assert indexes["idx_inventory_movements_sales_order_id"] == (
        "sales_order_id",
    )
    assert indexes["uq_inventory_movements_sales_order_product"] == (
        "sales_order_id",
        "product_id",
    )
    unique_order_product = next(
        index
        for index in movements.indexes
        if index.name == "uq_inventory_movements_sales_order_product"
    )
    assert unique_order_product.unique
    assert str(
        unique_order_product.dialect_options["postgresql"]["where"]
    ) == "sales_order_id IS NOT NULL"


def test_inventory_movement_metadata_preserves_nullable_legacy_snapshots() -> None:
    movements = Base.metadata.tables["inventory_movements"]

    assert movements.c.quantity_before.nullable
    assert movements.c.quantity_after.nullable
    assert movements.c.sales_order_id.nullable
    assert {
        constraint.name for constraint in movements.constraints
    } >= {
        "chk_movement_quantity",
        "chk_movement_type",
        "ck_inventory_movements_snapshot_pair",
        "ck_inventory_movements_snapshot_delta",
        "ck_inventory_movements_adjustment_reason",
        "ck_inventory_movements_sales_order_type",
        "fk_inventory_movements_sales_order",
    }

    sales_order_fk = next(
        constraint
        for constraint in movements.foreign_key_constraints
        if constraint.name == "fk_inventory_movements_sales_order"
    )
    assert [element.target_fullname for element in sales_order_fk.elements] == [
        "internal_sales_orders.id"
    ]
    assert sales_order_fk.ondelete == "RESTRICT"
    assert InventoryMovement.sales_order.property.mapper.class_ is SalesOrder
    assert SalesOrder.inventory_movements.property.mapper.class_ is InventoryMovement
    assert not SalesOrder.inventory_movements.property.cascade.delete
    assert SalesOrder.inventory_movements.property.passive_deletes == "all"


def test_product_defaults_and_qr_token_are_generated() -> None:
    engine = create_engine("sqlite+pysqlite://")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            category = Category(name="General")
            session.add(category)
            session.flush()
            product = Product(
                name="Widget",
                sku="WIDGET-1",
                legacy_category="General",
                category_id=category.id,
                cost_price=10,
                selling_price=15,
            )
            session.add(product)
            session.commit()

            assert product.quantity_on_hand == 0
            assert product.minimum_stock_level == 0
            assert product.is_active is True
            assert str(UUID(product.qr_token)) == product.qr_token
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("cost_price", -1),
        ("selling_price", -1),
        ("quantity_on_hand", -1),
        ("minimum_stock_level", -1),
    ],
)
def test_product_rejects_negative_values(field: str, value: int) -> None:
    engine = create_engine("sqlite+pysqlite://")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            category = Category(name="General")
            session.add(category)
            session.flush()
            product = Product(
                name="Widget",
                sku="WIDGET-1",
                legacy_category="General",
                category_id=category.id,
                cost_price=10,
                selling_price=15,
            )
            setattr(product, field, value)
            session.add(product)
            with pytest.raises(IntegrityError):
                session.commit()
    finally:
        engine.dispose()


def test_product_sku_is_unique_case_insensitively() -> None:
    engine = create_engine("sqlite+pysqlite://")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            category = Category(name="General")
            session.add(category)
            session.flush()
            session.add_all(
                [
                    Product(
                        name="Widget",
                        sku="WIDGET-1",
                        legacy_category="General",
                        category_id=category.id,
                        cost_price=10,
                        selling_price=15,
                    ),
                    Product(
                        name="Duplicate Widget",
                        sku="widget-1",
                        legacy_category="General",
                        category_id=category.id,
                        cost_price=10,
                        selling_price=15,
                    ),
                ]
            )
            with pytest.raises(IntegrityError):
                session.commit()
    finally:
        engine.dispose()


def test_product_qr_token_is_unique() -> None:
    engine = create_engine("sqlite+pysqlite://")
    try:
        Base.metadata.create_all(engine)
        qr_token = str(uuid4())
        with Session(engine) as session:
            category = Category(name="General")
            session.add(category)
            session.flush()
            session.add_all(
                [
                    Product(
                        name="Widget",
                        sku="WIDGET-1",
                        legacy_category="General",
                        category_id=category.id,
                        cost_price=10,
                        selling_price=15,
                        qr_token=qr_token,
                    ),
                    Product(
                        name="Other Widget",
                        sku="WIDGET-2",
                        legacy_category="General",
                        category_id=category.id,
                        cost_price=10,
                        selling_price=15,
                        qr_token=qr_token,
                    ),
                ]
            )
            with pytest.raises(IntegrityError):
                session.commit()
    finally:
        engine.dispose()


def test_engine_requires_configured_postgresql_url() -> None:
    with pytest.raises(RuntimeError, match="DATABASE_URL") as error:
        create_db_engine(
            "postgresql+psycopg://<user>:<password>@localhost:5432/smart_inventory-db"
        )

    assert "<user>" not in str(error.value)
    assert "<password>" not in str(error.value)


def test_engine_uses_safe_postgresql_connection_options() -> None:
    engine = create_db_engine(
        "postgresql+psycopg://test-user:test-password@localhost:5432/"
        "smart_inventory-db"
    )
    try:
        assert engine.dialect.name == "postgresql"
        assert engine.hide_parameters
    finally:
        engine.dispose()


def test_database_dependency_closes_the_session(monkeypatch) -> None:
    class TrackedSession:
        closed = False

        def __enter__(self):
            return self

        def __exit__(self, *arguments):
            assert len(arguments) == 3
            self.closed = True

    session = TrackedSession()

    def session_factory(**kwargs):
        assert "bind" in kwargs
        return session

    monkeypatch.setattr(database_session, "get_engine", lambda: object())
    monkeypatch.setattr(database_session, "SessionLocal", session_factory)

    dependency = database_session.get_db()
    assert next(dependency) is session
    dependency.close()

    assert session.closed
