import os
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, event, func, or_, select, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Mapper, Session, sessionmaker

from app.models import (
    Category,
    InventoryMovement,
    Product,
    SalesOrder,
    User,
    UserRole,
)
from app.models.sales_order import SalesOrderItem, SalesOrderStatus
from app.schemas.inventory_movements import (
    AdjustmentDirection,
    MovementCreate,
    MovementOperation,
    StockAdjustmentCreate,
)
from app.services.inventory_movements import (
    record_movement,
    record_stock_adjustment,
)
from app.services.sales_orders import confirm_sales_order


pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"),
    reason="PostgreSQL transaction tests require TEST_DATABASE_URL.",
)


class PostgreSQLTestData:
    def __init__(self, engine: Engine) -> None:
        self.sessions: sessionmaker[Session] = sessionmaker(
            bind=engine,
            autoflush=False,
            expire_on_commit=False,
        )
        self.user_ids: set[int] = set()
        self.product_ids: set[int] = set()
        self.order_ids: set[int] = set()
        self.category_ids: set[int] = set()

    def create_user(self) -> User:
        suffix = uuid4().hex
        user = User(
            full_name="PostgreSQL transaction test",
            username=f"pgtest-{suffix}",
            email=f"pgtest-{suffix}@example.test",
            hashed_password="not-a-real-password-hash",
            role=UserRole.ADMIN,
        )
        with self.sessions.begin() as session:
            session.add(user)
            session.flush()
            self.user_ids.add(user.id)
        return user

    def create_product(self, *, quantity: int) -> Product:
        suffix = uuid4().hex
        with self.sessions.begin() as session:
            category = Category(name=f"PostgreSQL test category {suffix}")
            session.add(category)
            session.flush()
            product = Product(
                name=f"PostgreSQL transaction test {suffix}",
                sku=f"PG-{suffix}",
                legacy_category=category.name,
                category_id=category.id,
                cost_price=Decimal("1.00"),
                selling_price=Decimal("2.00"),
                quantity_on_hand=quantity,
            )
            session.add(product)
            session.flush()
            self.category_ids.add(category.id)
            self.product_ids.add(product.id)
        return product

    def create_order(
        self,
        *,
        creator_id: int,
        lines: list[tuple[Product, int]],
    ) -> SalesOrder:
        order = SalesOrder(
            order_number=f"PG-{uuid4().hex}",
            created_by=creator_id,
            status=SalesOrderStatus.DRAFT.value,
            items=[
                SalesOrderItem(
                    product_id=product.id,
                    product_name_snapshot=product.name,
                    product_sku_snapshot=product.sku,
                    quantity=quantity,
                )
                for product, quantity in lines
            ],
        )
        with self.sessions.begin() as session:
            session.add(order)
            session.flush()
            self.order_ids.add(order.id)
        return order

    def cleanup(self) -> None:
        with self.sessions.begin() as session:
            movement_filters = []
            if self.product_ids:
                movement_filters.append(
                    InventoryMovement.product_id.in_(self.product_ids)
                )
            if self.user_ids:
                movement_filters.append(
                    InventoryMovement.user_id.in_(self.user_ids)
                )
            if self.order_ids:
                movement_filters.append(
                    (InventoryMovement.sales_order_id.in_(self.order_ids))
                    | (
                        (InventoryMovement.reference_type == "INTERNAL_SALES_ORDER")
                        & InventoryMovement.reference_id.in_(self.order_ids)
                    )
                )
            if movement_filters:
                session.execute(
                    delete(InventoryMovement).where(or_(*movement_filters))
                )

            if self.order_ids:
                session.execute(
                    delete(SalesOrderItem).where(
                        SalesOrderItem.order_id.in_(self.order_ids)
                    )
                )
                session.execute(
                    delete(SalesOrder).where(SalesOrder.id.in_(self.order_ids))
                )
            if self.product_ids:
                session.execute(
                    delete(Product).where(Product.id.in_(self.product_ids))
                )
            if self.category_ids:
                session.execute(
                    delete(Category).where(Category.id.in_(self.category_ids))
                )
            if self.user_ids:
                session.execute(delete(User).where(User.id.in_(self.user_ids)))


@pytest.fixture
def postgres_data(
    postgres_test_engine: Engine,
) -> Iterator[PostgreSQLTestData]:
    data = PostgreSQLTestData(postgres_test_engine)
    try:
        yield data
    finally:
        data.cleanup()


def _fail_after_product_update(
    product_ids: set[int],
    triggered: list[int],
) -> Callable[[Mapper[Product], Connection, Product], None]:
    def fail_after_update(
        _: Mapper[Product],
        connection: Connection,
        product: Product,
    ) -> None:
        if product.id in product_ids and not triggered:
            triggered.append(product.id)
            connection.execute(
                text("""
                    INSERT INTO public.inventory_movements
                        (product_id, movement_type, quantity)
                    VALUES (:product_id, 'OUT', 0)
                """),
                {"product_id": product.id},
            )

    return fail_after_update


