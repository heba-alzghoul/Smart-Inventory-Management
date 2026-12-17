from pydantic import BaseModel


class DashboardSummary(BaseModel):
    active_product_count: int
    active_category_count: int
    active_supplier_count: int
    low_stock_product_count: int
    total_inventory_quantity: int


class LowStockProduct(BaseModel):
    product_id: int
    name: str
    sku: str
    category_id: int
    category_name: str
    supplier_id: int | None
    supplier_name: str | None
    quantity_on_hand: int
    minimum_stock_level: int


class LowStockProductPage(BaseModel):
    items: list[LowStockProduct]
    page: int
    page_size: int
    total: int


class DashboardResponse(BaseModel):
    summary: DashboardSummary
    low_stock_products: LowStockProductPage
