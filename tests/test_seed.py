import sqlite3
import pytest
from pathlib import Path


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    monkeypatch.setattr("db.database.DB_PATH", db_path)
    return db_path


def test_init_db_creates_all_tables(tmp_db):
    from db.database import init_db, get_connection
    init_db()
    conn = get_connection()
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    expected = {
        "files", "orders", "order_details", "products", "suppliers",
        "customers", "shippers", "shipments", "bills_of_lading",
        "email_index", "chat_threads"
    }
    assert expected.issubset(tables)
    conn.close()


@pytest.fixture
def northwind_fixture(tmp_path):
    orders_csv = tmp_path / "orders.csv"
    orders_csv.write_text(
        "OrderID,CustomerID,EmployeeID,OrderDate,RequiredDate,ShippedDate,"
        "ShipVia,Freight,ShipName,ShipAddress,ShipCity,ShipRegion,ShipPostalCode,ShipCountry\n"
        "10248,VINET,5,1996-07-04,1996-08-01,1996-07-16,3,32.38,Vins et alcools Chevalier,"
        "59 rue de l Abbaye,Reims,,51100,France\n"
    )
    shippers_csv = tmp_path / "shippers.csv"
    shippers_csv.write_text(
        "ShipperID,CompanyName,Phone\n"
        "3,Federal Shipping,(503) 555-9931\n"
    )
    return tmp_path


def test_email_generator_creates_eml_files(tmp_db, tmp_path, monkeypatch):
    from db.database import init_db, get_connection
    init_db()
    conn = get_connection()
    conn.execute(
        "INSERT INTO orders VALUES (10248,'VINET',5,'2024-01-01','2024-02-01','2024-01-15',3,32.38,'Test','Addr','Paris','France')"
    )
    conn.execute("INSERT INTO shippers VALUES (3,'FastFreight','555-1234')")
    conn.execute("INSERT INTO files VALUES ('f1','INV-001.pdf','pdf','data/documents/INV-001.pdf',NULL,1000,NULL,NULL)")
    conn.commit()
    conn.close()

    output_dir = tmp_path / "emails"
    monkeypatch.setattr("generators.emails.OUTPUT_DIR", output_dir)
    from generators import emails
    emails.generate(count=3)

    eml_files = list(output_dir.glob("*.eml"))
    assert len(eml_files) == 3
    content = eml_files[0].read_text()
    assert "Subject:" in content
    assert "From:" in content


def test_indexer_indexes_files(tmp_db, tmp_path, monkeypatch):
    from db.database import init_db, get_connection
    init_db()
    docs = tmp_path / "documents"
    docs.mkdir()
    (docs / "test.txt").write_text("Hello freight world")
    monkeypatch.setattr("db.indexer.DATA_DIR", tmp_path)
    from db import indexer
    indexer.index_all()
    conn = get_connection()
    row = conn.execute("SELECT * FROM files WHERE name = 'test.txt'").fetchone()
    assert row is not None
    assert row["type"] == "txt"
    conn.close()


def test_indexer_is_idempotent_for_email_indexes(tmp_db, tmp_path, monkeypatch):
    from db.database import init_db, get_connection
    init_db()
    emails_dir = tmp_path / "emails"
    emails_dir.mkdir()
    email_path = emails_dir / "order.eml"
    email_path.write_text(
        "From: sender@example.com\n"
        "To: logistics@example.com\n"
        "Subject: Order 10248 update\n"
        "Date: Mon, 01 Jan 2024 10:00:00 +0000\n"
        "\n"
        "Checking shipment status for order 10248.\n"
    )
    monkeypatch.setattr("db.indexer.DATA_DIR", tmp_path)
    from db import indexer
    indexer.index_all()
    indexer.index_all()

    conn = get_connection()
    files = conn.execute("SELECT COUNT(*) FROM files WHERE path = ?", (str(email_path),)).fetchone()[0]
    email_rows = conn.execute(
        "SELECT COUNT(*) FROM email_index WHERE file_id = (SELECT id FROM files WHERE path = ?)",
        (str(email_path),),
    ).fetchone()[0]
    assert files == 1
    assert email_rows == 1
    conn.close()


def test_seed_orders(tmp_db, northwind_fixture, monkeypatch):
    from db.database import init_db, get_connection
    monkeypatch.setattr("db.seed.SPREADSHEETS_DIR", northwind_fixture)
    init_db()
    from db import seed
    seed.seed_northwind()
    conn = get_connection()
    count = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    assert count == 1
    row = conn.execute("SELECT customer_id FROM orders WHERE order_id = 10248").fetchone()
    assert row["customer_id"] == "VINET"
    conn.close()
