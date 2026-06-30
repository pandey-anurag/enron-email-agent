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
    ship_country TEXT,
    partition TEXT NOT NULL DEFAULT 'observed'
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
    total_cost REAL,
    partition TEXT NOT NULL DEFAULT 'observed'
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
    referenced_file_ids TEXT,
    partition TEXT NOT NULL DEFAULT 'observed'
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

-- Enron mail server tables
CREATE TABLE IF NOT EXISTS mail_folders (
    id TEXT PRIMARY KEY,
    mailbox TEXT NOT NULL,       -- e.g. "jeff.skilling"
    name TEXT NOT NULL,          -- e.g. "INBOX", "Sent Items"
    full_path TEXT NOT NULL UNIQUE  -- e.g. "skilling-j/inbox"
);

CREATE TABLE IF NOT EXISTS mail_messages (
    id TEXT PRIMARY KEY,
    message_id TEXT,             -- RFC 2822 Message-ID header
    folder_id TEXT NOT NULL REFERENCES mail_folders(id),
    from_addr TEXT,
    to_addrs TEXT,               -- JSON array of addresses
    cc_addrs TEXT,               -- JSON array of addresses
    subject TEXT,
    date TEXT,
    body TEXT,
    is_read INTEGER NOT NULL DEFAULT 0,
    thread_id TEXT               -- In-Reply-To or Message-ID for threading
);

-- FTS5 full-text index over subject, body, and sender
CREATE VIRTUAL TABLE IF NOT EXISTS mail_messages_fts USING fts5(
    subject, body, from_addr,
    content=mail_messages,
    content_rowid=rowid
);

-- Keep FTS5 in sync with mail_messages
CREATE TRIGGER IF NOT EXISTS mail_messages_ai
AFTER INSERT ON mail_messages BEGIN
    INSERT INTO mail_messages_fts(rowid, subject, body, from_addr)
    VALUES (new.rowid, new.subject, new.body, new.from_addr);
END;

CREATE TRIGGER IF NOT EXISTS mail_messages_ad
AFTER DELETE ON mail_messages BEGIN
    INSERT INTO mail_messages_fts(mail_messages_fts, rowid, subject, body, from_addr)
    VALUES ('delete', old.rowid, old.subject, old.body, old.from_addr);
END;

CREATE TRIGGER IF NOT EXISTS mail_messages_au
AFTER UPDATE ON mail_messages BEGIN
    INSERT INTO mail_messages_fts(mail_messages_fts, rowid, subject, body, from_addr)
    VALUES ('delete', old.rowid, old.subject, old.body, old.from_addr);
    INSERT INTO mail_messages_fts(rowid, subject, body, from_addr)
    VALUES (new.rowid, new.subject, new.body, new.from_addr);
END;
