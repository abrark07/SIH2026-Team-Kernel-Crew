"""
Alert engine: WhatsApp / SMS dispatch for industrial thermal anomalies.

De-duplication is the whole product
-----------------------------------
A detector that pages every night is a detector that gets muted. The hard
part of alerting is not sending a message; it is deciding *not* to send
one. This engine therefore implements:

  * **Site-level de-duplication** -- alerts key on the stable ``site_id``,
    not the per-run ``event_id``, so the same refinery flaring across ten
    consecutive runs pages once, not ten times.
  * **A cool-down window** -- no repeat for the same site and subscription
    inside ``ALERT_COOLDOWN_HOURS``.
  * **Escalation-only re-alerting** -- a site already alerted at Elevated
    pages again if it reaches Abnormal, because that is new information.
  * **A per-run budget** -- even after gating and de-duplication, a
    nationwide sweep can qualify dozens of sites at once. Dispatching all
    of them is indistinguishable from spam. Each subscription therefore
    has a budget, and the highest-priority events spend it first; the
    remainder are suppressed with a reason that names the budget, so
    nothing is lost from the audit trail.

Every decision, including every suppression and its reason, is written to
``alert_deliveries``. An operations team must be able to ask "why did I
not get paged?" and receive an answer.

Transports
----------
``TwilioTransport`` for production, ``ConsoleTransport`` for development
and tests. The service never imports Twilio unless it is configured, so
the dependency stays optional.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from app.core.config import get_settings

logger = logging.getLogger(__name__)

SEVERITY_ORDER = {"Normal": 0, "Elevated": 1, "Abnormal": 2}


@dataclass
class Subscription:
    """Who gets told about what."""
    id: int
    label: str
    channel: str                       # "whatsapp" | "sms"
    destination: str
    min_priority: float = 7.0
    min_behavior: str = "Abnormal"
    classifications: List[str] = field(default_factory=lambda: ["Industrial"])
    bbox: Optional[List[float]] = None   # [west, south, east, north]
    max_alerts_per_run: int = 10
    active: bool = True

    def covers(self, event: Dict[str, Any]) -> bool:
        """Does this event fall inside the subscription's geofence?"""
        if not self.bbox:
            return True
        west, south, east, north = self.bbox
        return (west <= event["longitude"] <= east
                and south <= event["latitude"] <= north)


@dataclass
class AlertDecision:
    """The outcome for one event/subscription pair, always recorded."""
    event_id: str
    site_id: Optional[str]
    subscription_id: int
    status: str                        # sent | suppressed | failed
    severity: str
    reason: Optional[str] = None
    message: Optional[str] = None
    provider_id: Optional[str] = None


class ConsoleTransport:
    """Development transport: logs instead of sending."""
    name = "console"

    async def send(self, channel: str, destination: str, message: str) -> str:
        logger.info("[ALERT:%s -> %s]\n%s", channel, destination, message)
        return f"console-{datetime.now(timezone.utc).timestamp():.0f}"


class TwilioTransport:
    """Production transport. Twilio is imported only when configured."""
    name = "twilio"

    def __init__(self, settings):
        from twilio.rest import Client           # noqa: PLC0415 - optional dep
        self._client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        self._from_whatsapp = settings.TWILIO_FROM_WHATSAPP
        self._from_sms = settings.TWILIO_FROM_SMS

    async def send(self, channel: str, destination: str, message: str) -> str:
        if channel == "whatsapp":
            sender, recipient = self._from_whatsapp, f"whatsapp:{destination.lstrip('whatsapp:')}"
        else:
            sender, recipient = self._from_sms, destination
        created = self._client.messages.create(body=message, from_=sender, to=recipient)
        return created.sid


def build_transport():
    """Twilio when credentials are present, console otherwise."""
    settings = get_settings()
    if settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN:
        try:
            return TwilioTransport(settings)
        except ImportError:
            logger.warning(
                "Twilio credentials are set but the twilio package is not "
                "installed; falling back to the console transport."
            )
    return ConsoleTransport()


