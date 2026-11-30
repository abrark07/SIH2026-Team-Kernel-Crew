"""
GET /api/v1/reports/behavioural  - download a behavioural report as PDF
"""

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from app.core.dependencies import get_dashboard_service, get_event_repository
from app.services.report_service import ReportUnavailable, build_behavioural_report

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get(
    "/behavioural",
    summary="Behavioural report (PDF)",
    description=(
        "Generates a filing-quality PDF: scope, population-weighted priority "
        "ranking, and a detail block for every event flagged Elevated or "
        "Abnormal, each carrying its full evidence chain."
    ),
    responses={200: {"content": {"application/pdf": {}}}},
)
async def behavioural_report(
    run_id: Optional[str] = Query(None, description="Defaults to the latest completed run"),
    region: str = Query("India"),
    min_priority: Optional[float] = Query(None, ge=0.0, le=10.0),
    repository=Depends(get_event_repository),
    dashboard=Depends(get_dashboard_service),
):
    events = await repository.get_events(run_id=run_id, min_priority=min_priority)
    if not events:
        raise HTTPException(404, "No events available to report on.")

    summary = (await dashboard.get_summary()).model_dump()

    try:
        pdf = build_behavioural_report(
            events, summary=summary, region=region,
            run_id=run_id or summary.get("latest_run_id"),
        )
    except ReportUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    filename = f"geosentinel-behavioural-report-{stamp}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