def test_postgres_movement_commit_persists_stock_and_ledger(
    postgres_data: PostgreSQLTestData,
) -> None:
    actor = postgres_data.create_user()
    product = postgres_data.create_product(quantity=6)

    with postgres_data.sessions() as session:
        movement = record_movement(
            session,
            MovementCreate(
                product_id=product.id,
                movement_type=MovementOperation.IN,
                quantity=3,
            ),
            actor,
        )
        movement_id = movement.id

    with postgres_data.sessions() as verification:
        saved_product = verification.get(Product, product.id)
        saved_movement = verification.get(InventoryMovement, movement_id)
        assert saved_product is not None
        assert saved_product.quantity_on_hand == 9
        assert saved_movement is not None
        assert saved_movement.product_id == product.id
        assert saved_movement.quantity == 3
        assert saved_movement.movement_type == "IN"
        assert saved_movement.quantity_before == 6
        assert saved_movement.quantity_after == 9


def test_postgres_movement_failure_rolls_back_executed_stock_update(
    postgres_data: PostgreSQLTestData,
) -> None:
    actor = postgres_data.create_user()
    product = postgres_data.create_product(quantity=8)
    triggered: list[int] = []
    listener = _fail_after_product_update({product.id}, triggered)
    event.listen(Product, "after_update", listener)
    try:
        with postgres_data.sessions() as session:
            with pytest.raises(HTTPException) as error:
                record_movement(
                    session,
                    MovementCreate(
                        product_id=product.id,
                        movement_type=MovementOperation.OUT,
                        quantity=3,
                    ),
                    actor,
                )
    finally:
        event.remove(Product, "after_update", listener)

    assert triggered == [product.id]
    assert error.value.status_code == 409
    assert error.value.detail["code"] == "MOVEMENT_CONFLICT"
    with postgres_data.sessions() as verification:
        assert verification.get(Product, product.id).quantity_on_hand == 8
        assert verification.scalar(
            select(func.count())
            .select_from(InventoryMovement)
            .where(InventoryMovement.product_id == product.id)
        ) == 0


def test_postgres_order_confirmation_commits_stock_and_movements_together(
    postgres_data: PostgreSQLTestData,
) -> None:
    actor = postgres_data.create_user()
    first = postgres_data.create_product(quantity=7)
    second = postgres_data.create_product(quantity=6)
    order = postgres_data.create_order(
        creator_id=actor.id,
        lines=[(first, 2), (second, 4)],
    )

    with postgres_data.sessions() as session:
        confirmer = session.get(User, actor.id)
        assert confirmer is not None
        confirm_sales_order(session, order.id, confirmer)

    with postgres_data.sessions() as verification:
        saved_order = verification.get(SalesOrder, order.id)
        assert saved_order is not None
        assert saved_order.status == SalesOrderStatus.CONFIRMED.value
        assert saved_order.confirmed_by == actor.id
        assert saved_order.confirmed_at is not None
        assert verification.get(Product, first.id).quantity_on_hand == 5
        assert verification.get(Product, second.id).quantity_on_hand == 2
        movements = verification.scalars(
            select(InventoryMovement)
            .where(
                InventoryMovement.reference_type == "INTERNAL_SALES_ORDER",
                InventoryMovement.reference_id == order.id,
            )
            .order_by(InventoryMovement.product_id)
        ).all()
        assert len(movements) == 2
        assert {movement.product_id for movement in movements} == {
            first.id,
            second.id,
        }
        assert {movement.quantity for movement in movements} == {2, 4}
        assert all(movement.user_id == actor.id for movement in movements)
        assert all(movement.movement_type == "OUT" for movement in movements)
        assert all(movement.sales_order_id == order.id for movement in movements)
        assert {
            (movement.quantity_before, movement.quantity_after)
            for movement in movements
        } == {(7, 5), (6, 2)}


def test_postgres_failed_confirmation_leaves_no_partial_changes(
    postgres_data: PostgreSQLTestData,
) -> None:
    actor = postgres_data.create_user()
    first = postgres_data.create_product(quantity=7)
    second = postgres_data.create_product(quantity=8)
    order = postgres_data.create_order(
        creator_id=actor.id,
        lines=[(first, 2), (second, 3)],
    )
    triggered: list[int] = []
    listener = _fail_after_product_update(
        {first.id, second.id},
        triggered,
    )
    event.listen(Product, "after_update", listener)
    try:
        with postgres_data.sessions() as session:
            confirmer = session.get(User, actor.id)
            assert confirmer is not None
            with pytest.raises(HTTPException) as error:
                confirm_sales_order(session, order.id, confirmer)
    finally:
        event.remove(Product, "after_update", listener)

    assert triggered
    assert error.value.status_code == 409
    assert error.value.detail["code"] == "SALES_ORDER_CONFLICT"
    with postgres_data.sessions() as verification:
        saved_order = verification.get(SalesOrder, order.id)
        assert saved_order is not None
        assert saved_order.status == SalesOrderStatus.DRAFT.value
        assert saved_order.confirmed_by is None
        assert saved_order.confirmed_at is None
        assert verification.get(Product, first.id).quantity_on_hand == 7
        assert verification.get(Product, second.id).quantity_on_hand == 8
        assert verification.scalar(
            select(func.count())
            .select_from(InventoryMovement)
            .where(
                InventoryMovement.reference_type == "INTERNAL_SALES_ORDER",
                InventoryMovement.reference_id == order.id,
            )
        ) == 0


