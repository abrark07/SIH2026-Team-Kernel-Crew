"""
Runtime wrapper around AlertService.

Holds the subscription list and the delivery store, and resolves the raw
event dicts for a run. Subscriptions live in memory on the memory backend
and in the alert_subscriptions table on the SQL backend; this wrapper is
the seam between the two.
"""

import itertools
from typing import Any, Dict, List

from app.services.alert_service import (
    AlertService, InMemoryDeliveryStore, Subscription,
)


class AlertRuntime:
    def __init__(self, event_repository):
        self._events = event_repository
        self._store = InMemoryDeliveryStore()
        self._service = AlertService(delivery_store=self._store)
        self._ids = itertools.count(1)
        self.subscriptions: List[Subscription] = []

    @property
    def transport_name(self) -> str:
        return self._service._transport.name

    def add_subscription(self, payload: Dict[str, Any]) -> Subscription:
        subscription = Subscription(id=next(self._ids), **payload)
        self.subscriptions.append(subscription)
        return subscription

    async def events_for_run(self, run_id: str) -> List[Dict[str, Any]]:
        return await self._events.get_events(run_id=run_id)

    async def evaluate_run(self, run_id, events, subscriptions):
        return await self._service.evaluate_run(run_id, events, subscriptions)

    async def deliveries(self, limit: int = 100):
        return await self._store.list_deliveries(limit)

    def reset(self) -> None:
        """Clear subscriptions and delivery history (test isolation)."""
        self.subscriptions.clear()
        self._store.clear()
