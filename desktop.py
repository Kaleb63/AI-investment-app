"""Run the native Windows workspace and its private, process-owned FastAPI server."""

import socket
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from threading import Thread

import uvicorn

HOST = "127.0.0.1"
PORT = 8000


class DesktopError(Exception):
    """A safe startup message that can be shown without exposing a launch ticket."""


@contextmanager
def local_server(app, port=PORT, *, factory=False):
    """Reserve loopback before creating any credentials. Never reuse an existing server."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            listener.bind((HOST, port))
        except OSError as exc:
            raise DesktopError(
                f"Cannot reserve port {port}. Close any other Aether window or stop the "
                "program using that port, then try again."
            ) from exc

        if factory:
            app = app()
        config = uvicorn.Config(app, log_config=None, access_log=False, timeout_graceful_shutdown=5)
        server = uvicorn.Server(config)
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 45
            while not server.started:
                if not worker.is_alive() or time.monotonic() >= deadline:
                    raise DesktopError("The local API failed to start. Check database settings.")
                time.sleep(0.05)
            yield f"http://{HOST}:{listener.getsockname()[1]}"
        finally:
            server.should_exit = True
            worker.join(timeout=10)


def open_window(webview, origin, native):
    """Keep the Windows session inside this private WebView and its server."""
    base = origin + "/app/"
    webview.settings["ALLOW_FILE_URLS"] = False
    window = webview.create_window(
        "Aether",
        base + "portfolio",
        width=1280,
        height=820,
        min_size=(800, 560),
        background_color="#050c16",
        text_select=True,
    )
    failed = False

    def authenticate(_sender, args):
        native.attach(args.Request, origin)

    def check_runtime(sender, args):
        nonlocal failed
        if not args.IsSuccess:
            failed = True
            window.destroy()
        else:
            # pywebview registers the WebResourceRequested filter before this event.
            sender.CoreWebView2.WebResourceRequested += authenticate

    def restrict_navigation(_sender, args):
        # Only top-level navigations are restricted. API calls and Plaid frames still work.
        if not str(args.Uri).startswith(base):
            args.Cancel = True

    def before_show():
        window.native.browser.webview.CoreWebView2InitializationCompleted += check_runtime
        window.native.browser.webview.NavigationStarting += restrict_navigation

    window.events.before_show += before_show
    try:
        webview.start(gui="edgechromium", private_mode=True, debug=False)
    finally:
        native.close()
    if failed:
        raise DesktopError("Cannot initialize WebView2. Repair the Microsoft WebView2 Runtime.")


def desktop_app():
    # The database engine captures its URL at import time. Prepare storage first.
    from backend.desktop_storage import StorageError, prepare_desktop

    project = Path(__file__).resolve().parent
    if not (project / "frontend/dist-desktop/index.html").is_file():
        raise DesktopError("Desktop interface missing. Start with Aether Desktop.cmd.")
    try:
        prepare_desktop(project)
    except StorageError as exc:
        raise DesktopError(str(exc)) from exc
    except Exception as exc:
        raise DesktopError(
            "Cannot prepare local storage. Check disk space, Windows profile access and "
            "the storage log under %LOCALAPPDATA%\\Aether. Keep the original database."
        ) from exc

    from backend.main import app
    from backend.services.desktop_session import NativeWindow
    from backend.services.windows_profile import windows_profile

    if not app.state.desktop:
        raise DesktopError("Aether Desktop requires Windows, development mode and local SQLite.")
    app.state.native = NativeWindow(windows_profile().user_id())
    return app


def main():
    import webview
    from webview.platforms import winforms

    if not winforms.is_chromium:
        raise DesktopError("Install Microsoft Edge WebView2 Runtime and reopen Aether.")
    with local_server(desktop_app, factory=True) as origin:
        from backend.main import app

        open_window(webview, origin, app.state.native)


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        from backend.release_check import run

        raise SystemExit(run(desktop_app, local_server))
    try:
        main()
    except Exception as exc:
        import ctypes

        message = (
            str(exc)
            if isinstance(exc, DesktopError)
            else (
                f"Aether could not start ({type(exc).__name__}). Check the Windows desktop "
                "dependencies and WebView2 Runtime."
            )
        )
        ctypes.windll.user32.MessageBoxW(None, message, "Aether", 0x10)
        raise SystemExit(1) from None
