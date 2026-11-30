"""
GET /api/v1/events          - list events (GeoJSON FeatureCollection)
GET /api/v1/events/{id}     - single event detail
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.dependencies import get_event_service
from app.schemas.events import EventDetail, EventFeatureCollection, EventNotFoundError

router = APIRouter(prefix="/events", tags=["Events"])


@router.get(
    "",
    response_model=EventFeatureCollection,
    summary="List thermal events (GeoJSON)",
    description=(
        "GeoJSON FeatureCollection of classified thermal events, highest "
        "priority first. Without a run_id this returns the most recent "
        "completed analysis run. The properties block carries the full "
        "display payload so the dashboard renders from one request."
    ),
)
async def list_events(
    run_id: Optional[str] = Query(None, description="Filter by analysis run ID"),
    classification: Optional[str] = Query(
        None, description="Industrial | Natural Fire | Uncertain"
    ),
    risk_level: Optional[str] = Query(None, description="high | medium | low"),
    behavior_status: Optional[str] = Query(
        None, description="Normal | Elevated | Abnormal"
    ),
    start_date: Optional[str] = Query(
        None, description="Events active on or after this date (YYYY-MM-DD)"
    ),
    end_date: Optional[str] = Query(
        None, description="Events active on or before this date (YYYY-MM-DD)"
    ),
    min_confidence: Optional[float] = Query(
        None, ge=0.0, le=1.0, description="Minimum classification confidence"
    ),
    min_priority: Optional[float] = Query(
        None, ge=0.0, le=10.0, description="Minimum priority score"
    ),
    limit: Optional[int] = Query(
        None, ge=1, le=5000, description="Maximum number of features to return"
    ),
    service=Depends(get_event_service),
) -> EventFeatureCollection:
    return await service.get_events(
        run_id=run_id,
        classification=classification,
        risk_level=risk_level,
        behavior_status=behavior_status,
        start_date=start_date,
        end_date=end_date,
        min_confidence=min_confidence,
        min_priority=min_priority,
        limit=limit,
    )


@router.get(
    "/{event_id}",
    response_model=EventDetail,
    responses={404: {"model": EventNotFoundError}},
    summary="Get event detail",
    description=(
        "Full detail for a single thermal event, including the "
        "classification and anomaly evidence chains and the priority "
        "score breakdown."
    ),
)
async def get_event(event_id: str, service=Depends(get_event_service)) -> EventDetail:
    result = await service.get_event_detail(event_id)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event '{event_id}' not found.",
        )
    return result
