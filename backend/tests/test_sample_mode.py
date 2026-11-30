"""
The offline demonstration path.

A prototype that only runs with a live API key and an internet connection
is not reliably demonstrable. These tests pin the property that matters:
the entire system -- ingest, classification, anomaly scoring, exposure,
baselines, alerts and reports -- works with no FIRMS key and no network.
"""

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.dependencies import (
    get_alert_service, get_event_repository, get_sample_data_service,
)
from app.main import app

API = "/api/v1"
INDIA = [68.0, 6.0, 97.5, 37.5]
ODISHA = [85.0, 21.0, 88.0, 24.0]


@pytest.fixture
def offline_client():
    """A client with NO FIRMS key configured, like a fresh clone."""
    settings = get_settings()
    original_key, original_alerts = settings.FIRMS_MAP_KEY, settings.ALERTS_ENABLED
    settings.FIRMS_MAP_KEY = ""
    settings.ALERTS_ENABLED = True
    get_event_repository().clear()
    # Cool-down state lives in the delivery log, so it must be cleared
    # too -- otherwise one test's alerts suppress the next test's.
    get_alert_service().reset()
    with TestClient(app) as client:
        yield client
    settings.FIRMS_MAP_KEY, settings.ALERTS_ENABLED = original_key, original_alerts


def test_bundled_dataset_is_present_and_described(offline_client):
    coverage = offline_client.get(f"{API}/analysis/sample-coverage").json()
    assert coverage["available"] is True
    assert coverage["detections"] > 10_000
    assert coverage["start_date"] == "2024-01-01"
    assert coverage["end_date"] == "2024-01-31"


def test_live_firms_is_refused_without_a_key(offline_client):
    response = offline_client.post(f"{API}/analysis/run", json={
        "bbox": INDIA, "start_date": "2024-01-01", "end_date": "2024-01-05",
        "source": "firms",
    })
    assert response.status_code == 503
    # The error must point at the way out, not just state the problem.
    assert "sample" in response.json()["detail"]


def test_full_pipeline_runs_with_no_key_and_no_network(offline_client):
    response = offline_client.post(f"{API}/analysis/run", json={
        "bbox": ODISHA, "start_date": "2024-01-15", "end_date": "2024-01-31",
        "source": "sample",
    })
    assert response.status_code == 202
    run_id = response.json()["run_id"]

    run = offline_client.get(f"{API}/analysis/runs/{run_id}").json()
    assert run["status"] == "completed"
    assert run["source"] == "sample"
    assert run["detection_count"] > 0
    assert run["event_count"] > 0

    features = offline_client.get(f"{API}/events").json()["features"]
    assert len(features) == run["event_count"]


def test_sample_run_produces_site_relative_baselines(offline_client):
    """
    Detections before the window become the baseline, so growth trend and
    site-relative deviation are demonstrable without a database.
    """
    offline_client.post(f"{API}/analysis/run", json={
        "bbox": ODISHA, "start_date": "2024-01-15", "end_date": "2024-01-31",
        "source": "sample",
    })
    features = offline_client.get(f"{API}/events").json()["features"]

    site_scored = [f for f in features if f["properties"]["deviation_basis"] == "site"]
    assert site_scored, "no event was scored against its own history"

    trended = [
        f for f in features
        if f["properties"]["growth_trend"] in ("rising", "stable", "declining")
    ]
    assert trended, "growth trend was never resolved"

    detail = offline_client.get(
        f"{API}/events/{site_scored[0]['properties']['event_id']}"
    ).json()
    assert detail["behavior"]["baseline_median_frp"] is not None
    assert detail["behavior"]["baseline_active_nights"] > 0
    assert any("own" in line for line in detail["behavior"]["evidence"])


