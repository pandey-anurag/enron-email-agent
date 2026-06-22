def test_list_files_returns_list(client):
    r = client.get("/files")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, list)
    assert len(data) >= 1
    assert data[0]["id"] == "file-001"


def test_list_files_filter_by_type(client):
    r = client.get("/files?type=pdf")
    assert r.status_code == 200
    assert all(f["type"] == "pdf" for f in r.json())


def test_read_file_returns_content(client):
    r = client.get("/files/file-001")
    assert r.status_code == 200
    data = r.json()
    assert "content" in data
    assert len(data["content"]) > 0


def test_read_file_404_on_missing(client):
    r = client.get("/files/does-not-exist")
    assert r.status_code == 404


def test_search_files(client):
    client.get("/files/file-001")
    r = client.get("/files/search?q=Invoice")
    assert r.status_code == 200
    assert isinstance(r.json(), list)
