"""FastAPI application entry point."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.config import settings
from app.utils.exceptions import register_exception_handlers
from app.utils.logger import configure_logging

configure_logging(settings.log_level)

app = FastAPI(title="IT Asset Management")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET"],
)
register_exception_handlers(app)
app.include_router(health_router)
