"""PWA 离线壳：manifest、service worker 与图标。"""

from __future__ import annotations

import json
import re
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "app" / "static"
PAGES = ["/", "/timeline", "/topics", "/settings", "/trash", "/chapter"]


def test_web_manifest(client):
    response = client.get("/manifest.webmanifest")
    assert response.status_code == 200
    assert "manifest+json" in response.headers["content-type"]
    data = response.json()
    assert data["name"].startswith("TreeRing")
    assert data["short_name"] == "TreeRing"
    assert data["start_url"] == "/"
    assert data["scope"] == "/"
    assert data["display"] == "standalone"
    assert data["theme_color"] == "#3e6b4f"
    sizes = {icon["sizes"] for icon in data["icons"]}
    assert {"192x192", "512x512"} <= sizes
    assert any(icon["purpose"] == "maskable" for icon in data["icons"])
    for icon in data["icons"]:
        assert client.get(icon["src"]).status_code == 200


def test_service_worker_served_at_root_scope(client):
    response = client.get("/sw.js")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/javascript")
    assert response.headers["service-worker-allowed"] == "/"
    text = response.text
    assert "treering-shell-v" in text
    assert 'startsWith("/api/")' in text
    assert 'request.mode === "navigate"' in text


def test_shell_entries_are_all_reachable_and_pages_are_cached(client):
    text = (STATIC / "sw.js").read_text(encoding="utf-8")
    shell = re.findall(r'^\s*"(/[^"]*)",\s*$', text, flags=re.MULTILINE)
    assert "/" in shell and "/timeline" in shell and "/settings" in shell
    assert "/static/style.css" in shell and "/static/common.js" in shell
    assert "/static/icons/icon-512.png" in shell
    for path in shell:
        assert client.get(path).status_code == 200, path


def test_icons_are_png_with_expected_dimensions(client):
    for size in (192, 512):
        response = client.get(f"/static/icons/icon-{size}.png")
        assert response.status_code == 200
        data = response.content
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        width, height = struct.unpack(">II", data[16:24])
        assert (width, height) == (size, size)


def test_every_page_links_manifest_icons_and_common_script(client):
    for path in PAGES:
        response = client.get(path)
        assert response.status_code == 200, path
        html = response.text
        assert '<link rel="manifest" href="/manifest.webmanifest">' in html, path
        assert 'name="theme-color"' in html, path
        assert 'rel="apple-touch-icon"' in html, path
        assert "/static/common.js" in html, path


def test_common_registers_service_worker_and_handles_offline():
    text = (STATIC / "common.js").read_text(encoding="utf-8")
    assert 'navigator.serviceWorker.register("/sw.js", { scope: "/" })' in text
    assert 'addEventListener("offline"' in text
    assert 'addEventListener("online"' in text


def test_manifest_is_valid_json_file():
    data = json.loads((STATIC / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert data["icons"]
