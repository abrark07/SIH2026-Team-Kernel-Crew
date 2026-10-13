"""
Shared application singletons.

Every router previously constructed its own repository instance, which
meant the analysis router wrote results into one EventRepository while
the events router read from a different, permanently empty one -- so the
ML output could never reach the API.  All wiring now goes through this
module so there is exactly one of each.

When a real database replaces the in-memory stores, only the factory
functions below change.
"""

from functools import lru_cache

from app.repositories.analysis_repository import AnalysisRepository
from app.repositories.event_repository import EventRepository


@lru_cache()
def get_analysis_repository() -> AnalysisRepository:
    """Process-wide AnalysisRepository singleton."""
    return AnalysisRepository()


@lru_cache()
def get_event_repository() -> EventRepository:
    """Process-wide EventRepository singleton."""
    return EventRepository()


@lru_cache()
def get_firms_service():
    from app.services.firms_service import FirmsService
    return FirmsService()


@lru_cache()
def get_analysis_service():
    from app.services.analysis_service import AnalysisService
    return AnalysisService(
        analysis_repo=get_analysis_repository(),
        event_repo=get_event_repository(),
        firms_service=get_firms_service(),
    )


@lru_cache()
def get_event_service():
    from app.services.event_service import EventService
    return EventService(get_event_repository())


@lru_cache()
def get_dashboard_service():
    from app.services.dashboard_service import DashboardService
    return DashboardService(get_event_repository())
