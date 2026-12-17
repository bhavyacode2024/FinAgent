"""FastAPI application entry point for FinAgent."""

from contextlib import asynccontextmanager
import logging
from typing import AsyncGenerator

from fastapi import FastAPI

from finagent.api.routes.health import router as health_router
from finagent.api.routes.portfolio import router as portfolio_router
from finagent.core.config import get_settings
from finagent.core.logging import setup_logging

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage application startup and shutdown events."""
    settings = get_settings()
    setup_logging(
        log_level=settings.LOG_LEVEL,
        log_dir=settings.LOG_DIR,
        log_to_file=settings.ENVIRONMENT != "testing",
    )
    logger.info(
        "Starting %s v%s in %s mode",
        settings.PROJECT_NAME,
        settings.PROJECT_VERSION,
        settings.ENVIRONMENT,
    )
    yield
    logger.info("Shutting down %s", settings.PROJECT_NAME)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()

    application = FastAPI(
        title=settings.PROJECT_NAME,
        description=(
            "A Live Multi-Agent AI Framework for Public-Data-Driven "
            "Investment Research and Paper Trading."
        ),
        version=settings.PROJECT_VERSION,
        lifespan=lifespan,
    )

    application.include_router(health_router)
    application.include_router(portfolio_router)
    return application


app = create_app()


if __name__ == "__main__":
    import uvicorn

    current_settings = get_settings()
    uvicorn.run(
        "finagent.api.main:app",
        host=current_settings.HOST,
        port=current_settings.PORT,
        reload=current_settings.DEBUG,
    )
