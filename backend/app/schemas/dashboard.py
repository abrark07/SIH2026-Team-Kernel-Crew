"""Pydantic models for the dashboard summary endpoint."""

from typing import Optional

from pydantic import BaseModel, Field


class DashboardSummary(BaseModel):
    """Response for GET /api/v1/dashboard/summary."""

    total_detections: int = Field(0, description="Raw FIRMS detections behind these events")
    total_events: int = Field(0, description="Clustered thermal events")
    industrial_events: int = Field(0, description="Events classified Industrial")
    natural_fire_events: int = Field(0, description="Events classified Natural Fire")
    uncertain_events: int = Field(0, description="Events with an uncertain classification")
    high_risk_events: int = Field(0, description="Events at high risk level")
    abnormal_behavior_events: int = Field(0, description="Events flagged Abnormal")
    elevated_behavior_events: int = Field(0, description="Events flagged Elevated")
    average_confidence: float = Field(0.0, description="Mean classification confidence")
    latest_run_id: Optional[str] = Field(None, description="Run these figures describe")
    has_data: bool = Field(
        False,
        description="False when no analysis has completed yet - the UI should "
                    "say so rather than render zeros as a result.",
    )
