"""
Alert engine and report generation.

The alert tests focus on SUPPRESSION, because deciding not to send is the
hard part: an engine that pages on every run is an engine that gets muted.
"""

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.dependencies import get_alert_service, get_event_repository
from app.main import app
from app.services.alert_service import (
    AlertService, InMemoryDeliveryStore, Subscription, format_alert,
)

API = "/api/v1"


@pytest.fixture
def abnormal_event():
    return {
        "event_id": "EVT-00001", "run_id": "RUN-0001", "site_id": "S2110_7283",
        "name": "Industrial works - 21.170, 72.830",
        "latitude": 21.17, "longitude": 72.83,
        "classification": "Industrial", "subtype": "Steel & Metal",
        "behavior_status": "Abnormal", "priority_score": 8.3, "risk_level": "high",
        "population_nearby": 96014, "exposure_radius_km": 5.0, "max_frp": 4.8,
        "anomaly_evidence": ["Peak radiative power is 4.6x this site's own median"],
        "classification_evidence": ["Detected on 7 separate nights"],
        "active_days": 7, "duration_days": 8,
    }


@pytest.fixture
def subscription():
    return Subscription(id=1, label="Gujarat", channel="whatsapp",
                        destination="+919876543210")


@pytest.fixture
def service():
    get_settings().ALERTS_ENABLED = True
    return AlertService(delivery_store=InMemoryDeliveryStore())


# --- gating -----------------------------------------------------


async def test_qualifying_event_is_sent(service, abnormal_event, subscription):
    decisions = await service.evaluate_run("RUN-0001", [abnormal_event], [subscription])
    assert len(decisions) == 1
    assert decisions[0].status == "sent"


async def test_normal_behaviour_is_suppressed(service, abnormal_event, subscription):
    abnormal_event["behavior_status"] = "Normal"
    decisions = await service.evaluate_run("RUN-0001", [abnormal_event], [subscription])
    assert decisions[0].status == "suppressed"
    assert "below Abnormal" in decisions[0].reason


async def test_low_priority_is_suppressed(service, abnormal_event, subscription):
    abnormal_event["priority_score"] = 3.0
    decisions = await service.evaluate_run("RUN-0001", [abnormal_event], [subscription])
    assert decisions[0].status == "suppressed"
    assert "below" in decisions[0].reason


async def test_geofence_excludes_distant_events(service, abnormal_event, subscription):
    subscription.bbox = [77.0, 20.0, 80.0, 25.0]      # event is at 72.8E
    decisions = await service.evaluate_run("RUN-0001", [abnormal_event], [subscription])
    assert decisions[0].status == "suppressed"
    assert decisions[0].reason == "outside geofence"


async def test_unsubscribed_classification_is_suppressed(service, abnormal_event, subscription):
    abnormal_event["classification"] = "Natural Fire"
    decisions = await service.evaluate_run("RUN-0001", [abnormal_event], [subscription])
    assert decisions[0].status == "suppressed"


# --- de-duplication: the point of the whole engine ---------------


async def test_same_site_does_not_page_twice(service, abnormal_event, subscription):
    first = await service.evaluate_run("RUN-0001", [abnormal_event], [subscription])
    assert first[0].status == "sent"

    # Same site, next run, same severity: must be suppressed.
    repeat = dict(abnormal_event, event_id="EVT-00009", run_id="RUN-0002")
    second = await service.evaluate_run("RUN-0002", [repeat], [subscription])
    assert second[0].status == "suppressed"
    assert "cool-down" in second[0].reason


async def test_escalation_breaks_the_cooldown(service, abnormal_event, subscription):
    subscription.min_behavior = "Elevated"
    elevated = dict(abnormal_event, behavior_status="Elevated")
    first = await service.evaluate_run("RUN-0001", [elevated], [subscription])
    assert first[0].status == "sent"

    # Escalating Elevated -> Abnormal is new information, so it must page.
    escalated = dict(abnormal_event, event_id="EVT-00009", behavior_status="Abnormal")
    second = await service.evaluate_run("RUN-0002", [escalated], [subscription])
    assert second[0].status == "sent"


async def test_disabled_alerting_suppresses_but_still_records(abnormal_event, subscription):
    get_settings().ALERTS_ENABLED = False
    service = AlertService(delivery_store=InMemoryDeliveryStore())
    try:
        decisions = await service.evaluate_run("RUN-0001", [abnormal_event], [subscription])
        assert decisions[0].status == "suppressed"
        assert "disabled" in decisions[0].reason
        # The message is still composed, so a dry run shows what would be sent.
        assert decisions[0].message
    finally:
        get_settings().ALERTS_ENABLED = True


async def test_every_decision_is_audited(service, abnormal_event, subscription):
    await service.evaluate_run("RUN-0001", [abnormal_event], [subscription])
    rows = await service._store.list_deliveries()
    assert len(rows) == 1 and rows[0]["status"] == "sent"


# --- message content ---------------------------------------------


def test_alert_message_explains_itself(abnormal_event):
    message = format_alert(abnormal_event)
    assert "ABNORMAL" in message
    assert "Steel & Metal" in message
    assert "96,014" in message                     # population, formatted
    assert "4.6x" in message                       # the evidence, not just a verdict
    assert "21.1700" in message
    assert len(message) < 1200                     # fits a phone screen


# --- reports -----------------------------------------------------


def test_behavioural_report_renders_a_pdf(abnormal_event):
    from app.services.report_service import build_behavioural_report
    pdf = build_behavioural_report(
        [abnormal_event],
        summary={"total_events": 1, "total_detections": 19, "industrial_events": 1,
                 "natural_fire_events": 0, "uncertain_events": 0,
                 "abnormal_behavior_events": 1, "high_risk_events": 1},
        run_id="RUN-0001",
    )
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 2000


# --- API surface --------------------------------------------------


def test_alert_subscription_api_round_trip(detection_records):
    get_event_repository().clear()
    get_alert_service().reset()

    with TestClient(app) as client:
        created = client.post(f"{API}/alerts/subscriptions", json={
            "label": "Gujarat corridor", "channel": "whatsapp",
            "destination": "+919876543210", "min_priority": 7.0,
            "bbox": [68.0, 20.0, 75.0, 25.0],
        })
        assert created.status_code == 201
        assert created.json()["id"] == 1

        listed = client.get(f"{API}/alerts/subscriptions").json()
        assert len(listed) == 1
        assert listed[0]["label"] == "Gujarat corridor"

        assert client.post(f"{API}/alerts/subscriptions", json={
            "label": "bad", "channel": "pigeon", "destination": "x",
        }).status_code == 422


def test_report_endpoint_returns_pdf_or_404():
    get_event_repository().clear()
    with TestClient(app) as client:
        response = client.get(f"{API}/reports/behavioural")
        assert response.status_code == 404      # nothing analysed yet
