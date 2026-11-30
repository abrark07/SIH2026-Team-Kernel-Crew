"""
GET /api/v1/health

Health check that also reports whether the server is actually usable:
a FIRMS key, the OSM context dataset and the frozen ML artifacts all
have to be present for an analysis to produce real results.
"""

from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.dependencies import get_event_repository

router = APIRouter(tags=["Health"])

_BACKEND_ROOT = Path(__file__).resolve().parents[3]


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str
    firms_key_configured: bool
    osm_context_available: bool
    ml_artifacts_available: bool
    population_grid_available: bool
    sample_data_available: bool
    storage_backend: str
    alerts_enabled: bool
    latest_run_id: str | None = None


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Health check",
    description="Confirms the API is running and reports readiness of its dependencies.",
)
async def health_check() -> HealthResponse:
    settings = get_settings()
    artifacts = _BACKEND_ROOT / "app" / "ML" / "artifacts"

    return HealthResponse(
        version=settings.APP_VERSION,
        firms_key_configured=bool(settings.FIRMS_MAP_KEY),
        osm_context_available=(_BACKEND_ROOT / "data" / "osm_points.csv").exists(),
        population_grid_available=(_BACKEND_ROOT / "data" / "population_grid.npz").exists(),
        sample_data_available=(_BACKEND_ROOT / "data" / "viirs_jan2024_night.csv").exists(),
        storage_backend=settings.STORAGE_BACKEND,
        alerts_enabled=settings.ALERTS_ENABLED,
        ml_artifacts_available=(
            (artifacts / "scaler.joblib").exists()
            and (artifacts / "kmeans.joblib").exists()
        ),
        latest_run_id=get_event_repository().latest_run_id,
    )
