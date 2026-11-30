"""
Data-access layer for thermal events.

POC implementation: an in-memory store, written by the analysis service
once the ML pipeline finishes and read by the events / dashboard
endpoints.  This is what closes the gap that previously made
`GET /events` return an empty collection forever.

Events are stored per analysis run.  A query without an explicit
``run_id`` resolves to the most recent completed run, which is what the
dashboard wants by default.

Swapping in PostGIS later means reimplementing these five methods; no
service or route code needs to change.
"""

import logging
import threading
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class EventRepository:
    """Thin, thread-safe data-access layer for thermal events."""

    def __init__(self) -> None:
        # run_id -> list of event dicts
        self._events_by_run: Dict[str, List[Dict[str, Any]]] = {}
        # event_id -> event dict (across all runs; later runs win)
        self._events_by_id: Dict[str, Dict[str, Any]] = {}
        self._latest_run_id: Optional[str] = None
        self._lock = threading.Lock()

    # --- writes -------------------------------------------------

    def replace_run_events(self, run_id: str, events: List[Dict[str, Any]]) -> None:
        """
        Store (or overwrite) the full event set for one analysis run and
        mark it as the latest run.
        """
        with self._lock:
            self._events_by_run[run_id] = events
            for event in events:
                self._events_by_id[event["event_id"]] = event
            self._latest_run_id = run_id

        logger.info("Stored %d events for run %s", len(events), run_id)

    def clear(self) -> None:
        """Drop everything (used by tests)."""
        with self._lock:
            self._events_by_run.clear()
            self._events_by_id.clear()
            self._latest_run_id = None

    # --- reads --------------------------------------------------

    @property
    def latest_run_id(self) -> Optional[str]:
        return self._latest_run_id

    def _resolve(self, run_id: Optional[str]) -> List[Dict[str, Any]]:
        """Events for an explicit run, else the most recent run."""
        with self._lock:
            if run_id is not None:
                return list(self._events_by_run.get(run_id, []))
            if self._latest_run_id is None:
                return []
            return list(self._events_by_run.get(self._latest_run_id, []))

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
    ) -> List[Dict[str, Any]]:
        """Return event dicts matching the given filters, highest priority first."""
        rows = self._resolve(run_id)

        def matches(event: Dict[str, Any]) -> bool:
            if classification and str(
                event.get("classification", "")
            ).lower() != classification.lower():
                return False
            if risk_level and str(
                event.get("risk_level", "")
            ).lower() != risk_level.lower():
                return False
            if behavior_status and str(
                event.get("behavior_status", "")
            ).lower() != behavior_status.lower():
                return False
            if min_confidence is not None:
                confidence = event.get("classification_confidence")
                if confidence is None or confidence < min_confidence:
                    return False
            if min_priority is not None:
                priority = event.get("priority_score")
                if priority is None or priority < min_priority:
                    return False
            # Date filters compare against the event's active window.
            if start_date and (event.get("last_detected") or "") < start_date:
                return False
            if end_date and (event.get("first_detected") or "") > end_date:
                return False
            return True

        filtered = [event for event in rows if matches(event)]
        filtered.sort(key=lambda e: e.get("priority_score") or 0.0, reverse=True)

        if limit is not None:
            filtered = filtered[:limit]
        return filtered

    async def get_event_by_id(self, event_id: str) -> Optional[Dict[str, Any]]:
        """Return a single event dict, or None if not found."""
        with self._lock:
            event = self._events_by_id.get(event_id)
        return dict(event) if event else None

    async def get_summary_stats(self) -> Dict[str, Any]:
        """Aggregate statistics over the most recent run."""
        rows = self._resolve(None)

        if not rows:
            return {
                "total_detections": 0,
                "total_events": 0,
                "industrial_events": 0,
                "natural_fire_events": 0,
                "uncertain_events": 0,
                "high_risk_events": 0,
                "abnormal_behavior_events": 0,
                "elevated_behavior_events": 0,
                "average_confidence": 0.0,
                "latest_run_id": self._latest_run_id,
                "has_data": False,
            }

        def count(field: str, value: str) -> int:
            return sum(1 for e in rows if e.get(field) == value)

        confidences = [
            e["classification_confidence"]
            for e in rows
            if e.get("classification_confidence") is not None
        ]

        return {
            "total_detections": sum(int(e.get("detection_count") or 0) for e in rows),
            "total_events": len(rows),
            "industrial_events": count("classification", "Industrial"),
            "natural_fire_events": count("classification", "Natural Fire"),
            "uncertain_events": count("classification", "Uncertain"),
            "high_risk_events": count("risk_level", "high"),
            "abnormal_behavior_events": count("behavior_status", "Abnormal"),
            "elevated_behavior_events": count("behavior_status", "Elevated"),
            "average_confidence": (
                round(sum(confidences) / len(confidences), 3) if confidences else 0.0
            ),
            "latest_run_id": self._latest_run_id,
            "has_data": True,
        }
