"""
Bundled sample-data source.

Why this exists
---------------
A prototype that can only be demonstrated with a live API key and an
internet connection is not reliably demonstrable. Conference wifi fails,
keys expire, and NASA FIRMS near-real-time data is a moving target that
cannot reproduce yesterday's result.

This service serves the repository's bundled VIIRS extract through the
same interface as the live FIRMS client, so the entire pipeline -- event
formation, classification, anomaly scoring, exposure, alerts, reports --
runs end to end with no key, no network, and a byte-identical result
every time.

The data is **real**: 13,609 NASA FIRMS VIIRS nighttime detections over
India, January 2024, including NASA's own `type` labels. It is the same
dataset the classifier was validated against, which means a demo run
reproduces the numbers in the Validation & Findings Report exactly.

It is labelled as sample data everywhere it surfaces. It is not a mock
and not synthetic, but it is a fixed historical window, and the UI says so.
"""

import logging
from datetime import date
from pathlib import Path
from typing import Any, Dict, List

logger = logging.getLogger(__name__)

SAMPLE_PATH = Path(__file__).resolve().parents[2] / "data" / "viirs_jan2024_night.csv"

SAMPLE_DESCRIPTION = (
    "NASA FIRMS VIIRS nighttime detections, India, January 2024 "
    "(bundled extract, 13,609 detections)"
)


class SampleDataError(RuntimeError):
    """Raised when the bundled dataset is missing or unreadable."""


class SampleDataService:
    """Serves bundled detections through the FirmsService interface."""

    def __init__(self, path: Path = SAMPLE_PATH) -> None:
        self._path = path
        self._cache: List[Dict[str, Any]] | None = None

    @property
    def available(self) -> bool:
        return self._path.exists()

    def coverage(self) -> Dict[str, Any]:
        """What the bundled dataset actually covers, for the UI to show."""
        import pandas as pd

        if not self.available:
            return {"available": False}
        frame = pd.read_csv(self._path, usecols=["latitude", "longitude", "acq_date"])
        return {
            "available": True,
            "description": SAMPLE_DESCRIPTION,
            "detections": int(len(frame)),
            "start_date": str(frame["acq_date"].min()),
            "end_date": str(frame["acq_date"].max()),
            "bbox": [
                round(float(frame["longitude"].min()), 2),
                round(float(frame["latitude"].min()), 2),
                round(float(frame["longitude"].max()), 2),
                round(float(frame["latitude"].max()), 2),
            ],
        }

    def _load(self) -> List[Dict[str, Any]]:
        import pandas as pd

        if self._cache is None:
            if not self.available:
                raise SampleDataError(
                    f"Bundled sample dataset not found at {self._path}. "
                    "Either restore it or run with source='firms'."
                )
            frame = pd.read_csv(self._path)
            # FIRMS returns CSV strings; match that exactly so the pipeline
            # exercises the same coercion path in both modes.
            self._cache = [
                {key: str(value) for key, value in record.items()}
                for record in frame.to_dict("records")
            ]
            logger.info(
                "Loaded %d bundled sample detections from %s",
                len(self._cache), self._path.name,
            )
        return self._cache

    async def fetch_firms_data(
        self, bbox: List[float], start_date: date, end_date: date,
    ) -> List[Dict[str, Any]]:
        """
        Same signature as FirmsService.fetch_firms_data.

        Filters the bundled extract to the requested window so the bbox
        and date controls in the UI behave identically to a live run.
        """
        rows = self._load()
        west, south, east, north = bbox
        start, end = start_date.isoformat(), end_date.isoformat()

        selected = []
        for row in rows:
            try:
                latitude = float(row["latitude"])
                longitude = float(row["longitude"])
            except (KeyError, TypeError, ValueError):
                continue
            if not (west <= longitude <= east and south <= latitude <= north):
                continue
            if not (start <= row.get("acq_date", "") <= end):
                continue
            selected.append(row)

        logger.info(
            "Sample source: %d of %d bundled detections match bbox=%s %s..%s",
            len(selected), len(rows), bbox, start, end,
        )
        return selected

    async def history_before(
        self, bbox: List[float], before: date, window_days: int = 90,
    ) -> List[Dict[str, Any]]:
        """
        Detections preceding the analysis window, for site baselines.

        On the SQL backend this history accumulates in the detections
        hypertable across runs. In sample mode the bundled month supplies
        it directly, so site-relative deviation, growth trend and 30-day
        persistence are demonstrable without a database.
        """
        from datetime import timedelta

        rows = self._load()
        west, south, east, north = bbox
        start = (before - timedelta(days=window_days)).isoformat()
        cutoff = before.isoformat()

        history = []
        for row in rows:
            acquired = row.get("acq_date", "")
            if not (start <= acquired < cutoff):
                continue
            try:
                latitude = float(row["latitude"]); longitude = float(row["longitude"])
            except (KeyError, TypeError, ValueError):
                continue
            if west <= longitude <= east and south <= latitude <= north:
                history.append(row)

        logger.info(
            "Sample history: %d detections before %s for baselines", len(history), cutoff
        )
        return history
