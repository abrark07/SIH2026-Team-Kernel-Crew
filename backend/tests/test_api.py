"""
End-to-end API tests.

Covers the chain the dashboard actually walks:

    POST /analysis/run -> background pipeline -> EventRepository
                       -> GET /events -> GET /events/{id}
                       -> GET /dashboard/summary

The regression this file exists to prevent: the analysis router and the
events router used to hold *separate* repository instances, so results
written by one were invisible to the other and /events returned an empty
collection forever.
"""

import json

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.dependencies import (
    get_event_repository,
    get_firms_service,
)
from app.main import app

API = "/api/v1"
INDIA_BBOX = [68.0, 6.0, 97.5, 37.5]


@pytest.fixture(scope="module")
def client(detection_records):
    """TestClient with FIRMS stubbed out and a clean event store."""
    get_settings().FIRMS_MAP_KEY = "test-map-key"

    async def fake_fetch(*_args, **_kwargs):
        return detection_records

    get_firms_service().fetch_firms_data = fake_fetch
    get_event_repository().clear()

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def completed_run(client):
    """Run one analysis and return its run_id."""
    response = client.post(
        f"{API}/analysis/run",
        json={
            "bbox": INDIA_BBOX,
            "start_date": "2026-03-01",
            "end_date": "2026-04-10",
        },
    )
    assert response.status_code == 202, response.text
    run_id = response.json()["run_id"]

    # TestClient runs background tasks before returning, so the run is done.
    status = client.get(f"{API}/analysis/runs/{run_id}").json()
    assert status["status"] == "completed", status
    return run_id


# --- health -----------------------------------------------------


def test_health_reports_dependency_readiness(client):
    body = client.get(f"{API}/health").json()
    assert body["status"] == "ok"
    assert body["ml_artifacts_available"] is True
    assert body["firms_key_configured"] is True


# --- analysis ---------------------------------------------------


def test_analysis_returns_immediately_with_run_id(client):
    response = client.post(
        f"{API}/analysis/run",
        json={"bbox": INDIA_BBOX, "start_date": "2026-03-01", "end_date": "2026-03-05"},
    )
    assert response.status_code == 202
    assert response.json()["run_id"].startswith("RUN-")


def test_oversized_window_is_rejected(client):
    response = client.post(
        f"{API}/analysis/run",
        json={"bbox": INDIA_BBOX, "start_date": "2020-01-01", "end_date": "2026-01-01"},
    )
    assert response.status_code == 422
    assert "exceeds" in response.json()["detail"]


def test_invalid_bbox_is_rejected(client):
    response = client.post(
        f"{API}/analysis/run",
        json={
            "bbox": [97.5, 6.0, 68.0, 37.5],   # west > east
            "start_date": "2026-03-01",
            "end_date": "2026-03-05",
        },
    )
    assert response.status_code == 422


def test_run_status_reports_counts(client, completed_run):
    body = client.get(f"{API}/analysis/runs/{completed_run}").json()
    assert body["status"] == "completed"
    assert body["detection_count"] > 0
    assert body["event_count"] > 0
    assert body["error"] is None


def test_unknown_run_returns_404(client):
    assert client.get(f"{API}/analysis/runs/RUN-9999").status_code == 404


# --- events: THE regression this suite exists for ----------------


def test_events_endpoint_serves_real_pipeline_output(client, completed_run):
    """
    The headline fix: /events must return the ML pipeline's events, not
    an empty collection. Before the repository bridge, this was always [].
    """
    body = client.get(f"{API}/events").json()
    assert body["type"] == "FeatureCollection"
    assert len(body["features"]) > 0, "/events is empty - the repository bridge is broken"
    assert body["run_id"] == completed_run


def test_feature_payload_is_complete_enough_to_render(client):
    """The dashboard renders from this one response; nothing may be missing."""
    feature = client.get(f"{API}/events").json()["features"][0]

    assert feature["geometry"]["type"] == "Point"
    longitude, latitude = feature["geometry"]["coordinates"]
    assert 60 < longitude < 100 and 5 < latitude < 40

    props = feature["properties"]
    for field in (
        "event_id", "name", "classification", "classification_confidence",
        "classification_evidence", "behavior_status", "anomaly_score",
        "priority_score", "risk_level", "active_days", "detection_count",
        "max_frp", "max_brightness", "persistence_pct", "first_detected",
    ):
        assert field in props, f"missing property: {field}"

    assert props["classification"] in {"Industrial", "Natural Fire", "Uncertain"}
    assert props["behavior_status"] in {"Normal", "Elevated", "Abnormal"}
    assert props["risk_level"] in {"high", "medium", "low"}
    assert 0 <= props["priority_score"] <= 10


def test_events_are_ordered_by_priority(client):
    scores = [
        f["properties"]["priority_score"]
        for f in client.get(f"{API}/events").json()["features"]
    ]
    assert scores == sorted(scores, reverse=True)