def test_detail_carries_real_per_night_observations(offline_client):
    """The detail chart must plot observations, never a synthesised shape."""
    offline_client.post(f"{API}/analysis/run", json={
        "bbox": ODISHA, "start_date": "2024-01-15", "end_date": "2024-01-31",
        "source": "sample",
    })
    features = offline_client.get(f"{API}/events").json()["features"]
    multi_night = next(
        f for f in features if (f["properties"]["active_days"] or 0) >= 3
    )
    detail = offline_client.get(
        f"{API}/events/{multi_night['properties']['event_id']}"
    ).json()

    nightly = detail["thermal"]["nightly"]
    assert len(nightly) == multi_night["properties"]["active_days"]
    assert all(n["date"] and n["max_frp"] is not None for n in nightly)
    # Real observations carry real dates in the analysis window.
    assert all("2024-01" in n["date"] for n in nightly)
    # And the per-night peaks must be consistent with the event aggregate.
    assert max(n["max_frp"] for n in nightly) == pytest.approx(
        detail["thermal"]["max_frp"], rel=1e-3
    )


def test_alerts_dispatch_automatically_on_completion(offline_client):
    """A notification system that needs a human to press 'evaluate' is not one."""
    offline_client.post(f"{API}/alerts/subscriptions", json={
        "label": "Odisha corridor", "channel": "whatsapp",
        "destination": "+919876543210", "min_priority": 7.0,
        "max_alerts_per_run": 5,
    })
    run_id = offline_client.post(f"{API}/analysis/run", json={
        "bbox": ODISHA, "start_date": "2024-01-15", "end_date": "2024-01-31",
        "source": "sample",
    }).json()["run_id"]

    run = offline_client.get(f"{API}/analysis/runs/{run_id}").json()
    assert run["alerts_sent"] is not None
    # The budget is a hard ceiling, not a suggestion.
    assert run["alerts_sent"] <= 5

    deliveries = offline_client.get(f"{API}/alerts/deliveries?limit=1000").json()
    assert deliveries, "nothing was recorded"
    assert any(d["status"] == "sent" for d in deliveries)


def test_per_run_budget_suppresses_with_a_stated_reason(offline_client):
    offline_client.post(f"{API}/alerts/subscriptions", json={
        "label": "Tight budget", "channel": "sms",
        "destination": "+911234567890", "min_priority": 6.0,
        "max_alerts_per_run": 2,
    })
    offline_client.post(f"{API}/analysis/run", json={
        "bbox": ODISHA, "start_date": "2024-01-15", "end_date": "2024-01-31",
        "source": "sample",
    })
    response = offline_client.get(f"{API}/alerts/deliveries?limit=1000")
    assert response.status_code == 200, response.text
    deliveries = response.json()
    sent = [d for d in deliveries if d["status"] == "sent"]
    budgeted = [d for d in deliveries if d["reason"] and "budget" in d["reason"]]

    assert len(sent) <= 2
    assert budgeted, "budget suppressions were not recorded"


def test_report_generates_from_a_sample_run(offline_client):
    offline_client.post(f"{API}/analysis/run", json={
        "bbox": ODISHA, "start_date": "2024-01-15", "end_date": "2024-01-31",
        "source": "sample",
    })
    response = offline_client.get(f"{API}/reports/behavioural")
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF")


def test_invalid_source_is_rejected(offline_client):
    response = offline_client.post(f"{API}/analysis/run", json={
        "bbox": INDIA, "start_date": "2024-01-01", "end_date": "2024-01-05",
        "source": "telepathy",
    })
    assert response.status_code == 422


def test_nationwide_run_with_baselines_completes(offline_client):
    """
    Regression: writing site deviations into the anomaly column failed on
    larger frames, because pandas handed back a read-only view. Small
    fixtures did not catch it -- a nationwide run did.
    """
    run_id = offline_client.post(f"{API}/analysis/run", json={
        "bbox": INDIA, "start_date": "2024-01-15", "end_date": "2024-01-31",
        "source": "sample",
    }).json()["run_id"]

    run = offline_client.get(f"{API}/analysis/runs/{run_id}").json()
    assert run["status"] == "completed", run.get("error")
    assert run["event_count"] > 1000

    features = offline_client.get(f"{API}/events?limit=500").json()["features"]
    assert any(f["properties"]["deviation_basis"] == "site" for f in features)
