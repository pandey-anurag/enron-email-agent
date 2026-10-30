def test_list_orders(client):
    r = client.get("/db/orders")
    assert r.status_code == 200
    assert r.json()[0]["order_id"] == 10248


def test_dataset_summary(client):
    r = client.get("/db/summary")
    assert r.status_code == 200
    data = r.json()
    assert data["files"] == 1
    assert data["orders"] == 1
    assert data["shipments"] == 1
    assert data["total_rows"] >= 4


def test_get_order(client):
    r = client.get("/db/orders/10248")
    assert r.status_code == 200
    assert r.json()["customer_id"] == "VINET"


def test_list_shipments(client):
    r = client.get("/db/shipments")
    assert r.status_code == 200
    assert r.json()[0]["shipment_id"] == "s-001"


def test_list_suppliers(client):
    r = client.get("/db/suppliers")
    assert r.status_code == 200
    assert r.json()[0]["company_name"] == "Exotic Liquids"


def test_list_carriers(client):
    r = client.get("/db/carriers")
    assert r.status_code == 200
    assert r.json()[0]["company_name"] == "Federal Shipping"


def test_list_bills_of_lading(client):
    r = client.get("/db/bills-of-lading")
    assert r.status_code == 200
    assert r.json()[0]["bol_id"] == "b-001"
