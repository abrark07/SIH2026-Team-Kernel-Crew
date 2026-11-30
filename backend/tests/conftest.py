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


@pytest.fixture
def sample_api_events():
    """Two API-shaped events spanning both classes and the null cases."""
    return [
        {
            "event_id": "EVT-00001", "run_id": "RUN-0001", "site_id": "S2110_7283",
            "name": "Industrial works - 21.170, 72.830",
            "latitude": 21.17, "longitude": 72.83,
            "classification": "Industrial", "base_classification": "Industrial",
            "classification_confidence": 0.90,
            "classification_evidence": ["Detected on 7 separate nights"],
            "subtype": "Steel & Metal", "subtype_confidence": 0.80,
            "subtype_evidence": ["Mapped as an industrial works"],
            "is_industrial_incident": False, "is_subpixel_flare": True,
            "thermal_contrast_k": 48.2,
            "behavior_type": "Persistent", "behavior_cluster": 1,
            "behavior_status": "Abnormal", "anomaly_score": 92.5,
            "anomaly_method": "isolation_forest",
            "anomaly_evidence": ["4.6x this site's own median"],
            "deviation_basis": "site", "site_deviation": 92.5,
            "growth_trend": "rising", "growth_trend_pct": 34.2, "persistence_30d": 0.7,
            "priority_score": 8.3, "risk_level": "high", "priority_basis": "full",
            "priority_components": {"classification": 1.0, "population": 0.87},
            "population_nearby": 96014, "population_band": "high",
            "exposure_radius_km": 5.0, "land_cover": None,
            "first_detected": "2024-01-02", "last_detected": "2024-01-09",
            "active_days": 7, "duration_days": 8, "detection_count": 19,
            "persistence_pct": 88, "mean_frp": 3.9, "max_frp": 4.8, "frp_cv": 0.21,
            "mean_brightness": 330.1, "max_brightness": 348.2,
            "spatial_diameter_km": 0.4, "centroid_drift_km": 0.1,
            "spread_rate_km_per_day": 0.01, "burst_neighbor_count": 0,
            "nearest_entity": "works", "nearest_entity_label": "Industrial works",
            "nearest_entity_km": 0.48, "osm_attributed": True,
            "nearest_osm": {"nearest_works_km": 0.48},
        },
        {
            "event_id": "EVT-00002", "run_id": "RUN-0001", "site_id": "S2350_7840",
            "name": "Unmapped thermal source - 23.500, 78.400",
            "latitude": 23.5, "longitude": 78.4,
            "classification": "Natural Fire", "base_classification": "Uncertain",
            "classification_confidence": 0.70,
            "classification_evidence": ["Migrating front"],
            "subtype": "Agricultural Burning", "subtype_confidence": 0.62,
            "subtype_evidence": ["11 co-located burns"],
            "is_industrial_incident": False, "is_subpixel_flare": False,
            "thermal_contrast_k": 22.0,
            "behavior_type": "Transient", "behavior_cluster": 0,
            "behavior_status": "Normal", "anomaly_score": 30.0,
            "anomaly_method": "isolation_forest",
            "anomaly_evidence": ["Consistent with the analysed population"],
            "deviation_basis": "batch", "site_deviation": None,
            "growth_trend": None, "growth_trend_pct": None, "persistence_30d": None,
            "priority_score": 4.1, "risk_level": "low", "priority_basis": "full",
            "priority_components": {"classification": 0.8},
            "population_nearby": 2100, "population_band": "low",
            "exposure_radius_km": 5.0, "land_cover": None,
            "first_detected": "2024-01-05", "last_detected": "2024-01-06",
            "active_days": 2, "duration_days": 2, "detection_count": 6,
            "persistence_pct": 100, "mean_frp": 8.0, "max_frp": 15.7, "frp_cv": 0.9,
            "mean_brightness": 340.0, "max_brightness": 352.0,
            "spatial_diameter_km": 3.1, "centroid_drift_km": 1.8,
            "spread_rate_km_per_day": 0.9, "burst_neighbor_count": 11,
            "nearest_entity": None, "nearest_entity_label": None,
            "nearest_entity_km": None, "osm_attributed": False, "nearest_osm": {},
        },
    ]
