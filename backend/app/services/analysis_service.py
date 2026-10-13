"""
Analysis orchestration - the bridge between the API and the ML pipeline.

Flow
----
``start_analysis``  validates, creates a run record, returns immediately
                    with a run_id.  Never blocks the event loop.
``execute_analysis`` runs in the background: fetch FIRMS -> run the ML
                    pipeline in a worker thread -> map the result into
                    API-shaped event dicts -> persist them in the
                    EventRepository -> mark the run complete.

The ML pipeline is CPU-bound pandas/scikit-learn work, so it is dispatched
with ``asyncio.to_thread``; running it inline would freeze every other
request for the duration of the analysis.
"""

import asyncio
import logging
import math
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.config import get_settings
from app.repositories.analysis_repository import AnalysisRepository
from app.repositories.event_repository import EventRepository
from app.schemas.analysis import AnalysisRequest, AnalysisResponse
from app.services.firms_service import FirmsService, FirmsServiceError

logger = logging.getLogger(__name__)

OSM_DATA_PATH = Path(__file__).resolve().parents[2] / "data" / "osm_points.csv"

ENTITY_LABELS = {
    "industrial_zone": "Industrial zone",
    "factory": "Factory",
    "works": "Industrial works",
    "mine": "Mine / quarry",
    "brick": "Brick kiln",
    "depot": "Depot",
    "power": "Power plant",
    "other_industry": "Industrial site",
}

# Beyond this distance a "nearest entity" tells the analyst nothing useful.
NAME_ATTRIBUTION_MAX_KM = 10.0


def _clean(value: Any) -> Any:
    """JSON-safe scalar: NaN/Inf become None, numpy types become Python."""
    if value is None:
        return None
    if isinstance(value, float):
        return None if (math.isnan(value) or math.isinf(value)) else value
    if hasattr(value, "item"):
        try:
            return _clean(value.item())
        except (ValueError, AttributeError):
            return value
    return value


def _as_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    cleaned = _clean(value)
    try:
        return float(cleaned) if cleaned is not None else default
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: Optional[int] = None) -> Optional[int]:
    cleaned = _as_float(value)
    return int(cleaned) if cleaned is not None else default


def _as_date(value: Any) -> Optional[str]:
    cleaned = _clean(value)
    if cleaned is None:
        return None
    text = str(cleaned)
    return text[:10] if len(text) >= 10 else text


