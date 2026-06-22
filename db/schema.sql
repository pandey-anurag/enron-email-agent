CREATE TABLE IF NOT EXISTS files (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    type TEXT NOT NULL,
    path TEXT NOT NULL UNIQUE,
    date TEXT,
    size_bytes INTEGER,
    tags TEXT,
    parsed_text TEXT
);

CREATE TABLE IF NOT EXISTS orders (
    order_id INTEGER PRIMARY KEY,
    customer_id TEXT,
    employee_id INTEGER,
    order_date TEXT,
    required_date TEXT,
    shipped_date TEXT,
    ship_via INTEGER,
    freight REAL,
    ship_name TEXT,
    ship_address TEXT,
    ship_city TEXT,
    ship_country TEXT
);

CREATE TABLE IF NOT EXISTS order_details (
    order_id INTEGER,
    product_id INTEGER,
    unit_price REAL,
    quantity INTEGER,
    discount REAL,
    PRIMARY KEY (order_id, product_id)
);

CREATE TABLE IF NOT EXISTS products (
    product_id INTEGER PRIMARY KEY,
    product_name TEXT,
    supplier_id INTEGER,
    unit_price REAL,
    units_in_stock INTEGER,
    discontinued INTEGER
);

CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id INTEGER PRIMARY KEY,
    company_name TEXT,
    contact_name TEXT,
    country TEXT,
    phone TEXT
);

CREATE TABLE IF NOT EXISTS customers (
    customer_id TEXT PRIMARY KEY,
    company_name TEXT,
    contact_name TEXT,
    city TEXT,
    country TEXT,
    phone TEXT
);

CREATE TABLE IF NOT EXISTS shippers (
    shipper_id INTEGER PRIMARY KEY,
    company_name TEXT,
    phone TEXT
);

CREATE TABLE IF NOT EXISTS shipments (
    shipment_id TEXT PRIMARY KEY,
    origin TEXT,
    destination TEXT,
    carrier_name TEXT,
    shipping_mode TEXT,
    status TEXT,
    delay_days REAL,
    order_date TEXT,
    ship_date TEXT,
    delivery_date TEXT,
    product_category TEXT,
    quantity INTEGER,
    total_cost REAL
);

CREATE TABLE IF NOT EXISTS bills_of_lading (
    bol_id TEXT PRIMARY KEY,
    shipper TEXT,
    consignee TEXT,
    cargo_description TEXT,
    port_of_lading TEXT,
    port_of_unlading TEXT,
    weight_kg REAL,
    file_id TEXT REFERENCES files(id)
);

CREATE TABLE IF NOT EXISTS email_index (
    id TEXT PRIMARY KEY,
    file_id TEXT REFERENCES files(id),
    sender TEXT,
    recipients TEXT,
    subject TEXT,
    date TEXT,
    thread_id TEXT,
    referenced_order_ids TEXT,
    referenced_file_ids TEXT
);

CREATE TABLE IF NOT EXISTS chat_threads (
    id TEXT PRIMARY KEY,
    file_id TEXT REFERENCES files(id),
    participants TEXT,
    topic TEXT,
    message_count INTEGER,
    start_date TEXT,
    end_date TEXT
);
