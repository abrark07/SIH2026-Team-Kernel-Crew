"""
PostGIS/TimescaleDB-backed repositories.

These are drop-in replacements for the in-memory repositories: identical
method signatures, so no service or route code changes. That boundary was
designed for exactly this swap.

What the database buys us that the in-memory store cannot:
  * events and runs survive a restart
  * radius and bbox filtering happen in PostGIS via GiST, not in Python
  * detection history accumulates in a TimescaleDB hypertable, which is
    what makes site-relative baselines possible at all
"""

import json
import logging
from typing import Any, Dict, List, Optional

from app.db.session import get_pool

logger = logging.getLogger(__name__)

_EVENT_COLUMNS = [
    "event_id", "run_id", "site_id", "name", "latitude", "longitude",
    "classification", "base_classification", "classification_confidence",
    "classification_evidence", "subtype", "subtype_confidence",
    "subtype_evidence", "is_industrial_incident", "is_subpixel_flare",
    "thermal_contrast_k", "behavior_type", "behavior_cluster",
    "behavior_status", "anomaly_score", "anomaly_method", "anomaly_evidence",
    "deviation_basis", "site_deviation", "growth_trend", "growth_trend_pct",
    "persistence_30d", "priority_score", "risk_level", "priority_basis",
    "priority_components", "population_nearby", "population_band",
    "exposure_radius_km", "land_cover", "first_detected", "last_detected",
    "active_days", "duration_days", "detection_count", "persistence_pct",
    "mean_frp", "max_frp", "frp_cv", "mean_brightness", "max_brightness",
    "spatial_diameter_km", "centroid_drift_km", "spread_rate_km_per_day",
    "burst_neighbor_count", "nearest_entity", "nearest_entity_label",
    "nearest_entity_km", "osm_attributed", "nearest_osm",
]
_JSON_COLUMNS = {
    "classification_evidence", "subtype_evidence", "anomaly_evidence",
    "priority_components", "nearest_osm",
}
_DATE_COLUMNS = {"first_detected", "last_detected"}
_DATE_INSERT_CASTS = {"first_detected", "last_detected"}


def _to_row(event: Dict[str, Any]) -> list:
    """Event dict -> positional row matching _EVENT_COLUMNS."""
    row = []
    for column in _EVENT_COLUMNS:
        value = event.get(column)
        if column in _JSON_COLUMNS:
            value = json.dumps(value if value is not None else ([] if column.endswith("evidence") else {}))
        row.append(value)
    return row


def _from_record(record) -> Dict[str, Any]:
    """asyncpg Record -> plain dict with JSON and dates normalised."""
    event = dict(record)
    for column in _JSON_COLUMNS:
        value = event.get(column)
        if isinstance(value, str):
            event[column] = json.loads(value)
    for column in _DATE_COLUMNS:
        if event.get(column) is not None:
            event[column] = event[column].isoformat()
    event.pop("geom", None)
    event.pop("created_at", None)
    return event


class SqlAnalysisRepository:
    """Analysis run metadata in PostgreSQL."""

    async def create_run(self, bbox, start_date, end_date) -> Dict[str, Any]:
        pool = get_pool()
        async with pool.acquire() as connection:
            run_id = await connection.fetchval(
                "SELECT 'RUN-' || LPAD((COALESCE(MAX(SUBSTRING(run_id FROM 5)::INT), 0) + 1)::TEXT, 4, '0') "
                "FROM analysis_runs"
            )
            record = await connection.fetchrow(
                """
                INSERT INTO analysis_runs (run_id, bbox, start_date, end_date, status, message)
                VALUES ($1, $2, $3::text::date, $4::text::date, 'queued', 'Analysis queued.')
                RETURNING *
                """,
                run_id, bbox, start_date, end_date,
            )
        return self._shape(record)

    async def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        async with get_pool().acquire() as connection:
            record = await connection.fetchrow(
                "SELECT * FROM analysis_runs WHERE run_id = $1", run_id
            )
        return self._shape(record) if record else None

    async def update_run(self, run_id: str, updates: Dict[str, Any]) -> None:
        allowed = {
            "status", "message", "error", "detection_count",
            "event_count", "started_at", "completed_at",
        }
        fields = {k: v for k, v in updates.items() if k in allowed}
        if not fields:
            return
        assignments = ", ".join(f"{k} = ${i + 2}" for i, k in enumerate(fields))
        async with get_pool().acquire() as connection:
            await connection.execute(
                f"UPDATE analysis_runs SET {assignments} WHERE run_id = $1",
                run_id, *fields.values(),
            )

    async def list_runs(self, limit: int = 20) -> List[Dict[str, Any]]:
        async with get_pool().acquire() as connection:
            records = await connection.fetch(
                "SELECT * FROM analysis_runs ORDER BY created_at DESC LIMIT $1", limit
            )
        return [self._shape(r) for r in records]

    @staticmethod
    def _shape(record) -> Dict[str, Any]:
        run = dict(record)
        for key in ("created_at", "started_at", "completed_at"):
            if run.get(key) is not None:
                run[key] = run[key].isoformat()
        for key in ("start_date", "end_date"):
            if run.get(key) is not None:
                run[key] = run[key].isoformat()
        run["bbox"] = list(run["bbox"]) if run.get("bbox") else None
        return run


