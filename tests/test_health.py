def test_healthz_ok(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["name"] == "treering"


def test_healthz_requires_no_token(client):
    assert client.get("/healthz").status_code == 200
