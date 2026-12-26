"""Exercise the desktop lifecycle without opening windows or reading personal data."""

import socket
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from fastapi import FastAPI

from desktop import HOST, DesktopError, local_server, open_window


def test_local_api_exits_even_when_the_window_fails():
    events = []

    @asynccontextmanager
    async def lifespan(_app):
        events.append("ready")
        yield
        events.append("stopped")

    app = FastAPI(lifespan=lifespan)
    with (
        pytest.raises(RuntimeError, match="window failure"),
        httpx.Client(trust_env=False) as client,
    ):
        with local_server(app, port=0) as origin:
            assert events == ["ready"]
            assert client.get(origin + "/openapi.json").status_code == 200
            raise RuntimeError("window failure")
    assert events == ["ready", "stopped"]


def test_existing_server_is_never_reused_or_stopped():
    with socket.socket() as other:
        other.bind((HOST, 0))
        other.listen()
        with pytest.raises(DesktopError, match="Cannot reserve port"):
            with local_server(FastAPI(), port=other.getsockname()[1]):
                pytest.fail("An occupied port must not receive a launch credential")
        assert other.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)


class Event(list):
    def __iadd__(self, handler):
        self.append(handler)
        return self


def test_window_uses_private_webview_and_restricts_top_level_navigation():
    view = SimpleNamespace(NavigationStarting=Event(), CoreWebView2InitializationCompleted=Event())
    window = Mock()
    window.events.before_show = Event()
    window.native.browser.webview = view
    gui = Mock(settings={})
    gui.create_window.return_value = window
    gui.start.side_effect = lambda **kwargs: window.events.before_show[0]()
    native = Mock()
    origin = "http://127.0.0.1:8000"
    open_window(gui, origin, native)
    native.close.assert_called_once_with()
    assert gui.create_window.call_args.args == ("Aether", origin + "/app/portfolio")
    gui.start.assert_called_once_with(gui="edgechromium", private_mode=True, debug=False)
    assert gui.settings["ALLOW_FILE_URLS"] is False
    for target in [origin + "/app/stocks/AAPL", origin + "/docs", "https://example.invalid/app/"]:
        args = SimpleNamespace(Uri=target, Cancel=False)
        view.NavigationStarting[0](None, args)
        assert args.Cancel == (target != origin + "/app/stocks/AAPL")
