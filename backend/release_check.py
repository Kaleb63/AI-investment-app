"""Offline release check. Run in a fresh process before importing backend.config."""

import os
import sys
import tempfile
import traceback
from pathlib import Path


def check(app_factory, local_server):
    import holidays
    import httpx
    import webview
    from webview.platforms import winforms

    assert winforms.is_chromium
    assert holidays.financial_holidays("XNYS", years=2026)
    app = app_factory()
    from backend.database import engine
    from backend.services.windows_profile import windows_profile

    profile = windows_profile()
    assert Path(engine.url.database).parent == profile.directory
    assert profile.directory.is_relative_to(Path(os.environ["LOCALAPPDATA"]))

    class Headers(dict):
        def Contains(self, key):
            return key in self

        def GetHeader(self, key):
            return self[key]

        def SetHeader(self, name, value):
            self[name] = value

    from types import SimpleNamespace

    origin = "http://127.0.0.1:8000"

    def headers(method, path):
        values = Headers(Origin=origin, Host="127.0.0.1:8000")
        req = SimpleNamespace(Method=method, Uri=origin + path, Headers=values)
        app.state.native.attach(req, origin)
        return values

    try:
        with (
            local_server(app, 0) as address,
            httpx.Client(base_url=address, trust_env=False) as api,
        ):
            path = "/app/portfolio"
            assert api.get(path).status_code == 404
            page = api.get(path, headers=headers("GET", path))
            assert "/app/assets/" in page.text
            path = "/auth/native-session"
            session = api.post(path, headers=headers("POST", path))
            assert session.status_code == 200
            auth = {"Authorization": "Bearer " + session.json()["access_token"]}
            assert api.get("/watchlist", headers=auth).json() == []
            end = path + "/end"
            assert api.post(end, headers=headers("POST", end)).status_code == 204
            assert api.get("/watchlist", headers=auth).status_code == 401
    finally:
        engine.dispose()

    window = webview.create_window("Aether diagnostics", html="<main>Ready</main>", hidden=True)
    result = []

    def verify():
        try:
            if window.events.loaded.wait(18):
                result.append(window.evaluate_js("document.querySelector('main').textContent"))
        finally:
            window.destroy()

    webview.start(verify, gui="edgechromium", private_mode=True)
    assert result == ["Ready"]


def run(app_factory, local_server):
    if not getattr(sys, "frozen", False):
        return 2
    log = Path(tempfile.gettempdir()) / f"aether-check-{os.getpid()}.log"
    try:
        with tempfile.TemporaryDirectory(prefix="AetherCheck-") as folder:
            os.environ.update(
                LOCALAPPDATA=folder,
                APP_ENV="development",
                AUTO_CREATE_DATABASE="true",
                DATABASE_URL="sqlite:///investment_app.db",
                TIINGO_API_KEY="",
                FINNHUB_API_KEY="",
                OPENAI_API_KEY="",
                PLAID_ENV="sandbox",
                PLAID_CLIENT_ID="",
                PLAID_SECRET="",
            )
            check(app_factory, local_server)
        log.write_text("PASS", encoding="utf-8")
        return 0
    except Exception as exc:
        frames = traceback.extract_tb(exc.__traceback__)
        lines = [f"{Path(f.filename).name} {f.lineno} {f.name}" for f in frames]
        lines.append(type(exc).__name__)
        if isinstance(exc, ImportError):
            lines.append(str(exc.name))
        log.write_text("\n".join(lines), encoding="utf-8")
        return 1