class SqlEventRepository:
    """Classified events in PostGIS."""

    async def replace_run_events(self, run_id: str, events: List[Dict[str, Any]]) -> None:
        pool = get_pool()
        placeholders = ", ".join(
            f"${i + 1}::text::date" if c in _DATE_INSERT_CASTS else f"${i + 1}"
            for i, c in enumerate(_EVENT_COLUMNS)
        )
        columns = ", ".join(_EVENT_COLUMNS)

        async with pool.acquire() as connection:
            async with connection.transaction():
                await connection.execute("DELETE FROM events WHERE run_id = $1", run_id)
                if events:
                    await connection.executemany(
                        f"INSERT INTO events ({columns}) VALUES ({placeholders})",
                        [_to_row(e) for e in events],
                    )
                    # Populate the geometry column from the plain coordinates
                    # so PostGIS can index and query it.
                    await connection.execute(
                        "UPDATE events SET geom = ST_SetSRID(ST_MakePoint(longitude, latitude), 4326) "
                        "WHERE run_id = $1 AND geom IS NULL",
                        run_id,
                    )
        logger.info("Stored %d events for run %s in PostGIS", len(events), run_id)

    async def get_events(
        self, *, run_id=None, classification=None, risk_level=None,
        behavior_status=None, start_date=None, end_date=None,
        min_confidence=None, min_priority=None, limit=None, bbox=None,
    ) -> List[Dict[str, Any]]:
        clauses, params = [], []

        def add(clause: str, value):
            params.append(value)
            clauses.append(clause.format(n=len(params)))

        if run_id:
            add("run_id = ${n}", run_id)
        else:
            clauses.append(
                "run_id = (SELECT run_id FROM analysis_runs "
                "WHERE status = 'completed' ORDER BY created_at DESC LIMIT 1)"
            )
        if classification:
            add("classification ILIKE ${n}", classification)
        if risk_level:
            add("risk_level ILIKE ${n}", risk_level)
        if behavior_status:
            add("behavior_status ILIKE ${n}", behavior_status)
        if min_confidence is not None:
            add("classification_confidence >= ${n}", min_confidence)
        if min_priority is not None:
            add("priority_score >= ${n}", min_priority)
        if start_date:
            add("last_detected >= ${n}::text::date", start_date)
        if end_date:
            add("first_detected <= ${n}::text::date", end_date)
        if bbox:
            # The spatial filter the deck's "fast location queries" refers to.
            params.extend(bbox)
            n = len(params)
            clauses.append(
                f"ST_Intersects(geom, ST_MakeEnvelope(${n-3}, ${n-2}, ${n-1}, ${n}, 4326))"
            )

        where = " AND ".join(clauses) if clauses else "TRUE"
        sql = f"SELECT * FROM events WHERE {where} ORDER BY priority_score DESC NULLS LAST"
        if limit:
            params.append(limit)
            sql += f" LIMIT ${len(params)}"

        async with get_pool().acquire() as connection:
            records = await connection.fetch(sql, *params)
        return [_from_record(r) for r in records]

    async def get_event_by_id(self, event_id: str) -> Optional[Dict[str, Any]]:
        async with get_pool().acquire() as connection:
            record = await connection.fetchrow(
                "SELECT * FROM events WHERE event_id = $1", event_id
            )
        return _from_record(record) if record else None

    async def get_summary_stats(self) -> Dict[str, Any]:
        async with get_pool().acquire() as connection:
            latest = await connection.fetchval(
                "SELECT run_id FROM analysis_runs WHERE status = 'completed' "
                "ORDER BY created_at DESC LIMIT 1"
            )
            if latest is None:
                return {
                    "total_detections": 0, "total_events": 0, "industrial_events": 0,
                    "natural_fire_events": 0, "uncertain_events": 0,
                    "high_risk_events": 0, "abnormal_behavior_events": 0,
                    "elevated_behavior_events": 0, "average_confidence": 0.0,
                    "latest_run_id": None, "has_data": False,
                }
            record = await connection.fetchrow(
                """
                SELECT
                  COALESCE(SUM(detection_count), 0)                                  AS total_detections,
                  COUNT(*)                                                           AS total_events,
                  COUNT(*) FILTER (WHERE classification = 'Industrial')              AS industrial_events,
                  COUNT(*) FILTER (WHERE classification = 'Natural Fire')            AS natural_fire_events,
                  COUNT(*) FILTER (WHERE classification = 'Uncertain')               AS uncertain_events,
                  COUNT(*) FILTER (WHERE risk_level = 'high')                        AS high_risk_events,
                  COUNT(*) FILTER (WHERE behavior_status = 'Abnormal')               AS abnormal_behavior_events,
                  COUNT(*) FILTER (WHERE behavior_status = 'Elevated')               AS elevated_behavior_events,
                  COALESCE(AVG(classification_confidence), 0)                        AS average_confidence
                FROM events WHERE run_id = $1
                """,
                latest,
            )
        stats = dict(record)
        stats["average_confidence"] = round(float(stats["average_confidence"]), 3)
        stats["total_detections"] = int(stats["total_detections"])
        stats["latest_run_id"] = latest
        stats["has_data"] = True
        return stats

    @property
    def latest_run_id(self):
        return None   # resolved per-query in SQL

    def clear(self):
        """No-op: tests that need a clean database truncate it directly."""


