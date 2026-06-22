def test_list_chats(client):
    r = client.get("/chats")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, list)
    assert data[0]["id"] == "chat-001"
    assert data[0]["participants"] == ["customer@acme.com", "agent@ff.de"]


def test_read_chat(client):
    r = client.get("/chats/chat-001")
    assert r.status_code == 200
    data = r.json()
    assert "messages" in data
    assert isinstance(data["messages"], list)


def test_read_chat_404(client):
    r = client.get("/chats/nope")
    assert r.status_code == 404
