"""
Priority scoring layer.

Replaces the hard-coded placeholder scores with a transparent, auditable
composite.  Every component is normalised to 0-1, weighted by
config.PRIORITY_WEIGHTS, and scaled to a 0-10 priority score.  The
per-component breakdown is returned with each event so an analyst can see
*why* something is ranked first -- a dashboard that ranks without
explaining will not be trusted by an operations team.

Components
----------
classification  what we believe the source is (Industrial ranks highest)
persistence     activity_frequency: how continuously it burns
thermal         percentile rank of peak radiative power within the batch
anomaly         the Isolation Forest / robust z-score deviation strength
proximity       how tightly the event binds to mapped infrastructure

Known gap (documented, not hidden)
----------------------------------
The problem statement and our deck call for population-at-risk weighting.
That requires a gridded population raster (WorldPop / GHS-POP) which is
not yet part of this repository, so ``population_nearby`` is emitted as
None rather than invented.  When the raster lands, add it as a sixth
component here; nothing else needs to change.
"""

import logging

import numpy as np
import pandas as pd

from .config import (
    CLASS_PRIORITY_WEIGHT,
    OSM_EVIDENCE_RADIUS_KM,
    PERSISTENCE_SATURATION_DAYS,
    PRIORITY_WEIGHTS,
    PRIORITY_WEIGHTS_NO_POPULATION,
    RISK_HIGH_THRESHOLD,
    RISK_MEDIUM_THRESHOLD,
)
from .exposure import population_component

logger = logging.getLogger(__name__)


def _percentile_rank(series):
    """0-1 percentile rank; constant input maps to a neutral 0.5."""
    values = pd.Series(series).astype(float).replace([np.inf, -np.inf], np.nan).fillna(0.0)
    if values.nunique() <= 1:
        return np.full(len(values), 0.5)
    return values.rank(pct=True).to_numpy()


def _risk_level(score):
    if score >= RISK_HIGH_THRESHOLD:
        return "high"
    if score >= RISK_MEDIUM_THRESHOLD:
        return "medium"
    return "low"


def compute_priority(events_df):
    """Attach priority_score, risk_level and priority_components."""
    df = events_df.copy()
    if len(df) == 0:
        return df

    classification_component = np.array(
        [CLASS_PRIORITY_WEIGHT.get(p, 0.5) for p in df.get("final_prediction", [])]
    )

    # activity_frequency is 1.0 for a single-night event (1 active day /
    # 1 duration day), so it must be scaled by observed lifetime or the
    # most transient possible event ranks as maximally persistent.
    activity_frequency = (
        pd.Series(df.get("activity_frequency", 0.0)).astype(float).clip(0, 1).to_numpy()
    )
    lifetime = (
        pd.Series(df.get("active_days", 0)).astype(float).to_numpy()
        / PERSISTENCE_SATURATION_DAYS
    ).clip(0, 1)
    persistence_component = activity_frequency * lifetime

    # Log-compress FRP before ranking: radiative power is heavy-tailed.
    thermal_component = _percentile_rank(np.log1p(df.get("max_frp", 0.0).astype(float)))

    anomaly_component = (
        pd.Series(df.get("anomaly_score", 0.0)).astype(float).to_numpy() / 100.0
    )

    nearest = pd.Series(df.get("nearest_entity_km", np.nan)).astype(float)
    proximity_component = (
        (1.0 - (nearest / OSM_EVIDENCE_RADIUS_KM)).clip(0, 1).fillna(0.0).to_numpy()
    )

    components = {
        "classification": classification_component,
        "persistence": persistence_component,
        "thermal": thermal_component,
        "anomaly": anomaly_component,
        "proximity": proximity_component,
    }

    # The exposure axis, when a population grid is installed.
    population = df.get("population_nearby")
    has_population = population is not None and pd.Series(population).notna().any()

    if has_population:
        components["population"] = population_component(population)
        weights = PRIORITY_WEIGHTS
        basis = "full"
    else:
        weights = PRIORITY_WEIGHTS_NO_POPULATION
        basis = "no_population"

    total_weight = sum(weights[name] for name in components)
    weighted = sum(
        weights[name] * values for name, values in components.items()
    ) / total_weight
    priority = np.round(np.clip(weighted, 0, 1) * 10.0, 1)

    df["priority_score"] = priority
    df["risk_level"] = [_risk_level(s) for s in priority]
    df["priority_basis"] = basis
    df["priority_components"] = [
        {
            name: round(float(values[i]), 3)
            for name, values in components.items()
        }
        for i in range(len(df))
    ]

    logger.info(
        "Priority scoring (%s): %d high, %d medium, %d low risk",
        basis,
        int((df["risk_level"] == "high").sum()),
        int((df["risk_level"] == "medium").sum()),
        int((df["risk_level"] == "low").sum()),
    )
    return df
