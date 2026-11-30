"""Business logic for the dashboard summary endpoint."""

from app.repositories.event_repository import EventRepository
from app.schemas.dashboard import DashboardSummary


class DashboardService:
    """Aggregates stored event data into dashboard statistics."""

    def __init__(self, event_repo: EventRepository) -> None:
        self._repo = event_repo

    async def get_summary(self) -> DashboardSummary:
        """
        Summary statistics for the most recent completed analysis run.

        ``has_data`` is False when no run has completed, so the UI can say
        "no analysis yet" instead of rendering zeros as if they were a result.
        """
        stats = await self._repo.get_summary_stats()
        return DashboardSummary(**stats)
