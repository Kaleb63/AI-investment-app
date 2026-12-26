from dataclasses import replace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from backend import main, middleware
from backend.routes import desktop_ui
from backend.services.desktop_session import NativeWindow


def native_client():
    app = main.create_app()
    app.state.native = NativeWindow("test-owner")
    request = Mock(Method="GET", Uri="http://127.0.0.1:8000/app/portfolio")
    headers = {}
    request.Headers.SetHeader.side_effect = headers.__setitem__
    app.state.native.attach(request, "http://127.0.0.1:8000")
    return TestClient(app, headers=headers)


@pytest.fixture
def build(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "desktop_available", lambda: True)
    monkeypatch.setattr(desktop_ui, "DESKTOP_BUILD", tmp_path)
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "bundle.js").write_text("export {}")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    (tmp_path / "index.html").write_text("<html>workspace</html>")
    return tmp_path


def test_desktop_pages_and_assets_leave_api_routes_and_limits_intact(build, monkeypatch):
    limits = replace(middleware.settings, rate_limit_per_minute=1)
    monkeypatch.setattr(middleware, "settings", limits)
    client = native_client()
    for path in ["/app/", "/app/portfolio", "/app/watchlist", "/app/stocks/BRK.B"]:
        page = client.get(path)
        assert page.text == "<html>workspace</html>"
        assert page.headers["referrer-policy"] == "same-origin"
    assert client.get("/app/assets/bundle.js").text == "export {}"
    assert client.get("/app/favicon.svg").text == "<svg/>"
    assert client.get("/app/assets/missing.js").status_code == 404
    assert client.get("/health").json() == {"status": "healthy"}
    assert not any(path.startswith("/app/") for path in client.app.openapi()["paths"])
    api = client.get("/portfolio")
    assert api.status_code == 401
    assert api.headers["referrer-policy"] == "no-referrer"
    assert client.get("/watchlist").status_code == 429


def test_build_can_arrive_after_api_startup(build):
    index = build / "index.html"
    index.unlink()
    client = native_client()
    assert client.get("/app/").status_code == 503
    index.write_text("ready")
    assert client.get("/app/").text == "ready"


def test_desktop_ui_unavailable_on_other_servers(build, monkeypatch):
    monkeypatch.setattr(main, "desktop_available", lambda: False)
    client = TestClient(main.create_app())
    assert client.get("/app/portfolio").status_code == 404
    assert client.get("/app/assets/bundle.js").status_code == 404


def test_direct_browser_cannot_fetch_desktop_pages_or_assets(build):
    window = native_client()
    browser = TestClient(window.app)
    development = TestClient(main.create_app())
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert browser.get(path).status_code == 404
        assert development.get(path).status_code == 200
    for url in ("/app/", "/app/portfolio", "/app/assets/bundle.js", "/app/favicon.svg"):
        assert browser.get(url).status_code == 404
        assert browser.get(url, headers={"X-Aether-UI": "invalid"}).status_code == 404
        assert development.get(url).status_code == 404
    assert native_client().get("/app/", headers=window.headers).status_code == 404
    window.app.state.native.close()
    assert window.get("/app/portfolio").status_code == 200