def test_postgres_concurrent_confirmations_cannot_oversell(
    postgres_data: PostgreSQLTestData,
) -> None:
    actor = postgres_data.create_user()
    product = postgres_data.create_product(quantity=5)
    first_order = postgres_data.create_order(
        creator_id=actor.id,
        lines=[(product, 4)],
    )
    second_order = postgres_data.create_order(
        creator_id=actor.id,
        lines=[(product, 4)],
    )
    barrier = Barrier(2)

    def confirm(order_id: int) -> tuple[str, int, int | None, str | None]:
        with postgres_data.sessions() as session:
            confirmer = session.get(User, actor.id)
            assert confirmer is not None
            backend_pid = session.scalar(text("SELECT pg_backend_pid()"))
            barrier.wait(timeout=15)
            try:
                confirm_sales_order(session, order_id, confirmer)
                return "confirmed", backend_pid, None, None
            except HTTPException as error:
                return (
                    "rejected",
                    backend_pid,
                    error.status_code,
                    error.detail.get("code"),
                )

    with ThreadPoolExecutor(max_workers=2) as executor:
        first_future = executor.submit(confirm, first_order.id)
        second_future = executor.submit(confirm, second_order.id)
        results = [first_future.result(timeout=30), second_future.result(timeout=30)]

    assert len({result[1] for result in results}) == 2
    assert [result[0] for result in results].count("confirmed") == 1
    rejected = next(result for result in results if result[0] == "rejected")
    assert rejected[2:] == (409, "INSUFFICIENT_STOCK")

    with postgres_data.sessions() as verification:
        saved_product = verification.get(Product, product.id)
        assert saved_product is not None
        assert saved_product.quantity_on_hand == 1
        assert saved_product.quantity_on_hand >= 0
        saved_orders = verification.scalars(
            select(SalesOrder).where(
                SalesOrder.id.in_({first_order.id, second_order.id})
            )
        ).all()
        assert sum(
            order.status == SalesOrderStatus.CONFIRMED.value
            for order in saved_orders
        ) == 1
        assert sum(
            order.status == SalesOrderStatus.DRAFT.value
            for order in saved_orders
        ) == 1
        movements = verification.scalars(
            select(InventoryMovement).where(
                InventoryMovement.reference_type == "INTERNAL_SALES_ORDER",
                InventoryMovement.reference_id.in_(
                    {first_order.id, second_order.id}
                ),
            )
        ).all()
        assert len(movements) == 1
        assert movements[0].quantity == 4


def test_postgres_concurrent_adjustments_serialize_and_prevent_negative_stock(
    postgres_data: PostgreSQLTestData,
) -> None:
    actor = postgres_data.create_user()
    product = postgres_data.create_product(quantity=5)
    barrier = Barrier(2)

    def adjust_stock() -> tuple[str, int, int | None, str | None]:
        with postgres_data.sessions() as session:
            manager = session.get(User, actor.id)
            assert manager is not None
            backend_pid = session.scalar(text("SELECT pg_backend_pid()"))
            barrier.wait(timeout=15)
            try:
                record_stock_adjustment(
                    session,
                    StockAdjustmentCreate(
                        product_id=product.id,
                        direction=AdjustmentDirection.DECREASE,
                        quantity=4,
                        reason="Concurrent count correction",
                    ),
                    manager,
                )
                return "adjusted", backend_pid, None, None
            except HTTPException as error:
                return (
                    "rejected",
                    backend_pid,
                    error.status_code,
                    error.detail.get("code"),
                )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: adjust_stock(), range(2)))

    assert len({result[1] for result in results}) == 2
    assert [result[0] for result in results].count("adjusted") == 1
    rejected = next(result for result in results if result[0] == "rejected")
    assert rejected[2:] == (409, "INSUFFICIENT_STOCK")
    with postgres_data.sessions() as verification:
        saved_product = verification.get(Product, product.id)
        assert saved_product is not None
        assert saved_product.quantity_on_hand == 1
        movements = verification.scalars(
            select(InventoryMovement).where(
                InventoryMovement.product_id == product.id
            )
        ).all()
        assert len(movements) == 1
        assert movements[0].quantity_before == 5
        assert movements[0].quantity_after == 1
