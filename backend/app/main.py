"""Create and configure the FastAPI application."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.assets import router as assets_router
from app.api.activity_logs import router as activity_logs_router
from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.api.holidays import router as holidays_router
from app.api.reports import router as reports_router
from app.api.tickets import router as tickets_router
from app.api.users import admin_router as admin_users_router
from app.api.users import router as users_router
from app.api.ws import router as ws_router
from app.utils.exceptions import AppBaseException
from app.utils.logger import get_logger


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Log application startup and shutdown."""
    logger = get_logger()
    logger.info("Application started.")
    try:
        yield
    finally:
        logger.info("Application stopped.")


app = FastAPI(title="IT Asset & Support Ticket Management System", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(AppBaseException)
async def app_exception_handler(_request: Request, exc: AppBaseException) -> JSONResponse:
    """Convert a domain exception to its public error response."""
    return JSONResponse(
        status_code=exc.status_code,
        content={"error_code": exc.error_code, "message": exc.message},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    _request: Request, _exc: RequestValidationError
) -> JSONResponse:
    """Return a safe response for invalid request data."""
    return JSONResponse(
        status_code=422,
        content={"error_code": "VALIDATION_ERROR", "message": "The supplied data is invalid."},
    )


@app.exception_handler(Exception)
async def unexpected_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    """Log an unexpected error and return a generic public response."""
    get_logger().error("Unexpected application error (%s).", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={
            "error_code": "INTERNAL_SERVER_ERROR",
            "message": "An unexpected error occurred.",
        },
    )


app.include_router(health_router)
app.include_router(auth_router)
app.include_router(users_router)
app.include_router(admin_users_router)
app.include_router(activity_logs_router)
app.include_router(assets_router)
app.include_router(tickets_router)
app.include_router(holidays_router)
app.include_router(reports_router)
app.include_router(ws_router)
