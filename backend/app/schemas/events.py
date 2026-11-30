"""
Pydantic models for the thermal-event endpoints.

GeoJSON FeatureCollection for the list endpoint (the map renders directly
from it, so the properties block carries everything the dashboard needs
without an N+1 round trip), plus a richer detail model.
"""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


# --- GeoJSON models (GET /api/v1/events) ------------------------


class EventProperties(BaseModel):
    """Properties block inside a GeoJSON Feature."""

    event_id: str
    run_id: Optional[str] = None
    name: Optional[str] = None

    # Classification (Card A)
    classification: Optional[str] = Field(
        None, description="Industrial | Natural Fire | Uncertain"
    )
    base_classification: Optional[str] = Field(
        None, description="Frozen V11 answer, kept for audit/comparison"
    )
    classification_confidence: Optional[float] = Field(None, ge=0.0, le=1.0)
    classification_evidence: List[str] = Field(default_factory=list)

    # Subtype (deck slide 6: multi-class subtype)
    subtype: Optional[str] = Field(
        None, description="Gas Flare | Thermal Power | Steel & Metal | Cement & Kiln | "
                          "Brick Kiln | Mining & Quarry | Agricultural Burning | Wildfire | ..."
    )
    subtype_confidence: Optional[float] = Field(None, ge=0.0, le=1.0)
    subtype_evidence: List[str] = Field(default_factory=list)
    is_subpixel_flare: Optional[bool] = Field(
        None, description="Diagnostic only - see docs/VALIDATION.md"
    )
    thermal_contrast_k: Optional[float] = None
    is_industrial_incident: Optional[bool] = Field(
        None, description="Short, thermally extreme event at a mapped facility"
    )

    # Behaviour + anomaly (Card B)
    behavior_type: Optional[str] = Field(None, description="Persistent | Transient")
    behavior_status: Optional[str] = Field(
        None, description="Normal | Elevated | Abnormal"
    )
    anomaly_score: Optional[float] = Field(None, ge=0.0, le=100.0)
    anomaly_evidence: List[str] = Field(default_factory=list)
    deviation_basis: Optional[str] = Field(
        None, description="'site' when scored against this site's own history, "
                          "'batch' when scored against the analysed population"
    )
    site_deviation: Optional[float] = Field(None, ge=0.0, le=100.0)
    growth_trend: Optional[str] = Field(None, description="rising | stable | declining | unknown")
    growth_trend_pct: Optional[float] = None
    persistence_30d: Optional[float] = Field(
        None, description="Fraction of the last 30 days this site was active"
    )

    # Priority
    priority_score: Optional[float] = Field(None, ge=0.0, le=10.0)
    risk_level: Optional[str] = Field(None, description="high | medium | low")
    population_nearby: Optional[int] = Field(
        None,
        description=(
            "Population within the exposure radius, from the WorldPop grid. "
            "Null when no grid is installed or the event lies outside its "
            "coverage - never estimated."
        ),
    )
    population_band: Optional[str] = Field(
        None, description="negligible | low | moderate | high | severe"
    )
    exposure_radius_km: Optional[float] = None
    land_cover: Optional[str] = None

    # Temporal
    first_detected: Optional[str] = None
    last_detected: Optional[str] = None
    active_days: Optional[int] = None
    duration_days: Optional[int] = None
    detection_count: Optional[int] = None
    persistence_pct: Optional[int] = Field(None, ge=0, le=100)

    # Thermal
    mean_frp: Optional[float] = None
    max_frp: Optional[float] = None
    mean_brightness: Optional[float] = None
    max_brightness: Optional[float] = None

    # Industrial context
    nearest_entity_label: Optional[str] = None
    nearest_entity_km: Optional[float] = None
    osm_attributed: Optional[bool] = None


class EventGeometry(BaseModel):
    """GeoJSON Point geometry."""

    type: str = "Point"
    coordinates: List[float] = Field(
        ..., min_length=2, max_length=2, description="[longitude, latitude]"
    )


