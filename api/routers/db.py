from fastapi import APIRouter, HTTPException, Query

from db.database import get_connection

router = APIRouter()


def _rows(query: str, params: tuple = ()) -> list[dict]:
    conn = get_connection()
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@router.get("/summary")
def dataset_summary():
    conn = get_connection()
    summary = {
        "files": conn.execute("SELECT COUNT(*) FROM files").fetchone()[0],
        "file_types": conn.execute("SELECT COUNT(DISTINCT type) FROM files").fetchone()[0],
        "emails": conn.execute("SELECT COUNT(*) FROM email_index").fetchone()[0],
        "emails_observed": conn.execute("SELECT COUNT(*) FROM email_index WHERE partition='observed'").fetchone()[0],
        "emails_to_be_observed": conn.execute("SELECT COUNT(*) FROM email_index WHERE partition='to_be_observed'").fetchone()[0],
        "email_threads": conn.execute(
            "SELECT COUNT(DISTINCT COALESCE(thread_id, id)) FROM email_index"
        ).fetchone()[0],
        "chats": conn.execute("SELECT COUNT(*) FROM chat_threads").fetchone()[0],
        "orders": conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
        "orders_observed": conn.execute("SELECT COUNT(*) FROM orders WHERE partition='observed'").fetchone()[0],
        "orders_to_be_observed": conn.execute("SELECT COUNT(*) FROM orders WHERE partition='to_be_observed'").fetchone()[0],
        "shipments": conn.execute("SELECT COUNT(*) FROM shipments").fetchone()[0],
        "shipments_observed": conn.execute("SELECT COUNT(*) FROM shipments WHERE partition='observed'").fetchone()[0],
        "shipments_to_be_observed": conn.execute("SELECT COUNT(*) FROM shipments WHERE partition='to_be_observed'").fetchone()[0],
        "shipment_delay_avg": conn.execute("SELECT COALESCE(AVG(delay_days), 0) FROM shipments").fetchone()[0],
        "suppliers": conn.execute("SELECT COUNT(*) FROM suppliers").fetchone()[0],
        "bills": conn.execute("SELECT COUNT(*) FROM bills_of_lading").fetchone()[0],
    }
    conn.close()
    summary["total_rows"] = (
        summary["files"]
        + summary["emails"]
        + summary["chats"]
        + summary["orders"]
        + summary["shipments"]
        + summary["suppliers"]
        + summary["bills"]
    )
    return summary


@router.get("/orders")
def list_orders(page: int = 1, limit: int = 50, customer: str = None, partition: str = None):
    filters, params = [], []
    if customer:
        filters.append("customer_id LIKE ?")
        params.append(f"%{customer}%")
    if partition:
        filters.append("partition = ?")
        params.append(partition)
    where = ("WHERE " + " AND ".join(filters)) if filters else ""
    params += [limit, (page - 1) * limit]
    return _rows(f"SELECT * FROM orders {where} LIMIT ? OFFSET ?", tuple(params))


@router.get("/orders/{order_id}")
def get_order(order_id: int):
    rows = _rows("SELECT * FROM orders WHERE order_id = ?", (order_id,))
    if not rows:
        raise HTTPException(404, "Order not found")
    order = rows[0]
    order["line_items"] = _rows("SELECT * FROM order_details WHERE order_id = ?", (order_id,))
    return order


@router.get("/shipments")
def list_shipments(page: int = 1, limit: int = 50, status: str = None, carrier: str = None, partition: str = None):
    filters, params = [], []
    if status:
        filters.append("status LIKE ?")
        params.append(f"%{status}%")
    if carrier:
        filters.append("carrier_name LIKE ?")
        params.append(f"%{carrier}%")
    if partition:
        filters.append("partition = ?")
        params.append(partition)
    where = ("WHERE " + " AND ".join(filters)) if filters else ""
    params += [limit, (page - 1) * limit]
    return _rows(f"SELECT * FROM shipments {where} LIMIT ? OFFSET ?", tuple(params))


@router.get("/shipments/{shipment_id}")
def get_shipment(shipment_id: str):
    rows = _rows("SELECT * FROM shipments WHERE shipment_id = ?", (shipment_id,))
    if not rows:
        raise HTTPException(404, "Shipment not found")
    return rows[0]


@router.get("/suppliers")
def list_suppliers(page: int = 1, limit: int = 50):
    return _rows("SELECT * FROM suppliers LIMIT ? OFFSET ?", (limit, (page - 1) * limit))


@router.get("/carriers")
def list_carriers():
    return _rows("SELECT * FROM shippers")


@router.get("/bills-of-lading")
def list_bols(page: int = 1, limit: int = 50, port: str = None):
    filters, params = [], []
    if port:
        filters.append("(port_of_lading LIKE ? OR port_of_unlading LIKE ?)")
        params += [f"%{port}%", f"%{port}%"]
    where = ("WHERE " + " AND ".join(filters)) if filters else ""
    params += [limit, (page - 1) * limit]
    return _rows(f"SELECT * FROM bills_of_lading {where} LIMIT ? OFFSET ?", tuple(params))


@router.get("/bills-of-lading/{bol_id}")
def get_bol(bol_id: str):
    rows = _rows("SELECT * FROM bills_of_lading WHERE bol_id = ?", (bol_id,))
    if not rows:
        raise HTTPException(404, "Bill of lading not found")
    return rows[0]
