"""
POST /api/v1/analysis/run           - start an analysis
GET  /api/v1/analysis/runs          - list recent runs
GET  /api/v1/analysis/runs/{run_id} - poll one run
"""

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status

from app.core.config import get_settings
from app.core.dependencies import (
    get_analysis_repository, get_analysis_service, get_sample_data_service,
)
from app.schemas.analysis import (
    AnalysisRequest,
    AnalysisResponse,
    AnalysisRunStatus,
    AnalysisRunSummary,
    RunNotFoundError,
)

router = APIRouter(prefix="/analysis", tags=["Analysis"])


@router.post(
    "/run",
    response_model=AnalysisResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start an analysis run",
    description=(
        "Submit a bounding box and date range to begin thermal-anomaly "
        "analysis. Returns immediately with a run ID; the pipeline runs in "
        "the background. Poll GET /analysis/runs/{run_id} for progress, then "
        "GET /events for the classified results."
    ),
)
async def run_analysis(
    request: AnalysisRequest,
    background_tasks: BackgroundTasks,
    service=Depends(get_analysis_service),
) -> AnalysisResponse:
    settings = get_settings()

    if request.source == "sample":
        if not get_sample_data_service().available:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "The bundled sample dataset is missing from "
                    "backend/data/. Restore it or use source='firms'."
                ),
            )
    elif not settings.FIRMS_MAP_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "FIRMS_MAP_KEY is not configured, so live detections cannot "
                "be fetched. Set it in backend/.env, or run with "
                "source='sample' to use the bundled VIIRS dataset."
            ),
        )

    window_days = (request.end_date - request.start_date).days + 1
    if window_days > settings.MAX_ANALYSIS_DAYS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Requested window of {window_days} days exceeds the "
                f"{settings.MAX_ANALYSIS_DAYS}-day limit."
            ),
        )

    response = await service.start_analysis(request)
    background_tasks.add_task(service.execute_analysis, response.run_id, request)
    return response


@router.get(
    "/sample-coverage",
    summary="What the bundled sample dataset covers",
    description=(
        "Extent and period of the bundled VIIRS extract, so the UI can "
        "offer a demo run that is guaranteed to return results without a "
        "FIRMS key or a network connection."
    ),
)
async def sample_coverage(service=Depends(get_sample_data_service)):
    return service.coverage()


@router.get(
    "/runs",
    response_model=list[AnalysisRunSummary],
    summary="List recent analysis runs",
)
async def list_runs(repo=Depends(get_analysis_repository)) -> list[AnalysisRunSummary]:
    runs = await repo.list_runs()
    return [
        AnalysisRunSummary(
            run_id=run["run_id"],
            status=run["status"],
            created_at=run.get("created_at"),
            event_count=run.get("event_count"),
        )
        for run in runs
    ]


@router.get(
    "/runs/{run_id}",
    response_model=AnalysisRunStatus,
    responses={404: {"model": RunNotFoundError}},
    summary="Get analysis run status",
)
async def get_run_status(
    run_id: str, repo=Depends(get_analysis_repository)
) -> AnalysisRunStatus:
    run = await repo.get_run(run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis run '{run_id}' not found.",
        )
    return AnalysisRunStatus(**{
        key: run.get(key)
        for key in AnalysisRunStatus.model_fields
    })
