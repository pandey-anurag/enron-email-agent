"""Seeds SQLite from downloaded CSV files."""
import csv
import uuid
from pathlib import Path
from db.database import get_connection, init_db

SPREADSHEETS_DIR = Path("data/spreadsheets")
CHATS_DIR = Path("data/chats")
DOCUMENTS_DIR = Path("data/documents")


def _read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", errors="replace") as f:
        return list(csv.DictReader(f))


def seed_northwind():
    conn = get_connection()

    orders_path = SPREADSHEETS_DIR / "orders.csv"
    if orders_path.exists():
        for row in _read_csv(orders_path):
            conn.execute(
                "INSERT OR IGNORE INTO orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    row.get("OrderID"), row.get("CustomerID"), row.get("EmployeeID"),
                    row.get("OrderDate"), row.get("RequiredDate"), row.get("ShippedDate"),
                    row.get("ShipVia"), row.get("Freight"), row.get("ShipName"),
                    row.get("ShipAddress"), row.get("ShipCity"), row.get("ShipCountry"),
                ),
            )

    details_path = SPREADSHEETS_DIR / "order_details.csv"
    if details_path.exists():
        for row in _read_csv(details_path):
            conn.execute(
                "INSERT OR IGNORE INTO order_details VALUES (?,?,?,?,?)",
                (row.get("OrderID"), row.get("ProductID"), row.get("UnitPrice"),
                 row.get("Quantity"), row.get("Discount")),
            )

    sup_path = SPREADSHEETS_DIR / "suppliers.csv"
    if sup_path.exists():
        for row in _read_csv(sup_path):
            conn.execute(
                "INSERT OR IGNORE INTO suppliers VALUES (?,?,?,?,?)",
                (row.get("SupplierID"), row.get("CompanyName"), row.get("ContactName"),
                 row.get("Country"), row.get("Phone")),
            )

    cust_path = SPREADSHEETS_DIR / "customers.csv"
    if cust_path.exists():
        for row in _read_csv(cust_path):
            conn.execute(
                "INSERT OR IGNORE INTO customers VALUES (?,?,?,?,?,?)",
                (row.get("CustomerID"), row.get("CompanyName"), row.get("ContactName"),
                 row.get("City"), row.get("Country"), row.get("Phone")),
            )

    ship_path = SPREADSHEETS_DIR / "shippers.csv"
    if ship_path.exists():
        for row in _read_csv(ship_path):
            conn.execute(
                "INSERT OR IGNORE INTO shippers VALUES (?,?,?)",
                (row.get("ShipperID"), row.get("CompanyName"), row.get("Phone")),
            )

    conn.commit()
    conn.close()


def seed_dataco():
    conn = get_connection()
    dataco_files = (
        list(SPREADSHEETS_DIR.glob("DataCoSupplyChain*.csv")) +
        list(SPREADSHEETS_DIR.glob("dataco*.csv"))
    )
    if not dataco_files:
        print("⚠  DataCo CSV not found in data/spreadsheets/ — skipping")
        conn.close()
        return

    for row in _read_csv(dataco_files[0]):
        try:
            delay = (
                float(row.get("Days for shipping (real)", 0) or 0) -
                float(row.get("Days for shipment (scheduled)", 0) or 0)
            )
        except (ValueError, TypeError):
            delay = 0.0
        conn.execute(
            "INSERT OR IGNORE INTO shipments VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                str(uuid.uuid4()),
                row.get("Order City", ""),
                row.get("Order Country", ""),
                row.get("Shipping Mode", ""),
                row.get("Shipping Mode", ""),
                row.get("Delivery Status", ""),
                delay,
                row.get("order date (DateOrders)", row.get("Order Date", "")),
                row.get("Shipping date (DateOrders)", row.get("Ship Date", "")),
                "",
                row.get("Category Name", ""),
                row.get("Order Item Quantity", ""),
                row.get("Sales", ""),
            ),
        )
    conn.commit()
    conn.close()


def seed_oec_bol():
    bol_path = DOCUMENTS_DIR / "oec_bills_of_lading.csv"
    if not bol_path.exists():
        print("⚠  OEC bill of lading CSV not found — skipping (manual download required)")
        return
    conn = get_connection()
    for row in _read_csv(bol_path):
        conn.execute(
            "INSERT OR IGNORE INTO bills_of_lading VALUES (?,?,?,?,?,?,?,?)",
            (
                str(uuid.uuid4()),
                row.get("Shipper", row.get("shipper", "")),
                row.get("Consignee", row.get("consignee", "")),
                row.get("Description", row.get("description", row.get("cargo", ""))),
                row.get("Port of Lading", row.get("port_of_lading", "")),
                row.get("Port of Unlading", row.get("port_of_unlading", "")),
                row.get("Weight", row.get("weight", "")),
                None,
            ),
        )
    conn.commit()
    conn.close()


if __name__ == "__main__":
    print("Initializing database...")
    init_db()
    print("Seeding Northwind...")
    seed_northwind()
    print("Seeding DataCo shipments...")
    seed_dataco()
    print("Seeding OEC bills of lading...")
    seed_oec_bol()
    print("✓ Database seeded. Next: python generators/emails.py")
