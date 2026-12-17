"""Health check route for verifying FinAgent API service readiness."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from finagent.core.config import Settings, get_settings

router = APIRouter(tags=["Health"])


class HealthResponse(BaseModel):
    """Schema for the service health check response."""

    status: str
    service: str
    version: str
    environment: str


@router.get("/health", response_model=HealthResponse, summary="Service Health Check")
def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return current application health status and metadata."""
    return HealthResponse(
        status="healthy",
        service=settings.PROJECT_NAME,
        version=settings.PROJECT_VERSION,
        environment=settings.ENVIRONMENT,
    )