def format_alert(event: Dict[str, Any]) -> str:
    """
    Compose the message.

    It must explain itself in one screen: an alert that only says
    "anomaly detected" forces the recipient to open a laptop, which
    defeats the point of a phone alert.
    """
    lines = [
        f"GeoSentinel {event.get('behavior_status', '').upper()} - "
        f"{event.get('classification', 'Unknown')}",
        "",
        event.get("name", event.get("event_id", "")),
        f"Location: {event['latitude']:.4f}, {event['longitude']:.4f}",
    ]
    if event.get("subtype") and event["subtype"] != "Unclassified":
        lines.append(f"Type: {event['subtype']}")
    lines.append(
        f"Priority {event.get('priority_score', 0):.1f}/10 "
        f"({str(event.get('risk_level', '')).upper()} risk)"
    )
    if event.get("population_nearby") is not None:
        lines.append(
            f"Population within {event.get('exposure_radius_km', 5):.0f} km: "
            f"{event['population_nearby']:,}"
        )
    if event.get("max_frp") is not None:
        lines.append(f"Peak radiative power: {event['max_frp']:.1f} MW")

    evidence = (event.get("anomaly_evidence") or [])[:2]
    if evidence:
        lines.append("")
        lines.append("Why:")
        lines.extend(f"- {line}" for line in evidence)

    classification_evidence = (event.get("classification_evidence") or [])[:1]
    if classification_evidence:
        lines.append(f"- {classification_evidence[0]}")

    lines.append("")
    lines.append(f"Event {event.get('event_id')} - run {event.get('run_id')}")
    return "\n".join(lines)


class AlertService:
    """Evaluates completed runs against subscriptions and dispatches."""

    def __init__(self, delivery_store=None, transport=None):
        self._store = delivery_store
        self._transport = transport or build_transport()
        self._settings = get_settings()

    # --- gating ---------------------------------------------------

    def _qualifies(self, event: Dict[str, Any], subscription: Subscription) -> Optional[str]:
        """Return a suppression reason, or None when the event qualifies."""
        if not subscription.active:
            return "subscription inactive"
        if event.get("classification") not in subscription.classifications:
            return f"classification {event.get('classification')} not subscribed"
        if not subscription.covers(event):
            return "outside geofence"

        severity = SEVERITY_ORDER.get(event.get("behavior_status", "Normal"), 0)
        required = SEVERITY_ORDER.get(subscription.min_behavior, 2)
        if severity < required:
            return f"behaviour {event.get('behavior_status')} below {subscription.min_behavior}"

        priority = event.get("priority_score") or 0.0
        if priority < subscription.min_priority:
            return f"priority {priority:.1f} below {subscription.min_priority:.1f}"
        return None

    async def _recent_delivery(self, subscription_id: int, site_id: str):
        """Most recent sent alert for this site and subscription."""
        if self._store is None or site_id is None:
            return None
        return await self._store.last_delivery(subscription_id, site_id)

    async def evaluate_run(
        self, run_id: str, events: List[Dict[str, Any]],
        subscriptions: List[Subscription],
    ) -> List[AlertDecision]:
        """
        Decide and dispatch for one completed run.

        Returns every decision, including suppressions, so the caller can
        persist a complete audit trail.
        """
        decisions: List[AlertDecision] = []
        cooldown = timedelta(hours=self._settings.ALERT_COOLDOWN_HOURS)
        now = datetime.now(timezone.utc)

        for subscription in subscriptions:
            # Spend the budget on the most important events first.
            ordered = sorted(
                events, key=lambda e: e.get("priority_score") or 0.0, reverse=True
            )
            budget = max(int(subscription.max_alerts_per_run), 0)
            spent = 0

            for event in ordered:
                severity = event.get("behavior_status", "Normal")
                reason = self._qualifies(event, subscription)
                if reason:
                    decisions.append(AlertDecision(
                        event_id=event["event_id"], site_id=event.get("site_id"),
                        subscription_id=subscription.id, status="suppressed",
                        severity=severity, reason=reason,
                    ))
                    continue

                previous = await self._recent_delivery(subscription.id, event.get("site_id"))
                if previous:
                    age = now - previous["created_at"]
                    escalated = (
                        SEVERITY_ORDER.get(severity, 0)
                        > SEVERITY_ORDER.get(previous.get("severity", "Normal"), 0)
                    )
                    if age < cooldown and not escalated:
                        decisions.append(AlertDecision(
                            event_id=event["event_id"], site_id=event.get("site_id"),
                            subscription_id=subscription.id, status="suppressed",
                            severity=severity,
                            reason=(
                                f"cool-down: site alerted "
                                f"{age.total_seconds() / 3600:.1f}h ago at "
                                f"{previous.get('severity')}"
                            ),
                        ))
                        continue

                if spent >= budget:
                    decisions.append(AlertDecision(
                        event_id=event["event_id"], site_id=event.get("site_id"),
                        subscription_id=subscription.id, status="suppressed",
                        severity=severity,
                        reason=(
                            f"per-run budget of {budget} alerts already spent on "
                            "higher-priority events"
                        ),
                    ))
                    continue

                message = format_alert(event)
                if not self._settings.ALERTS_ENABLED:
                    decisions.append(AlertDecision(
                        event_id=event["event_id"], site_id=event.get("site_id"),
                        subscription_id=subscription.id, status="suppressed",
                        severity=severity, reason="alerting disabled (ALERTS_ENABLED=false)",
                        message=message,
                    ))
                    continue

                try:
                    provider_id = await self._transport.send(
                        subscription.channel, subscription.destination, message
                    )
                    spent += 1
                    decisions.append(AlertDecision(
                        event_id=event["event_id"], site_id=event.get("site_id"),
                        subscription_id=subscription.id, status="sent",
                        severity=severity, message=message, provider_id=provider_id,
                    ))
                except Exception as exc:  # noqa: BLE001 - a failed send is data
                    logger.exception("Alert dispatch failed")
                    decisions.append(AlertDecision(
                        event_id=event["event_id"], site_id=event.get("site_id"),
                        subscription_id=subscription.id, status="failed",
                        severity=severity, reason=str(exc), message=message,
                    ))

        sent = sum(1 for d in decisions if d.status == "sent")
        logger.info(
            "Alert evaluation for run %s: %d sent, %d suppressed, %d failed",
            run_id, sent,
            sum(1 for d in decisions if d.status == "suppressed"),
            sum(1 for d in decisions if d.status == "failed"),
        )

        if self._store is not None:
            await self._store.record(run_id, decisions)
        return decisions


