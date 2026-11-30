"""
Integration tests for the PostGIS/TimescaleDB repositories.

Skipped unless TEST_DATABASE_URL points at a live PostgreSQL server.
CI runs them against timescaledb-ha, which supplies PostGIS and
TimescaleDB, so the spatial schema and hypertable are exercised there.
Locally they run against any PostgreSQL 16; the spatial statements are
stripped so the non-spatial 90% is still covered.
"""

import os
import re
from pathlib import Path

import pytest

DSN = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="TEST_DATABASE_URL not set")

MIGRATION = Path(__file__).resolve().parents[1] / "migrations" / "001_init.sql"


def _strip_spatial(sql: str) -> str:
    sql = re.sub(r"CREATE EXTENSION[^;]+;", "", sql, flags=re.I)
    sql = re.sub(r"SELECT create_hypertable\([^;]+;", "", sql, flags=re.I)
    # geom is a multi-line generated-column declaration; match through to the
    # first line that ends the declaration with a comma.
    sql = re.sub(r"^[ \t]*(geom|geofence)\s+GEOMETRY\b.*?,[ \t]*$", "", sql,
                 flags=re.I | re.M | re.S)
    sql = re.sub(r"CREATE INDEX[^;]*USING GIST[^;]*;", "", sql, flags=re.I)
    return sql


async def _has_postgis(connection) -> bool:
    return bool(await connection.fetchval(
        "SELECT 1 FROM pg_available_extensions WHERE name = 'postgis'"
    ))


@pytest.fixture
async def pool():
    import asyncpg
    import app.db.session as session

    created = await asyncpg.create_pool(dsn=DSN)
    async with created.acquire() as connection:
        await connection.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        schema = MIGRATION.read_text()
        if not await _has_postgis(connection):
            schema = _strip_spatial(schema)
        await connection.execute(schema)

    session._pool = created
    yield created
    await created.close()
    session._pool = None


@pytest.mark.asyncio
async def test_run_lifecycle_round_trips(pool):
    from app.db.sql_repositories import SqlAnalysisRepository
    runs = SqlAnalysisRepository()

    first = await runs.create_run([68.0, 6.0, 97.5, 37.5], "2024-01-01", "2024-01-31")
    second = await runs.create_run([68.0, 6.0, 97.5, 37.5], "2024-02-01", "2024-02-28")
    assert first["run_id"] == "RUN-0001"
    assert second["run_id"] == "RUN-0002"

    await runs.update_run("RUN-0001", {
        "status": "completed", "detection_count": 13609, "event_count": 2,
    })
    stored = await runs.get_run("RUN-0001")
    assert stored["status"] == "completed"
    assert stored["detection_count"] == 13609
    assert await runs.get_run("RUN-9999") is None


@pytest.mark.asyncio
async def test_events_persist_filter_and_aggregate(pool, sample_api_events):
    from app.db.sql_repositories import SqlAnalysisRepository, SqlEventRepository
    runs, events = SqlAnalysisRepository(), SqlEventRepository()

    await runs.create_run([68.0, 6.0, 97.5, 37.5], "2024-01-01", "2024-01-31")
    await runs.update_run("RUN-0001", {"status": "completed"})
    await events.replace_run_events("RUN-0001", sample_api_events)

    stored = await events.get_events()
    assert len(stored) == len(sample_api_events)
    # Ordering is done by the database, not Python.
    scores = [e["priority_score"] for e in stored]
    assert scores == sorted(scores, reverse=True)
    # JSONB columns must survive the round trip as native structures.
    assert isinstance(stored[0]["classification_evidence"], list)
    assert isinstance(stored[0]["priority_components"], dict)

    assert len(await events.get_events(classification="Industrial")) == 1
    assert len(await events.get_events(risk_level="high")) == 1
    assert len(await events.get_events(behavior_status="Abnormal")) == 1
    assert len(await events.get_events(min_priority=8.0)) == 1
    assert len(await events.get_events(limit=1)) == 1

    summary = await events.get_summary_stats()
    assert summary["has_data"] is True
    assert summary["latest_run_id"] == "RUN-0001"
    assert summary["industrial_events"] == 1
    assert summary["natural_fire_events"] == 1
    assert (summary["industrial_events"] + summary["natural_fire_events"]
            + summary["uncertain_events"]) == summary["total_events"]


@pytest.mark.asyncio
async def test_detection_history_window(pool):
    from app.db.sql_repositories import SqlAnalysisRepository, SqlDetectionRepository
    runs, detections = SqlAnalysisRepository(), SqlDetectionRepository()
    await runs.create_run([68.0, 6.0, 97.5, 37.5], "2024-01-01", "2024-01-31")

    stored = await detections.store("RUN-0001", [
        {"acq_date": "2024-01-01", "latitude": 21.17, "longitude": 72.83,
         "frp": "3.2", "bright_ti4": "330", "bright_ti5": "295",
         "daynight": "N", "type": "2", "site_id": "S2110_7283"},
        {"acq_date": "2024-01-20", "latitude": 21.17, "longitude": 72.83,
         "frp": "4.1", "bright_ti4": "335", "bright_ti5": "297",
         "daynight": "N", "type": "2", "site_id": "S2110_7283"},
    ])
    assert stored == 2

    # Only the detection preceding the cut-off may feed a baseline.
    history = await detections.history_for_baselines("2024-01-15", window_days=90)
    assert len(history) == 1