class AnalysisService:
    """Orchestrates an end-to-end analysis run."""

    def __init__(
        self,
        analysis_repo: AnalysisRepository,
        event_repo: EventRepository,
        firms_service: FirmsService,
    ) -> None:
        self._runs = analysis_repo
        self._events = event_repo
        self._firms = firms_service
        self._settings = get_settings()

    # --- public ---------------------------------------------------

    async def start_analysis(self, request: AnalysisRequest) -> AnalysisResponse:
        """Create the run record and return immediately."""
        run = await self._runs.create_run(
            bbox=request.bbox,
            start_date=request.start_date.isoformat(),
            end_date=request.end_date.isoformat(),
        )
        return AnalysisResponse(
            run_id=run["run_id"],
            status="queued",
            message=(
                "Analysis queued. Poll GET /api/v1/analysis/runs/{run_id} "
                "for progress, then GET /api/v1/events for results."
            ),
        )

    async def execute_analysis(self, run_id: str, request: AnalysisRequest) -> None:
        """
        Background worker: fetch, classify, persist.

        Never raises -- any failure is recorded on the run record so the
        frontend can surface it instead of polling a run that silently
        stopped.
        """
        await self._runs.update_run(
            run_id,
            {"status": "fetching", "message": "Fetching FIRMS detections..."},
        )

        try:
            detections = await self._firms.fetch_firms_data(
                bbox=request.bbox,
                start_date=request.start_date,
                end_date=request.end_date,
            )
        except FirmsServiceError as exc:
            logger.warning("Run %s: FIRMS fetch failed - %s", run_id, exc)
            await self._fail(run_id, f"FIRMS fetch failed: {exc}")
            return

        logger.info("Run %s: fetched %d FIRMS detections", run_id, len(detections))

        if not detections:
            await self._runs.update_run(
                run_id,
                {
                    "status": "completed",
                    "message": "No thermal detections found for this area and period.",
                    "detection_count": 0,
                    "event_count": 0,
                },
            )
            self._events.replace_run_events(run_id, [])
            return

        await self._runs.update_run(
            run_id,
            {
                "status": "running",
                "message": f"Classifying {len(detections)} detections...",
                "detection_count": len(detections),
            },
        )

        try:
            # CPU-bound: keep it off the event loop.
            events = await asyncio.to_thread(self._run_pipeline, run_id, detections)
        except Exception as exc:  # noqa: BLE001 - recorded on the run
            logger.exception("Run %s: ML pipeline failed", run_id)
            await self._fail(run_id, f"ML pipeline failed: {exc}")
            return

        self._events.replace_run_events(run_id, events)
        await self._runs.update_run(
            run_id,
            {
                "status": "completed",
                "message": f"Classified {len(events)} thermal events.",
                "event_count": len(events),
                "error": None,
            },
        )
        logger.info("Run %s: completed with %d events", run_id, len(events))

    # --- internals ------------------------------------------------

    async def _fail(self, run_id: str, message: str) -> None:
        await self._runs.update_run(
            run_id, {"status": "failed", "message": message, "error": message}
        )
        self._events.replace_run_events(run_id, [])

    def _run_pipeline(
        self, run_id: str, detections: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Synchronous pipeline execution (runs in a worker thread)."""
        import pandas as pd

        from app.ML.pipeline import MLPipeline

        osm_data = None
        if OSM_DATA_PATH.exists():
            osm_data = pd.read_csv(OSM_DATA_PATH)
            logger.info(
                "Run %s: loaded %d OSM context points", run_id, len(osm_data)
            )
        else:
            logger.warning(
                "Run %s: OSM dataset not found at %s - contextual evidence "
                "disabled; transient events will fall through to Uncertain.",
                run_id, OSM_DATA_PATH,
            )

        results = MLPipeline().predict(pd.DataFrame(detections), osm_data=osm_data)
        if results is None or len(results) == 0:
            return []

        return [
            self._to_api_event(run_id, row) for _, row in results.iterrows()
        ]

    @staticmethod
    def _to_api_event(run_id: str, row) -> Dict[str, Any]:
        """Map one ML pipeline row into the canonical API event shape."""
        latitude = _as_float(row.get("centroid_lat"), 0.0)
        longitude = _as_float(row.get("centroid_lon"), 0.0)

        entity = _clean(row.get("nearest_entity"))
        entity_km = _as_float(row.get("nearest_entity_km"))
        attributed = (
            entity is not None
            and entity_km is not None
            and entity_km <= NAME_ATTRIBUTION_MAX_KM
        )

        if attributed:
            label = ENTITY_LABELS.get(str(entity), str(entity).replace("_", " ").title())
            name = f"{label} - {latitude:.3f}, {longitude:.3f}"
        else:
            name = f"Unmapped thermal source - {latitude:.3f}, {longitude:.3f}"

        active_days = _as_int(row.get("active_days"), 0) or 0
        duration_days = _as_int(row.get("duration_days"), 1) or 1
        activity_frequency = _as_float(row.get("activity_frequency"), 0.0) or 0.0

        osm_distances = {
            key: _as_float(value)
            for key, value in row.items()
            if isinstance(key, str) and key.startswith("nearest_") and key.endswith("_km")
        }

        return {
            "event_id": f"EVT-{_as_int(row.get('event_id'), 0):05d}",
            "run_id": run_id,
            "name": name,

            # --- geometry ---
            "latitude": latitude,
            "longitude": longitude,

            # --- classification (Card A) ---
            "classification": str(_clean(row.get("final_prediction")) or "Uncertain"),
            "base_classification": str(_clean(row.get("base_prediction")) or "Uncertain"),
            "classification_confidence": _as_float(
                row.get("classification_confidence"), 0.0
            ),
            "classification_evidence": list(row.get("classification_evidence") or []),

            # --- behaviour + anomaly (Card B) ---
            "behavior_type": str(_clean(row.get("behavior_type")) or "Unknown"),
            "behavior_cluster": _as_int(row.get("behavior_cluster"), -1),
            "behavior_status": str(_clean(row.get("behavior_status")) or "Normal"),
            "anomaly_score": _as_float(row.get("anomaly_score"), 0.0),
            "anomaly_method": str(_clean(row.get("anomaly_method")) or "unavailable"),
            "anomaly_evidence": list(row.get("anomaly_evidence") or []),

            # --- priority ---
            "priority_score": _as_float(row.get("priority_score"), 0.0),
            "risk_level": str(_clean(row.get("risk_level")) or "low"),
            "priority_components": dict(row.get("priority_components") or {}),
            "population_nearby": _clean(row.get("population_nearby")),

            # --- temporal ---
            "first_detected": _as_date(row.get("start_date")),
            "last_detected": _as_date(row.get("end_date")),
            "active_days": active_days,
            "duration_days": duration_days,
            "detection_count": _as_int(row.get("detection_count"), 0),
            "activity_frequency": activity_frequency,
            "persistence_pct": int(round(activity_frequency * 100)),

            # --- thermal ---
            "mean_frp": _as_float(row.get("mean_frp"), 0.0),
            "max_frp": _as_float(row.get("max_frp"), 0.0),
            "frp_cv": _as_float(row.get("frp_cv"), 0.0),
            "mean_brightness": _as_float(row.get("mean_bright_ti4"), 0.0),
            "max_brightness": _as_float(row.get("max_bright_ti4"), 0.0),

            # --- spatial dynamics ---
            "spatial_diameter_km": _as_float(row.get("spatial_diameter_km"), 0.0),
            "centroid_drift_km": _as_float(row.get("centroid_drift_km"), 0.0),
            "spread_rate_km_per_day": _as_float(row.get("spread_rate_km_per_day"), 0.0),
            "burst_neighbor_count": _as_int(row.get("burst_neighbor_count"), 0),

            # --- industrial context ---
            "nearest_entity": str(entity) if attributed else None,
            "nearest_entity_label": (
                ENTITY_LABELS.get(str(entity), str(entity).replace("_", " ").title())
                if attributed else None
            ),
            "nearest_entity_km": entity_km,
            "osm_attributed": attributed,
            "nearest_osm": osm_distances,
        }
