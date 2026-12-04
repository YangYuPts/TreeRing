def test_protected_without_token(client):
    response = client.get("/api/v1/_probe")
    assert response.status_code == 401
    body = response.json()
    assert body["error"]["code"] == "unauthorized"
    assert "message" in body["error"]


def test_protected_with_wrong_token(client):
    response = client.get("/api/v1/_probe", headers={"Authorization": "Bearer nope"})
    assert response.status_code == 401


def test_protected_with_valid_token(client):
    response = client.get(
        "/api/v1/_probe", headers={"Authorization": "Bearer test-token"}
    )
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_protected_with_wrong_scheme(client):
    response = client.get("/api/v1/_probe", headers={"Authorization": "Basic abc"})
    assert response.status_code == 401
