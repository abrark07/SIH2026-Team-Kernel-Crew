"""GET /api/v1/dashboard/summary"""

from fastapi import APIRouter, Depends

from app.core.dependencies import get_dashboard_service
from app.schemas.dashboard import DashboardSummary

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get(
    "/summary",
    response_model=DashboardSummary,
    summary="Dashboard summary statistics",
    description=(
        "Aggregate statistics for the most recent completed analysis run. "
        "`has_data` is false when no run has completed yet, so the UI can "
        "distinguish 'nothing analysed' from 'analysed, found nothing'."
    ),
)
async def get_summary(service=Depends(get_dashboard_service)) -> DashboardSummary:
    return await service.get_summary()