class SqlDetectionRepository:
    """Raw detections in the TimescaleDB hypertable."""

    async def store(self, run_id: str, detections: List[Dict[str, Any]]) -> int:
        if not detections:
            return 0
        rows = [
            (
                d.get("acq_date"), float(d["latitude"]), float(d["longitude"]),
                _nullable_float(d.get("frp")), _nullable_float(d.get("bright_ti4")),
                _nullable_float(d.get("bright_ti5")), (d.get("daynight") or "N")[:1],
                d.get("satellite"), d.get("confidence"),
                _nullable_int(d.get("type")), d.get("site_id"), run_id,
            )
            for d in detections
        ]
        async with get_pool().acquire() as connection:
            async with connection.transaction():
                await connection.executemany(
                    """
                    INSERT INTO detections
                      (acq_date, latitude, longitude, frp, bright_ti4, bright_ti5,
                       daynight, satellite, confidence, firms_type, site_id, run_id)
                    VALUES ($1::text::timestamptz, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
                    """,
                    rows,
                )
                await connection.execute(
                    "UPDATE detections SET geom = ST_SetSRID(ST_MakePoint(longitude, latitude), 4326) "
                    "WHERE run_id = $1 AND geom IS NULL",
                    run_id,
                )
        logger.info("Stored %d detections for run %s", len(rows), run_id)
        return len(rows)

    async def history_for_baselines(self, before_date: str, window_days: int = 90):
        """Detections preceding *before_date*, for baseline computation."""
        async with get_pool().acquire() as connection:
            records = await connection.fetch(
                """
                SELECT acq_date, latitude, longitude, frp, bright_ti4, bright_ti5
                FROM detections
                WHERE acq_date <  $1::text::timestamptz
                  AND acq_date >= $1::text::timestamptz - ($2 || ' days')::interval
                """,
                before_date, str(window_days),
            )
        return [dict(r) for r in records]


def _nullable_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _nullable_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
