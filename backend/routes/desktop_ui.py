"""Serve the compiled desktop workspace separately from the JSON API."""

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles

from backend.config import PROJECT_ROOT

DESKTOP_BUILD = PROJECT_ROOT / "frontend" / "dist-desktop"


def mount_desktop_ui(app: FastAPI) -> None:
    build = DESKTOP_BUILD
    files = StaticFiles(directory=build, check_dir=False)

    @app.api_route("/app/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def desktop_page(request: Request, path: str):
        native = getattr(request.app.state, "native", None)
        if not native or not native.allows_ui(request.headers.get("x-aether-ui", "")):
            raise HTTPException(404)
        if path.startswith("assets/") or path == "favicon.svg":
            return await files.get_response(path, request.scope)
        # Allow React Router to resolve workspace URLs, including dotted tickers.
        if not (build / "index.html").is_file():
            raise HTTPException(503, "Open Aether Desktop to build the workspace.")
        return await files.get_response("index.html", request.scope)
