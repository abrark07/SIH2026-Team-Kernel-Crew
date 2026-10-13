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

    # Behaviour + anomaly (Card B)
    behavior_type: Optional[str] = Field(None, description="Persistent | Transient")
    behavior_status: Optional[str] = Field(
        None, description="Normal | Elevated | Abnormal"
    )
    anomaly_score: Optional[float] = Field(None, ge=0.0, le=100.0)
    anomaly_evidence: List[str] = Field(default_factory=list)

    # Priority
    priority_score: Optional[float] = Field(None, ge=0.0, le=10.0)
    risk_level: Optional[str] = Field(None, description="high | medium | low")
    population_nearby: Optional[int] = Field(
        None,
        description=(
            "Population within the impact radius. Null until a gridded "
            "population raster is integrated - never estimated."
        ),
    )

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


class EventBehavior(BaseModel):
    behavior_type: Optional[str] = None
    behavior_cluster: Optional[int] = None
    behavior_status: Optional[str] = None
    anomaly_score: Optional[float] = None
    anomaly_method: Optional[str] = None
    evidence: List[str] = Field(default_factory=list)


class EventPriority(BaseModel):
    score: Optional[float] = None
    risk_level: Optional[str] = None
    components: Dict[str, Any] = Field(default_factory=dict)
    population_nearby: Optional[int] = None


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
