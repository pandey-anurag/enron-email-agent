def test_list_emails(client):
    r = client.get("/emails")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, list)
    assert data[0]["id"] == "em-001"
    assert data[0]["recipients"] == ["logistics@ff.de"]
    assert data[0]["referenced_order_ids"] == [10248]


def test_read_email(client):
    r = client.get("/emails/em-001")
    assert r.status_code == 200
    data = r.json()
    assert "subject" in data
    assert "body" in data
    assert data["subject"] == "Re: Order 10248"


def test_read_email_404(client):
    r = client.get("/emails/nope")
    assert r.status_code == 404


def test_search_emails(client):
    r = client.get("/emails/search?q=Order")
    assert r.status_code == 200
    assert isinstance(r.json(), list)
