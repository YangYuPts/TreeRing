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
    assert 'id="settings-tabs"' in html
    assert 'data-settings-tab="token"' in html


def test_settings_split_into_tabs_with_floating_save(client):
    html = client.get("/settings").text
    for tab in ("token", "models", "roles", "proactive", "interface", "data"):
        assert f'class="settings-tab" role="tab" data-settings-tab="{tab}"' in html, tab
    assert html.count('class="settings-tab"') == 6
    for section in ("sec-token", "sec-models", "sec-embedding", "sec-roles",
                    "sec-proactive", "sec-interface", "sec-appearance", "data-card"):
        assert f'id="{section}"' in html, section
    assert 'class="save-fab" id="save-bar"' in html
    assert 'id="save"' in html
    assert "settings-toc" not in html

    settings_js = client.get("/static/settings.js").text
    for marker in ("switchTab", "initTabs", "SAVE_TABS", "syncSaveVisibility", "TAB_ALIASES"):
        assert marker in settings_js, marker

    css = client.get("/static/style.css").text
    assert ".settings-tabs {" in css
    assert ".save-fab {" in css
    assert "position: fixed;" in css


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


def test_every_page_has_nav_search_button(client):
    for path in PAGES:
        html = client.get(path).text
        nav = html.split('<header class="topbar">', 1)[1].split("</header>", 1)[0]
        assert ('id="open-search"' in nav) or ("data-open-search" in nav), path
        assert '<span data-icon="search">' in nav, path
        assert nav.count("data-theme-toggle") == 1, path
    common = client.get("/static/common.js").text
    assert "/timeline#search" in common
    app_js = client.get("/static/app.js").text
    assert 'location.hash === "#search"' in app_js


def test_common_first_run_token_setup(client):
    common = client.get("/static/common.js").text
    assert "treering.tokenSetupDone" in common
    assert "连接你的时间线" in common
    assert "maybeFirstRunTokenSetup" in common
    assert "data-tr-token-skip" in common
    assert "openTokenDialog" in common


def test_settings_page_has_own_settings_search(client):
    html = client.get("/settings").text
    assert 'data-open-search="settings"' in html
    assert 'id="settings-search-dialog"' in html
    assert 'id="settings-search-input"' in html
    assert 'id="settings-search-results"' in html
    settings_js = client.get("/static/settings.js").text
    for marker in (
        "SETTINGS_SEARCH_INDEX",
        "initSettingsSearch",
        "openSettingEntry",
        "settings-search-dialog",
    ):
        assert marker in settings_js, marker
    common = client.get("/static/common.js").text
    assert 'dataset.openSearch === "settings"' in common
    css = client.get("/static/style.css").text
    assert ".settings-search-result" in css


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