class InMemoryDeliveryStore:
    """
    Delivery log for the memory backend and for tests.

    A nationwide run produces one decision per event per subscription, so
    the log is bounded here to keep memory flat. Sent and failed
    decisions are always kept; routine suppressions are trimmed first,
    because "we did not page you about 4,000 low-priority events" is not
    information anyone needs retained. The SQL backend persists all of it.
    """

    MAX_ROWS = 5000

    def __init__(self):
        self._rows: List[Dict[str, Any]] = []

    def _trim(self) -> None:
        if len(self._rows) <= self.MAX_ROWS:
            return
        important = [r for r in self._rows if r["status"] in ("sent", "failed")]
        suppressed = [r for r in self._rows if r["status"] == "suppressed"]
        keep = self.MAX_ROWS - len(important)
        self._rows = important + (suppressed[-keep:] if keep > 0 else [])
        self._rows.sort(key=lambda r: r["created_at"])

    async def record(self, run_id: str, decisions: List[AlertDecision]) -> None:
        now = datetime.now(timezone.utc)
        for decision in decisions:
            self._rows.append({
                "run_id": run_id, "created_at": now,
                "subscription_id": decision.subscription_id,
                "event_id": decision.event_id, "site_id": decision.site_id,
                "severity": decision.severity, "status": decision.status,
                "suppress_reason": decision.reason, "message": decision.message,
                "provider_id": decision.provider_id,
            })
        self._trim()

    async def last_delivery(self, subscription_id: int, site_id: str):
        sent = [
            r for r in self._rows
            if r["subscription_id"] == subscription_id
            and r["site_id"] == site_id
            and r["status"] == "sent"
        ]
        return max(sent, key=lambda r: r["created_at"]) if sent else None

    async def list_deliveries(self, limit: int = 100):
        return sorted(self._rows, key=lambda r: r["created_at"], reverse=True)[:limit]

    def clear(self) -> None:
        """Drop the log. Used by tests; cool-down state lives here."""
        self._rows.clear()
