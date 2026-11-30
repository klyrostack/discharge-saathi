"""FastAPI application entrypoint, lifespan setup, CORS, and error handlers."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlmodel import Session

from app.api.routes import router as api_router
from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.db import create_db_engine, get_engine, get_session, init_db, seed_demo_patient

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Initialize DB tables, seed demo patient idempotently, and log provider flags."""
    settings_fn = application.dependency_overrides.get(get_settings, get_settings)
    settings = settings_fn()
    db_engine = getattr(application.state, "db_engine", None) or get_engine()
    init_db(db_engine)
    with Session(db_engine) as session:
        seed_demo_patient(session)

    providers = settings.provider_status()
    missing = [name for name, configured in providers.items() if not configured]
    if missing:
        logger.warning(
            "Starting DischargeSaathi with optional AI provider keys unconfigured: %s",
            ", ".join(missing),
        )
    else:
        logger.info("Starting DischargeSaathi with all AI providers configured.")
    yield
    if getattr(application.state, "owns_db_engine", False):
        db_engine.dispose()


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    settings = settings_override or get_settings()

    application = FastAPI(
        title="DischargeSaathi API",
        version="0.1.0",
        description="Voice-first post-hospital discharge and medication-safety guardian API",
        lifespan=lifespan,
    )
    if settings_override is not None:
        custom_engine = create_db_engine(settings.DATABASE_URL, echo=settings.SQL_ECHO)
        application.state.db_engine = custom_engine
        application.state.owns_db_engine = True
        application.dependency_overrides[get_settings] = lambda: settings

        def _override_session():
            with Session(custom_engine) as session:
                yield session

        application.dependency_overrides[get_session] = _override_session

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "Accept", "X-Requested-With"],
    )

    @application.exception_handler(HTTPException)
    async def _http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        headers = dict(exc.headers or {})
        error_code = headers.pop("X-Error-Code", None) or f"HTTP_{exc.status_code}"
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": str(exc.detail),
                "code": error_code,
                "detail": exc.detail,
            },
            headers=headers or None,
        )

    @application.exception_handler(RequestValidationError)
    async def _validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        sanitized_errors = [
            {
                "loc": err.get("loc"),
                "msg": err.get("msg"),
                "type": err.get("type"),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "error": "Request validation failed",
                "code": "VALIDATION_ERROR",
                "detail": sanitized_errors,
            },
        )

    @application.exception_handler(Exception)
    async def _unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled server exception: %s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": "Internal server error",
                "code": "INTERNAL_ERROR",
            },
        )

    application.include_router(api_router)
    return application


app = create_app()
