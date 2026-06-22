def test_ui_root_serves_dataset_browser(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "FreightFlow Data Lab" in response.text
    assert "/static/app.js" in response.text


def test_ui_static_assets_served(client):
    response = client.get("/static/styles.css")
    assert response.status_code == 200
    assert "--accent: #2742f0" in response.text
