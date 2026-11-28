CREATE TABLE roles (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name VARCHAR(50) UNIQUE NOT NULL,
    description TEXT
);

CREATE TABLE categories (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name VARCHAR(100) UNIQUE NOT NULL,
    description TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE suppliers (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name VARCHAR(150) NOT NULL,
    contact_person VARCHAR(100),
    email VARCHAR(255),
    phone VARCHAR(30),
    address TEXT,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE users (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    role_id BIGINT NOT NULL,
    full_name VARCHAR(150) NOT NULL,
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_users_role
        FOREIGN KEY (role_id)
        REFERENCES roles(id)
);

CREATE TABLE products (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    category_id BIGINT NOT NULL,

    sku VARCHAR(100) UNIQUE NOT NULL,
    name VARCHAR(200) NOT NULL,
    description TEXT,

    selling_price NUMERIC(12, 2) NOT NULL,
    cost_price NUMERIC(12, 2) NOT NULL,

    current_stock INTEGER NOT NULL DEFAULT 0,
    minimum_stock INTEGER NOT NULL DEFAULT 5,

    is_active BOOLEAN DEFAULT TRUE,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_products_category
        FOREIGN KEY (category_id)
        REFERENCES categories(id),

    CONSTRAINT chk_products_selling_price
        CHECK (selling_price >= 0),

    CONSTRAINT chk_products_cost_price
        CHECK (cost_price >= 0),

    CONSTRAINT chk_products_current_stock
        CHECK (current_stock >= 0),

    CONSTRAINT chk_products_minimum_stock
        CHECK (minimum_stock >= 0)
);

CREATE TABLE external_integrations (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    name VARCHAR(100) NOT NULL,
    platform VARCHAR(50) NOT NULL,

    api_base_url TEXT,

    is_active BOOLEAN DEFAULT TRUE,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE integration_events (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    integration_id BIGINT NOT NULL,

    external_event_id VARCHAR(255) NOT NULL,
    event_type VARCHAR(100) NOT NULL,

    payload JSONB,

    processing_status VARCHAR(30) NOT NULL DEFAULT 'RECEIVED',

    received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    processed_at TIMESTAMP,
    error_message TEXT,

    CONSTRAINT fk_events_integration
        FOREIGN KEY (integration_id)
        REFERENCES external_integrations(id),

    CONSTRAINT uq_integration_event
        UNIQUE (integration_id, external_event_id),

    CONSTRAINT chk_event_status
        CHECK (
            processing_status IN (
                'RECEIVED',
                'PROCESSING',
                'PROCESSED',
                'FAILED'
            )
        )
);

CREATE TABLE sales_orders (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    integration_id BIGINT NOT NULL,
    external_order_id VARCHAR(255) NOT NULL,

    customer_name VARCHAR(150),
    customer_email VARCHAR(255),

    total_amount NUMERIC(12, 2) NOT NULL DEFAULT 0,

    order_status VARCHAR(30) NOT NULL DEFAULT 'PENDING',
    payment_status VARCHAR(30) NOT NULL DEFAULT 'PENDING',

    received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    processed_at TIMESTAMP,

    CONSTRAINT fk_sales_orders_integration
        FOREIGN KEY (integration_id)
        REFERENCES external_integrations(id),

    CONSTRAINT uq_external_order
        UNIQUE (integration_id, external_order_id),

    CONSTRAINT chk_sales_order_total
        CHECK (total_amount >= 0),

    CONSTRAINT chk_sales_order_status
        CHECK (
            order_status IN (
                'PENDING',
                'ACCEPTED',
                'PROCESSING',
                'SHIPPED',
                'DELIVERED',
                'CANCELLED'
            )
        ),

    CONSTRAINT chk_sales_payment_status
        CHECK (
            payment_status IN (
                'PENDING',
                'PAID',
                'FAILED',
                'REFUNDED'
            )
        )
);

CREATE TABLE sales_order_items (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    order_id BIGINT NOT NULL,
    product_id BIGINT NOT NULL,

    quantity INTEGER NOT NULL,
    unit_price NUMERIC(12, 2) NOT NULL,

    subtotal NUMERIC(12, 2)
        GENERATED ALWAYS AS (quantity * unit_price) STORED,

    CONSTRAINT fk_order_items_order
        FOREIGN KEY (order_id)
        REFERENCES sales_orders(id),

    CONSTRAINT fk_order_items_product
        FOREIGN KEY (product_id)
        REFERENCES products(id),

    CONSTRAINT chk_order_item_quantity
        CHECK (quantity > 0),

    CONSTRAINT chk_order_item_price
        CHECK (unit_price >= 0)
);

CREATE TABLE purchase_orders (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    supplier_id BIGINT NOT NULL,
    created_by BIGINT NOT NULL,

    order_date DATE DEFAULT CURRENT_DATE,
    expected_delivery_date DATE,

    status VARCHAR(30) NOT NULL DEFAULT 'DRAFT',

    total_amount NUMERIC(12, 2) NOT NULL DEFAULT 0,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_purchase_orders_supplier
        FOREIGN KEY (supplier_id)
        REFERENCES suppliers(id),

    CONSTRAINT fk_purchase_orders_user
        FOREIGN KEY (created_by)
        REFERENCES users(id),

    CONSTRAINT chk_purchase_order_status
        CHECK (
            status IN (
                'DRAFT',
                'ORDERED',
                'PARTIALLY_RECEIVED',
                'RECEIVED',
                'CANCELLED'
            )
        ),

    CONSTRAINT chk_purchase_order_total
        CHECK (total_amount >= 0),

    CONSTRAINT chk_expected_delivery_date
        CHECK (
            expected_delivery_date IS NULL
            OR expected_delivery_date >= order_date
        )
);

CREATE TABLE purchase_order_items (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    purchase_order_id BIGINT NOT NULL,
    product_id BIGINT NOT NULL,

    quantity_ordered INTEGER NOT NULL,
    quantity_received INTEGER NOT NULL DEFAULT 0,

    unit_cost NUMERIC(12, 2) NOT NULL,

    subtotal NUMERIC(12, 2)
        GENERATED ALWAYS AS (quantity_ordered * unit_cost) STORED,

    CONSTRAINT fk_purchase_items_order
        FOREIGN KEY (purchase_order_id)
        REFERENCES purchase_orders(id),

    CONSTRAINT fk_purchase_items_product
        FOREIGN KEY (product_id)
        REFERENCES products(id),

    CONSTRAINT chk_quantity_ordered
        CHECK (quantity_ordered > 0),

    CONSTRAINT chk_quantity_received
        CHECK (
            quantity_received >= 0
            AND quantity_received <= quantity_ordered
        ),

    CONSTRAINT chk_purchase_item_cost
        CHECK (unit_cost >= 0),

    CONSTRAINT uq_purchase_order_product
        UNIQUE (purchase_order_id, product_id)
);

CREATE TABLE inventory_movements (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    product_id BIGINT NOT NULL,
    user_id BIGINT,

    movement_type VARCHAR(30) NOT NULL,
    quantity INTEGER NOT NULL,

    reference_type VARCHAR(50),
    reference_id BIGINT,

    notes TEXT,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_movements_product
        FOREIGN KEY (product_id)
        REFERENCES products(id),

    CONSTRAINT fk_movements_user
        FOREIGN KEY (user_id)
        REFERENCES users(id),

    CONSTRAINT chk_movement_quantity
        CHECK (quantity > 0),

    CONSTRAINT chk_movement_type
        CHECK (
            movement_type IN (
                'IN',
                'OUT',
                'RETURN',
                'ADJUSTMENT_IN',
                'ADJUSTMENT_OUT'
            )
        )
);

CREATE TABLE stock_alerts (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    product_id BIGINT NOT NULL,

    current_stock INTEGER NOT NULL,
    minimum_stock INTEGER NOT NULL,

    alert_status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP,

    CONSTRAINT fk_stock_alerts_product
        FOREIGN KEY (product_id)
        REFERENCES products(id),

    CONSTRAINT chk_alert_current_stock
        CHECK (current_stock >= 0),

    CONSTRAINT chk_alert_minimum_stock
        CHECK (minimum_stock >= 0),

    CONSTRAINT chk_alert_status
        CHECK (
            alert_status IN ('ACTIVE', 'RESOLVED')
        )
);