class EventFeature(BaseModel):
    """A single GeoJSON Feature."""

    type: str = "Feature"
    geometry: EventGeometry
    properties: EventProperties


class EventFeatureCollection(BaseModel):
    """GeoJSON FeatureCollection returned by GET /api/v1/events."""

    type: str = "FeatureCollection"
    features: List[EventFeature] = Field(default_factory=list)
    run_id: Optional[str] = Field(
        None, description="Analysis run these features came from"
    )


# --- Detail models (GET /api/v1/events/{event_id}) --------------


class EventLocation(BaseModel):
    latitude: float
    longitude: float


class EventTemporal(BaseModel):
    first_detected: Optional[str] = None
    last_detected: Optional[str] = None
    active_days: Optional[int] = None
    duration_days: Optional[int] = None
    detection_count: Optional[int] = None
    activity_frequency: Optional[float] = None
    persistence_pct: Optional[int] = None


class EventThermal(BaseModel):
    mean_frp: Optional[float] = None
    max_frp: Optional[float] = None
    frp_cv: Optional[float] = None
    mean_brightness: Optional[float] = None
    max_brightness: Optional[float] = None
    nightly: List["NightlyObservation"] = Field(
        default_factory=list,
        description="Actual per-night observations; never synthesised.",
    )


class NightlyObservation(BaseModel):
    """One night of real observations for this event."""
    date: str
    max_frp: Optional[float] = None
    mean_frp: Optional[float] = None
    detections: Optional[int] = None


class EventSpatial(BaseModel):
    spatial_diameter_km: Optional[float] = None
    centroid_drift_km: Optional[float] = None
    spread_rate_km_per_day: Optional[float] = None
    burst_neighbor_count: Optional[int] = None


class IndustrialContext(BaseModel):
    nearest_entity: Optional[str] = None
    nearest_entity_label: Optional[str] = None
    nearest_entity_km: Optional[float] = None
    osm_attributed: Optional[bool] = None
    nearest_osm: Dict[str, Optional[float]] = Field(default_factory=dict)


class EventClassification(BaseModel):
    classification: Optional[str] = None
    base_classification: Optional[str] = None
    confidence: Optional[float] = Field(None, ge=0.0, le=1.0)
    evidence: List[str] = Field(default_factory=list)
    subtype: Optional[str] = None
    subtype_confidence: Optional[float] = None
    subtype_evidence: List[str] = Field(default_factory=list)
    is_industrial_incident: Optional[bool] = None
    is_subpixel_flare: Optional[bool] = None
    thermal_contrast_k: Optional[float] = None


class EventBehavior(BaseModel):
    behavior_type: Optional[str] = None
    behavior_cluster: Optional[int] = None
    behavior_status: Optional[str] = None
    anomaly_score: Optional[float] = None
    anomaly_method: Optional[str] = None
    deviation_basis: Optional[str] = None
    site_deviation: Optional[float] = None
    growth_trend: Optional[str] = None
    growth_trend_pct: Optional[float] = None
    persistence_30d: Optional[float] = None
    baseline_median_frp: Optional[float] = None
    baseline_active_nights: Optional[int] = None
    evidence: List[str] = Field(default_factory=list)


class EventPriority(BaseModel):
    score: Optional[float] = None
    risk_level: Optional[str] = None
    basis: Optional[str] = None
    components: Dict[str, Any] = Field(default_factory=dict)
    population_nearby: Optional[int] = None
    population_band: Optional[str] = None
    exposure_radius_km: Optional[float] = None


class EventDetail(BaseModel):
    """Full detail response for a single thermal event."""

    event_id: str
    run_id: Optional[str] = None
    name: Optional[str] = None
    location: EventLocation
    classification: EventClassification
    behavior: EventBehavior
    temporal: EventTemporal
    thermal: EventThermal
    spatial: EventSpatial
    industrial_context: IndustrialContext
    priority: EventPriority


# --- Error model ------------------------------------------------


class EventNotFoundError(BaseModel):
    """Body returned when an event_id does not exist."""

    detail: str = "Event not found"
