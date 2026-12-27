"""访问令牌入口与各页面统一视觉的静态约束。"""

from __future__ import annotations

PAGES = ("/", "/timeline", "/topics", "/settings", "/trash", "/chapter")


def test_settings_page_has_token_card(client):
    response = client.get("/settings")
    assert response.status_code == 200
    html = response.text
    assert 'id="sec-token"' in html
    assert 'id="settings-token"' in html
    assert 'id="save-settings-token"' in html
    assert "访问令牌" in html
    assert 'href="#sec-token"' in html


def test_pages_no_legacy_token_ui(client):
    for path in PAGES:
        html = client.get(path).text
        for marker in (
            'id="token-dialog"',
            'id="token-gate"',
            'id="open-token"',
            "token-box",
            "data-token-open",
        ):
            assert marker not in html, (path, marker)


def test_pages_share_topbar_and_hero(client):
    for path in PAGES:
        html = client.get(path).text
        assert '<header class="topbar">' in html, path
        assert "TreeRing" in html, path
        assert "人生纪念册 · 本地优先" in html, path
        assert "/static/common.js" in html, path
        assert 'href="/trash"' in html, path
    for path in ("/timeline", "/topics", "/settings", "/trash", "/chapter"):
        html = client.get(path).text
        assert 'class="hero' in html, path


def test_common_first_run_token_setup(client):
    common = client.get("/static/common.js").text
    assert "treering.tokenSetupDone" in common
    assert "连接你的时间线" in common
    assert "maybeFirstRunTokenSetup" in common
    assert "data-tr-token-skip" in common
    assert "openTokenDialog" in common


def test_settings_js_uses_shared_token_store(client):
    settings_js = client.get("/static/settings.js").text
    assert "TR.saveToken" in settings_js
    assert "TR.token()" in settings_js
    assert "initTokenCard" in settings_js
    assert "treering_token" not in settings_js

    app_js = client.get("/static/app.js").text
    assert "TR.token()" in app_js
    assert "TR.openTokenDialog" in app_js

    chat_js = client.get("/static/chat.js").text
    assert "请到「设置 → 访问令牌」填写 AUTH_TOKEN" in chat_js
