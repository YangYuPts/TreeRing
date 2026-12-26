"""阶段零网页壳可访问性。"""

from __future__ import annotations


def test_index_page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "TreeRing" in response.text


def test_static_assets(client):
    for path in ("/static/app.js", "/static/style.css"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert len(response.text) > 100


def test_settings_page_has_unencrypted_export_option(client):
    response = client.get("/settings")
    assert response.status_code == 200
    assert 'id="export-no-encrypt"' in response.text
    assert "不加密导出" in response.text
    assert 'id="export-password-row"' in response.text
    assert 'id="export-no-encrypt-warning"' in response.text
    assert "安全提醒" in response.text
    assert "[hidden] { display: none !important; }" in client.get("/static/style.css").text