def test_response_is_json_serialisable_without_nan(client):
    """NaN is not valid JSON; the mapper must emit null instead."""
    raw = client.get(f"{API}/events").text
    assert "NaN" not in raw and "Infinity" not in raw
    json.loads(raw)


@pytest.mark.parametrize(
    "param,value,field",
    [
        ("classification", "Industrial", "classification"),
        ("risk_level", "high", "risk_level"),
        ("behavior_status", "Abnormal", "behavior_status"),
    ],
)
def test_filters_actually_filter(client, param, value, field):
    features = client.get(f"{API}/events", params={param: value}).json()["features"]
    assert len(features) > 0, f"no events matched {param}={value}"
    assert all(f["properties"][field] == value for f in features)


def test_min_priority_filter(client):
    features = client.get(f"{API}/events", params={"min_priority": 7.0}).json()["features"]
    assert all(f["properties"]["priority_score"] >= 7.0 for f in features)


def test_limit_is_respected(client):
    assert len(client.get(f"{API}/events", params={"limit": 3}).json()["features"]) == 3


def test_population_is_served_from_the_real_grid(client):
    """Population now comes from WorldPop and must reach the API."""
    from app.ML.exposure import get_population_grid
    if not get_population_grid().available:
        pytest.skip("population grid not installed")
    props = client.get(f"{API}/events").json()["features"][0]["properties"]
    assert props["population_nearby"] is not None
    assert props["population_nearby"] >= 0
    assert props["population_band"] in {
        "negligible", "low", "moderate", "high", "severe"
    }


def test_subtype_reaches_the_api(client):
    props = client.get(f"{API}/events").json()["features"][0]["properties"]
    assert props["subtype"] is not None


# --- event detail -----------------------------------------------


def test_event_detail_carries_full_evidence_chain(client):
    event_id = client.get(f"{API}/events").json()["features"][0]["properties"]["event_id"]
    body = client.get(f"{API}/events/{event_id}").json()

    assert body["event_id"] == event_id
    assert body["classification"]["evidence"], "classification evidence missing"
    assert body["behavior"]["evidence"], "anomaly evidence missing"
    assert body["priority"]["components"], "priority breakdown missing"
    expected = {"classification", "persistence", "thermal", "anomaly", "proximity"}
    components = set(body["priority"]["components"])
    # The population component is present whenever the grid is installed.
    assert expected <= components
    assert components <= expected | {"population"}
    assert body["spatial"]["spatial_diameter_km"] is not None
    assert body["industrial_context"]["nearest_osm"]


def test_unknown_event_returns_404(client):
    assert client.get(f"{API}/events/EVT-99999").status_code == 404


# --- dashboard --------------------------------------------------


def test_dashboard_summary_reflects_real_events(client, completed_run):
    summary = client.get(f"{API}/dashboard/summary").json()

    assert summary["has_data"] is True
    assert summary["latest_run_id"] == completed_run
    assert summary["total_events"] > 0
    assert summary["total_detections"] > 0
    assert summary["industrial_events"] >= 1
    assert summary["natural_fire_events"] >= 1
    assert 0 < summary["average_confidence"] <= 1

    parts = (
        summary["industrial_events"]
        + summary["natural_fire_events"]
        + summary["uncertain_events"]
    )
    assert parts == summary["total_events"], "class counts must partition the events"


def test_summary_matches_event_list(client):
    features = client.get(f"{API}/events").json()["features"]
    summary = client.get(f"{API}/dashboard/summary").json()
    assert summary["total_events"] == len(features)
    assert summary["high_risk_events"] == sum(
        1 for f in features if f["properties"]["risk_level"] == "high"
    )


# --- failure handling -------------------------------------------


def test_firms_failure_is_recorded_not_swallowed(client, detection_records):
    from app.services.firms_service import FirmsServiceError

    async def failing_fetch(*_args, **_kwargs):
        raise FirmsServiceError("simulated FIRMS outage")

    original = get_firms_service().fetch_firms_data
    get_firms_service().fetch_firms_data = failing_fetch
    try:
        run_id = client.post(
            f"{API}/analysis/run",
            json={
                "bbox": INDIA_BBOX,
                "start_date": "2026-03-01",
                "end_date": "2026-03-05",
            },
        ).json()["run_id"]

        status = client.get(f"{API}/analysis/runs/{run_id}").json()
        assert status["status"] == "failed"
        assert "FIRMS" in status["error"]
    finally:
        get_firms_service().fetch_firms_data = original


def test_missing_firms_key_returns_503(client):
    settings = get_settings()
    original = settings.FIRMS_MAP_KEY
    settings.FIRMS_MAP_KEY = ""
    try:
        response = client.post(
            f"{API}/analysis/run",
            json={
                "bbox": INDIA_BBOX,
                "start_date": "2026-03-01",
                "end_date": "2026-03-05",
            },
        )
        assert response.status_code == 503
        assert "FIRMS_MAP_KEY" in response.json()["detail"]
    finally:
        settings.FIRMS_MAP_KEY = original
