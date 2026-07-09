"""Application entry point / factory.

Wires configuration, logging, routes, static UI, and exception handlers. Run with:

    uvicorn app.main:app --reload
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router
from app.config import get_settings
from app.exceptions import AppError, AuthError, LLMServiceError, ProfileRequiredError

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=level.upper(),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )


def create_app() -> FastAPI:
    settings = get_settings()
    _configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="AI-powered loan advisory assistant. Prototype — mock data, not a loan offer.",
    )

    app.include_router(router)
    _register_exception_handlers(app)

    @app.get("/health", tags=["meta"])
    def health() -> dict:
        return {"status": "ok", "version": settings.app_version}

    @app.get("/", response_class=HTMLResponse, tags=["meta"])
    def index() -> str:
        return (STATIC_DIR / "index.html").read_text(encoding="utf-8")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


def _register_exception_handlers(app: FastAPI) -> None:
    """Translate domain exceptions into clean HTTP responses (no stack traces leak)."""

    _status = {
        AuthError: 401,
        ProfileRequiredError: 400,
        LLMServiceError: 502,
    }

    @app.exception_handler(AppError)
    async def _handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        status = next((code for cls, code in _status.items() if isinstance(exc, cls)), 400)
        if status >= 500:
            logging.getLogger("app").error("AppError %s: %s", type(exc).__name__, exc)
        return JSONResponse(status_code=status, content={"detail": str(exc)})


app = create_app()
