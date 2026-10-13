"""Shared fixtures: deterministic synthetic FIRMS/OSM data."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _build_detections() -> pd.DataFrame:
    """
    Five scenarios in one synthetic scene:

    1. Persistent industrial site beside a mapped factory (static, steady)
    2. A fire front migrating ~0.9 km/day with volatile radiative power
    3. Scattered isolated one-off detections, far from everything
    4. Daytime rows that MUST be filtered out (frp=999 sentinel)
    5. A sudden two-night, extreme-FRP accident beside a mapped oil facility
       (mirrors the IOC Gujarat refinery fire in the project deck)
    """
    rng = np.random.default_rng(7)
    rows = []

    for day in range(40):
        date = f"2026-03-{day + 1:02d}" if day < 31 else f"2026-04-{day - 30:02d}"
        for _ in range(int(rng.integers(1, 3))):
            rows.append(dict(
                latitude=21.1700 + rng.normal(0, 0.0015),
                longitude=72.8300 + rng.normal(0, 0.0015),
                acq_date=date, daynight="N",
                frp=float(rng.normal(55, 6)),
                bright_ti4=float(rng.normal(330, 8)),
                bright_ti5=float(rng.normal(295, 4)),
            ))

    for day in range(12):
        base_lat = 23.5000 + day * 0.0080
        base_lon = 78.4000 + day * 0.0030
        for _ in range(int(rng.integers(3, 7))):
            rows.append(dict(
                latitude=base_lat + rng.normal(0, 0.012),
                longitude=base_lon + rng.normal(0, 0.012),
                acq_date=f"2026-03-{day + 1:02d}", daynight="N",
                frp=float(abs(rng.normal(40, 38)) + 3),
                bright_ti4=float(rng.normal(345, 25)),
                bright_ti5=float(rng.normal(300, 12)),
            ))

    for i in range(25):
        rows.append(dict(
            latitude=25.0 + i * 0.21, longitude=80.0 + i * 0.19,
            acq_date="2026-03-15", daynight="N",
            frp=float(rng.uniform(3, 14)),
            bright_ti4=float(rng.uniform(300, 315)),
            bright_ti5=float(rng.uniform(285, 292)),
        ))

    for _ in range(10):
        rows.append(dict(
            latitude=21.17, longitude=72.83, acq_date="2026-03-05",
            daynight="D", frp=999.0, bright_ti4=400.0, bright_ti5=350.0,
        ))

    for date in ("2026-03-20", "2026-03-21"):
        for _ in range(4):
            rows.append(dict(
                latitude=21.1900 + rng.normal(0, 0.002),
                longitude=72.8500 + rng.normal(0, 0.002),
                acq_date=date, daynight="N",
                frp=float(rng.normal(380, 40)),
                bright_ti4=float(rng.normal(367, 6)),
                bright_ti5=float(rng.normal(320, 6)),
            ))

    return pd.DataFrame(rows)


@pytest.fixture(scope="session")
def detections() -> pd.DataFrame:
    return _build_detections()


@pytest.fixture(scope="session")
def detection_records(detections) -> list:
    """FIRMS returns CSV strings, not typed values - mimic that exactly."""
    return [
        {key: str(value) for key, value in record.items()}
        for record in detections.to_dict("records")
    ]


@pytest.fixture(scope="session")
def osm_points() -> pd.DataFrame:
    return pd.DataFrame([
        dict(latitude=21.1710, longitude=72.8312, industrial="factory",
             landuse="industrial", power="", man_made="", building=""),
        dict(latitude=21.1895, longitude=72.8505, industrial="oil",
             landuse="industrial", power="", man_made="", building=""),
        dict(latitude=28.0000, longitude=77.0000, industrial="mine",
             landuse="quarry", power="", man_made="", building=""),
    ])


@pytest.fixture(scope="session")
def events(detections, osm_points):
    from app.ML.pipeline import MLPipeline
    return MLPipeline().predict(detections, osm_data=osm_points)
