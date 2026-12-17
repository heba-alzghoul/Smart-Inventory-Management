from fastapi import APIRouter

from app.api.v1.routes.auth import router as auth_router
from app.api.v1.routes.categories import router as categories_router
from app.api.v1.routes.dashboard import router as dashboard_router
from app.api.v1.routes.forecasts import router as forecasts_router
from app.api.v1.routes.health import router as health_router
from app.api.v1.routes.inventory_movements import router as inventory_movements_router
from app.api.v1.routes.products import router as products_router
from app.api.v1.routes.sales_orders import router as sales_orders_router
from app.api.v1.routes.suppliers import router as suppliers_router
from app.api.v1.routes.users import router as users_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(categories_router)
api_router.include_router(suppliers_router)
api_router.include_router(dashboard_router)
api_router.include_router(forecasts_router)
api_router.include_router(products_router)
api_router.include_router(inventory_movements_router)
api_router.include_router(sales_orders_router)
api_router.include_router(users_router)
