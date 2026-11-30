"""
Alert subscriptions, evaluation and delivery audit.

GET  /api/v1/alerts/subscriptions
POST /api/v1/alerts/subscriptions
POST /api/v1/alerts/evaluate/{run_id}
GET  /api/v1/alerts/deliveries
"""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.dependencies import get_alert_service, get_event_service

router = APIRouter(prefix="/alerts", tags=["Alerts"])


class SubscriptionIn(BaseModel):
    label: str = Field(..., examples=["Gujarat industrial corridor"])
    channel: str = Field("whatsapp", description="whatsapp | sms")
    destination: str = Field(..., examples=["+919876543210"])
    min_priority: float = Field(7.0, ge=0.0, le=10.0)
    min_behavior: str = Field("Abnormal", description="Normal | Elevated | Abnormal")
    classifications: List[str] = Field(default_factory=lambda: ["Industrial"])
    bbox: Optional[List[float]] = Field(
        None, min_length=4, max_length=4,
        description="Geofence as [west, south, east, north]",
    )
    max_alerts_per_run: int = Field(
        10, ge=1, le=100,
        description=(
            "Budget per analysis run. Highest-priority events spend it "
            "first; the rest are suppressed with a reason."
        ),
    )


class SubscriptionOut(SubscriptionIn):
    id: int
    active: bool = True


class DeliveryOut(BaseModel):
    event_id: Optional[str] = None
    site_id: Optional[str] = None
    subscription_id: int
    status: str
    severity: Optional[str] = None
    reason: Optional[str] = None
    message: Optional[str] = None
    provider_id: Optional[str] = None


class EvaluationResult(BaseModel):
    run_id: str
    evaluated: int
    sent: int
    suppressed: int
    failed: int
    alerts_enabled: bool
    transport: str
    decisions: List[DeliveryOut]


@router.get("/subscriptions", response_model=List[SubscriptionOut],
            summary="List alert subscriptions")
async def list_subscriptions(service=Depends(get_alert_service)):
    return [s.__dict__ for s in service.subscriptions]


@router.post("/subscriptions", response_model=SubscriptionOut,
             status_code=status.HTTP_201_CREATED,
             summary="Create an alert subscription")
async def create_subscription(payload: SubscriptionIn, service=Depends(get_alert_service)):
    if payload.channel not in ("whatsapp", "sms"):
        raise HTTPException(422, "channel must be 'whatsapp' or 'sms'")
    return service.add_subscription(payload.model_dump()).__dict__


@router.post("/evaluate/{run_id}", response_model=EvaluationResult,
             summary="Evaluate a completed run against all subscriptions",
             description=(
                 "Applies every subscription's gate, then de-duplication and "
                 "cool-down, and dispatches what survives. Suppressions are "
                 "returned with their reason so 'why was I not paged?' is "
                 "always answerable."
             ))
async def evaluate_run(
    run_id: str,
    alerts=Depends(get_alert_service),
    events_service=Depends(get_event_service),
):
    collection = await events_service.get_events(run_id=run_id)
    if not collection.features:
        raise HTTPException(404, f"Run '{run_id}' has no events to evaluate.")

    events = await alerts.events_for_run(run_id)
    decisions = await alerts.evaluate_run(run_id, events, alerts.subscriptions)

    return EvaluationResult(
        run_id=run_id,
        evaluated=len(events),
        sent=sum(1 for d in decisions if d.status == "sent"),
        suppressed=sum(1 for d in decisions if d.status == "suppressed"),
        failed=sum(1 for d in decisions if d.status == "failed"),
        alerts_enabled=get_settings().ALERTS_ENABLED,
        transport=alerts.transport_name,
        decisions=[
            DeliveryOut(
                event_id=d.event_id, site_id=d.site_id,
                subscription_id=d.subscription_id, status=d.status,
                severity=d.severity, reason=d.reason, message=d.message,
                provider_id=d.provider_id,
            ) for d in decisions
        ],
    )


@router.get("/deliveries", response_model=List[DeliveryOut],
            summary="Delivery audit log")
async def list_deliveries(
    limit: int = Query(100, ge=1, le=1000),
    service=Depends(get_alert_service),
):
    rows = await service.deliveries(limit)
    return [
        DeliveryOut(
            event_id=r.get("event_id"), site_id=r.get("site_id"),
            subscription_id=r.get("subscription_id"), status=r.get("status"),
            severity=r.get("severity"), reason=r.get("suppress_reason"),
            message=r.get("message"), provider_id=r.get("provider_id"),
        ) for r in rows
    ]
