import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from backend.config import settings
from backend.database import init_database
from backend.dependencies import oauth2_scheme, require_native_session
from backend.errors import register_error_handlers
from backend.logging_config import configure_logging
from backend.middleware import RateLimitMiddleware, SecurityHeadersMiddleware
from backend.routes import auth, auto_investing, demo, health, plaid, screener, stocks, watchlist
from backend.services.finnhub_service import finnhub_service
from backend.services.scoring_service import score_equity
from backend.services.windows_profile import desktop_available

configure_logging()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.auto_create_database:
        init_database()
    try:
        yield
    finally:
        task = getattr(_app.state, "research_task", None)
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        await finnhub_service.close()


def create_app() -> FastAPI:
    application = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description=(
            "Backend APIs for deterministic stock research, portfolio analysis, "
            "Plaid account connectivity, natural-language screening, and watchlists. "
            "AI interprets and explains evidence but never decides screening outcomes."
        ),
        lifespan=lifespan,
        contact={"name": "AI Investment App"},
        license_info={"name": "Private project"},
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    application.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=settings.trusted_hosts,
    )
    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(RateLimitMiddleware)
    register_error_handlers(application)

    application.include_router(health.router)
    application.include_router(auth.router)
    for module in (stocks, screener, auto_investing, plaid, watchlist, demo):
        application.include_router(module.router, dependencies=[Depends(require_native_session)])
    application.state.desktop = desktop_available()
    if application.state.desktop:
        from backend.routes import personal
        from backend.routes.desktop_ui import mount_desktop_ui

        application.include_router(personal.router)
        mount_desktop_ui(application)
        # Swagger accepts a launcher-issued bearer token, with no password exchange.
        schemes = application.openapi()["components"]["securitySchemes"]
        schemes[oauth2_scheme.scheme_name] = {
            "type": "http", "scheme": "bearer", "bearerFormat": "JWT",
        }
    else:
        application.include_router(auth.password_router)
    return application


app = create_app()


async def get_clean_metrics(ticker: str):
    """Compatibility export for code that imported the original helper."""

    return await finnhub_service.get_clean_metrics(ticker)


__all__ = ["app", "create_app", "get_clean_metrics", "score_equity"]
