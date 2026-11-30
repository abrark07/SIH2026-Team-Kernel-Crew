"""
Data-access abstraction for analysis runs.

POC implementation: a thread-safe in-memory dictionary, so the backend
can track runs without a database.  Replace with PostgreSQL when the
database layer lands.
"""

import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def _now() -> str:
    """Timezone-aware UTC timestamp (datetime.utcnow() is deprecated)."""
    return datetime.now(timezone.utc).isoformat()


class AnalysisRepository:
    """Stores analysis run metadata."""

    def __init__(self) -> None:
        self._runs: Dict[str, Dict[str, Any]] = {}
        self._counter: int = 0
        self._lock = threading.Lock()

    async def create_run(
        self,
        bbox: List[float],
        start_date: str,
        end_date: str,
        source: str = "firms",
    ) -> Dict[str, Any]:
        """Create a new analysis run record and return its metadata."""
        with self._lock:
            self._counter += 1
            run_id = f"RUN-{self._counter:04d}"
            record = {
                "run_id": run_id,
                "bbox": bbox,
                "start_date": start_date,
                "end_date": end_date,
                "status": "queued",
                "message": "Analysis queued.",
                "created_at": _now(),
                "started_at": None,
                "completed_at": None,
                "detection_count": None,
                "event_count": None,
                "error": None,
                "source": source,
                "alerts_sent": None,
            }
            self._runs[run_id] = record
            return dict(record)

    async def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        """Return run metadata, or None."""
        with self._lock:
            run = self._runs.get(run_id)
            return dict(run) if run else None

    async def update_run(self, run_id: str, updates: Dict[str, Any]) -> None:
        """Merge *updates* into an existing run record."""
        with self._lock:
            if run_id in self._runs:
                self._runs[run_id].update(updates)

    async def list_runs(self, limit: int = 20) -> List[Dict[str, Any]]:
        """Return runs, most recent first."""
        with self._lock:
            runs = [dict(r) for r in self._runs.values()]
        return list(reversed(runs))[:limit]
