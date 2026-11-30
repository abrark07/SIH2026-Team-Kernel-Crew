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


def _use_postgres() -> bool:
    from app.core.config import get_settings
    return get_settings().use_postgres


@lru_cache()
def get_analysis_repository():
    """Process-wide analysis repository, SQL- or memory-backed."""
    if _use_postgres():
        from app.db.sql_repositories import SqlAnalysisRepository
        return SqlAnalysisRepository()
    return AnalysisRepository()


@lru_cache()
def get_event_repository():
    """Process-wide event repository, SQL- or memory-backed."""
    if _use_postgres():
        from app.db.sql_repositories import SqlEventRepository
        return SqlEventRepository()
    return EventRepository()


@lru_cache()
def get_detection_repository():
    """
    Raw-detection store. Only available on the SQL backend: accumulating
    detection history is what makes site-relative baselines possible.
    """
    if _use_postgres():
        from app.db.sql_repositories import SqlDetectionRepository
        return SqlDetectionRepository()
    return None


@lru_cache()
def get_firms_service():
    from app.services.firms_service import FirmsService
    return FirmsService()


@lru_cache()
def get_sample_data_service():
    from app.services.sample_data_service import SampleDataService
    return SampleDataService()


@lru_cache()
def get_analysis_service():
    from app.services.analysis_service import AnalysisService
    return AnalysisService(
        analysis_repo=get_analysis_repository(),
        event_repo=get_event_repository(),
        firms_service=get_firms_service(),
        detection_repo=get_detection_repository(),
        sample_service=get_sample_data_service(),
        alert_runtime=get_alert_service(),
    )


@lru_cache()
def get_event_service():
    from app.services.event_service import EventService
    return EventService(get_event_repository())


@lru_cache()
def get_dashboard_service():
    from app.services.dashboard_service import DashboardService
    return DashboardService(get_event_repository())


@lru_cache()
def get_alert_service():
    """Process-wide alert service with its delivery store and transport."""
    from app.services.alert_runtime import AlertRuntime
    return AlertRuntime(get_event_repository())
