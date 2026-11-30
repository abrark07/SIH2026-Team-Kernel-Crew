"""
Business logic for thermal-event queries.

Translates stored event dicts into the Pydantic schemas the route layer
returns.  The GeoJSON properties block deliberately carries the full
display payload so the dashboard can render the map, the watchlist and
the filters from a single request.
"""

from typing import Optional

from app.repositories.event_repository import EventRepository
from app.schemas.events import (
    EventBehavior,
    EventClassification,
    EventDetail,
    EventFeature,
    EventFeatureCollection,
    EventGeometry,
    EventLocation,
    EventPriority,
    EventProperties,
    EventSpatial,
    EventTemporal,
    EventThermal,
    IndustrialContext,
)


class EventService:
    """Transforms stored event data into API response models."""

    def __init__(self, event_repo: EventRepository) -> None:
        self._repo = event_repo

    async def get_events(
        self,
        *,
        run_id: Optional[str] = None,
        classification: Optional[str] = None,
        risk_level: Optional[str] = None,
        behavior_status: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        min_confidence: Optional[float] = None,
        min_priority: Optional[float] = None,
        limit: Optional[int] = None,
    ) -> EventFeatureCollection:
        """Fetch filtered events as a GeoJSON FeatureCollection."""
        rows = await self._repo.get_events(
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

        features = [
            EventFeature(
                geometry=EventGeometry(
                    coordinates=[row["longitude"], row["latitude"]]
                ),
                properties=EventProperties(
                    event_id=row["event_id"],
                    run_id=row.get("run_id"),
                    name=row.get("name"),
                    classification=row.get("classification"),
                    base_classification=row.get("base_classification"),
                    classification_confidence=row.get("classification_confidence"),
                    classification_evidence=row.get("classification_evidence", []),
                    subtype=row.get("subtype"),
                    subtype_confidence=row.get("subtype_confidence"),
                    subtype_evidence=row.get("subtype_evidence", []),
                    is_subpixel_flare=row.get("is_subpixel_flare"),
                    thermal_contrast_k=row.get("thermal_contrast_k"),
                    is_industrial_incident=row.get("is_industrial_incident"),
                    behavior_type=row.get("behavior_type"),
                    behavior_status=row.get("behavior_status"),
                    anomaly_score=row.get("anomaly_score"),
                    anomaly_evidence=row.get("anomaly_evidence", []),
                    deviation_basis=row.get("deviation_basis"),
                    site_deviation=row.get("site_deviation"),
                    growth_trend=row.get("growth_trend"),
                    growth_trend_pct=row.get("growth_trend_pct"),
                    persistence_30d=row.get("persistence_30d"),
                    priority_score=row.get("priority_score"),
                    risk_level=row.get("risk_level"),
                    population_nearby=row.get("population_nearby"),
                    population_band=row.get("population_band"),
                    exposure_radius_km=row.get("exposure_radius_km"),
                    land_cover=row.get("land_cover"),
                    first_detected=row.get("first_detected"),
                    last_detected=row.get("last_detected"),
                    active_days=row.get("active_days"),
                    duration_days=row.get("duration_days"),
                    detection_count=row.get("detection_count"),
                    persistence_pct=row.get("persistence_pct"),
                    mean_frp=row.get("mean_frp"),
                    max_frp=row.get("max_frp"),
                    mean_brightness=row.get("mean_brightness"),
                    max_brightness=row.get("max_brightness"),
                    nearest_entity_label=row.get("nearest_entity_label"),
                    nearest_entity_km=row.get("nearest_entity_km"),
                    osm_attributed=row.get("osm_attributed"),
                ),
            )
            for row in rows
        ]

        return EventFeatureCollection(
            features=features,
            run_id=run_id or self._repo.latest_run_id,
        )

    async def get_event_detail(self, event_id: str) -> Optional[EventDetail]:
        """Full detail for one event, or None (the route maps that to 404)."""
        row = await self._repo.get_event_by_id(event_id)
        if row is None:
            return None

        return EventDetail(
            event_id=row["event_id"],
            run_id=row.get("run_id"),
            name=row.get("name"),
            location=EventLocation(
                latitude=row["latitude"], longitude=row["longitude"]
            ),
            classification=EventClassification(
                classification=row.get("classification"),
                base_classification=row.get("base_classification"),
                confidence=row.get("classification_confidence"),
                evidence=row.get("classification_evidence", []),
                subtype=row.get("subtype"),
                subtype_confidence=row.get("subtype_confidence"),
                subtype_evidence=row.get("subtype_evidence", []),
                is_industrial_incident=row.get("is_industrial_incident"),
                is_subpixel_flare=row.get("is_subpixel_flare"),
                thermal_contrast_k=row.get("thermal_contrast_k"),
            ),
            behavior=EventBehavior(
                behavior_type=row.get("behavior_type"),
                behavior_cluster=row.get("behavior_cluster"),
                behavior_status=row.get("behavior_status"),
                anomaly_score=row.get("anomaly_score"),
                anomaly_method=row.get("anomaly_method"),
                deviation_basis=row.get("deviation_basis"),
                site_deviation=row.get("site_deviation"),
                growth_trend=row.get("growth_trend"),
                growth_trend_pct=row.get("growth_trend_pct"),
                persistence_30d=row.get("persistence_30d"),
                baseline_median_frp=row.get("baseline_median_frp"),
                baseline_active_nights=row.get("baseline_active_nights"),
                evidence=row.get("anomaly_evidence", []),
            ),
            temporal=EventTemporal(
                first_detected=row.get("first_detected"),
                last_detected=row.get("last_detected"),
                active_days=row.get("active_days"),
                duration_days=row.get("duration_days"),
                detection_count=row.get("detection_count"),
                activity_frequency=row.get("activity_frequency"),
                persistence_pct=row.get("persistence_pct"),
            ),
            thermal=EventThermal(
                mean_frp=row.get("mean_frp"),
                max_frp=row.get("max_frp"),
                frp_cv=row.get("frp_cv"),
                mean_brightness=row.get("mean_brightness"),
                max_brightness=row.get("max_brightness"),
                nightly=row.get("nightly", []),
            ),
            spatial=EventSpatial(
                spatial_diameter_km=row.get("spatial_diameter_km"),
                centroid_drift_km=row.get("centroid_drift_km"),
                spread_rate_km_per_day=row.get("spread_rate_km_per_day"),
                burst_neighbor_count=row.get("burst_neighbor_count"),
            ),
            industrial_context=IndustrialContext(
                nearest_entity=row.get("nearest_entity"),
                nearest_entity_label=row.get("nearest_entity_label"),
                nearest_entity_km=row.get("nearest_entity_km"),
                osm_attributed=row.get("osm_attributed"),
                nearest_osm=row.get("nearest_osm", {}),
            ),
            priority=EventPriority(
                score=row.get("priority_score"),
                risk_level=row.get("risk_level"),
                basis=row.get("priority_basis"),
                components=row.get("priority_components", {}),
                population_nearby=row.get("population_nearby"),
                population_band=row.get("population_band"),
                exposure_radius_km=row.get("exposure_radius_km"),
            ),
        )
