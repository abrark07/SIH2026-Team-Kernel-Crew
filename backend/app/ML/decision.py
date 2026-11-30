"""
Domain decision layer (innovation Card A).

Two predictions are produced for every event:

``base_prediction``
    The exact frozen V11 rule, preserved verbatim for audit and for
    comparison against the validated notebook results:
        Persistent                         -> Industrial
        Transient + OSM evidence <= 5 km   -> Industrial
        otherwise                          -> Uncertain

``final_prediction``
    The three-class refinement (Industrial / Natural Fire / Uncertain).
    V11's weakness is that *every* persistent event becomes Industrial,
    so a multi-week forest fire or a seasonal agricultural burning belt
    is mislabelled industrial -- precisely the confusion PS 26162 asks us
    to resolve.  The refinement adds a physical discriminator:

        Industrial sources are STATIC and COMPACT. They sit on a plant
        footprint and do not move.
        Natural fire fronts MIGRATE, GROW and are VOLATILE in radiative
        power.

    A natural-fire call additionally requires that no industrial OSM
    entity sits within NATURAL_FIRE_OSM_VETO_KM, so a flaring stack
    inside a refinery is never mistaken for a wildfire.

Set ``ENABLE_THREE_CLASS = False`` in config to ship pure V11 behaviour.

Every event also carries ``classification_confidence`` (0-1) and a
``classification_evidence`` list, so no number on the dashboard is
unexplainable.
"""

import logging

import numpy as np
import pandas as pd

from .config import (
    AMBIENT_WARM_TI5_K,
    BURST_MIN_NEIGHBORS,
    BURST_RADIUS_KM,
    BURST_WINDOW_DAYS,
    ENABLE_THREE_CLASS,
    INCIDENT_FRP_PERCENTILE,
    INCIDENT_MAX_NIGHTS,
    RECURRENCE_MIN_NIGHTS,
    NATURAL_FIRE_OSM_VETO_KM,
    OSM_ENTITIES,
    OSM_EVIDENCE_RADIUS_KM,
    SPREAD_MIN_CENTROID_DRIFT_KM,
    SPREAD_MIN_DIAMETER_KM,
    SPREAD_MIN_FRP_CV,
    SPREAD_MIN_RATE_KM_PER_DAY,
    STATIC_MAX_CENTROID_DRIFT_KM,
    STATIC_MAX_DIAMETER_KM,
)

logger = logging.getLogger(__name__)

_DIST_COLUMNS = [f"nearest_{entity}_km" for entity in OSM_ENTITIES]


def _nearest_entity(row, available_columns):
    """Return (entity_name, distance_km) of the closest OSM industrial entity."""
    best_name, best_distance = None, None
    for column in available_columns:
        value = row.get(column)
        if value is None or (isinstance(value, float) and np.isnan(value)):
            continue
        if best_distance is None or value < best_distance:
            best_distance = float(value)
            best_name = column.replace("nearest_", "").replace("_km", "")
    return best_name, best_distance


def _spreading_signature(row):
    """True when the event behaves like a migrating/growing fire front."""
    drift = float(row.get("centroid_drift_km", 0.0) or 0.0)
    rate = float(row.get("spread_rate_km_per_day", 0.0) or 0.0)
    diameter = float(row.get("spatial_diameter_km", 0.0) or 0.0)
    frp_cv = float(row.get("frp_cv", 0.0) or 0.0)

    moves = drift >= SPREAD_MIN_CENTROID_DRIFT_KM or rate >= SPREAD_MIN_RATE_KM_PER_DAY
    large_and_volatile = diameter >= SPREAD_MIN_DIAMETER_KM and frp_cv >= SPREAD_MIN_FRP_CV
    return moves or large_and_volatile


def _burst_signature(row):
    """
    True when the event sits inside a dense cluster of co-located,
    contemporaneous sibling events -- the fingerprint of a burn front
    that event formation fragmented, or of a seasonal agricultural
    burning belt.  A fixed facility has no such siblings.
    """
    return int(row.get("burst_neighbor_count", 0) or 0) >= BURST_MIN_NEIGHBORS


def _recurrent(row):
    """
    True when the source has been detected on enough separate nights to
    be a fixed installation rather than an episode.

    This is the primary industrial evidence path, and it is deliberately
    independent of the frozen K-Means behaviour label: that model's
    "Persistent" cluster sits at roughly 12 active nights, which discards
    the highly informative 3-11 night band. Calibrated against FIRMS'
    own static-source labelling -- see config.RECURRENCE_MIN_NIGHTS.
    """
    return int(row.get("active_days", 0) or 0) >= RECURRENCE_MIN_NIGHTS


def _ambient_warm(row):
    """
    True when the surrounding scene is thermally warm, as built-up
    industrial land is and rural vegetation is not. An independent
    (non-persistence) signal, used only to raise confidence.
    """
    return float(row.get("mean_bright_ti5", 0.0) or 0.0) >= AMBIENT_WARM_TI5_K


def _static_compact(row):
    """True when the event sits still on a small, fixed footprint."""
    diameter = float(row.get("spatial_diameter_km", 0.0) or 0.0)
    drift = float(row.get("centroid_drift_km", 0.0) or 0.0)
    return diameter <= STATIC_MAX_DIAMETER_KM and drift <= STATIC_MAX_CENTROID_DRIFT_KM


def apply_domain_decision(events_df):
    """Attach base_prediction, final_prediction, confidence and evidence."""
    df = events_df.copy()

    available_columns = [c for c in _DIST_COLUMNS if c in df.columns]

    if available_columns:
        distances = df[available_columns]
        df["osm_industrial_evidence"] = distances.le(OSM_EVIDENCE_RADIUS_KM).any(axis=1)
        df["osm_industrial_nearby"] = distances.le(NATURAL_FIRE_OSM_VETO_KM).any(axis=1)
    else:
        df["osm_industrial_evidence"] = False
        df["osm_industrial_nearby"] = False
        logger.warning(
            "No OSM distance columns present; contextual evidence disabled. "
            "Transient events cannot be elevated to Industrial."
        )

    # Batch-relative severity gate for the incident path.
    batch_frp = pd.Series(df.get("max_frp", 0.0)).astype(float)
    severity_gate = (
        float(np.percentile(batch_frp, INCIDENT_FRP_PERCENTILE))
        if len(batch_frp) > 1 else float("inf")
    )

    predictions, base_predictions, confidences, evidences = [], [], [], []
    nearest_names, nearest_distances, incidents = [], [], []

    for _, row in df.iterrows():
        persistent = row.get("behavior_type") == "Persistent"
        has_osm = bool(row.get("osm_industrial_evidence", False))
        osm_nearby = bool(row.get("osm_industrial_nearby", False))

        entity_name, entity_distance = _nearest_entity(row, available_columns)
        nearest_names.append(entity_name)
        nearest_distances.append(entity_distance)

        # --- frozen V11 base rule ---
        if persistent:
            base = "Industrial"
        elif has_osm:
            base = "Industrial"
        else:
            base = "Uncertain"
        base_predictions.append(base)

        if not ENABLE_THREE_CLASS:
            predictions.append(base)
            confidences.append(0.85 if base == "Industrial" else 0.50)
            evidences.append(["V11 frozen rule (three-class refinement disabled)"])
            incidents.append(False)
            continue

        # --- three-class refinement ---
        migrating = _spreading_signature(row)
        bursting = _burst_signature(row)
        spreading = migrating or bursting
        static = _static_compact(row)
        evidence = []

        recurrent = _recurrent(row)
        warm = _ambient_warm(row)
        nights = int(row.get("active_days", 0) or 0)
        is_incident = (
            has_osm
            and nights <= INCIDENT_MAX_NIGHTS
            and float(row.get("max_frp", 0.0) or 0.0) >= severity_gate
        )

        # --- Industrial requires BEHAVIOURAL qualification ---
        # Calibration against FIRMS static sources showed that OSM
        # proximity alone is a weak classifier with the current sparse
        # extract (29% precision against a 22% base rate): in densely
        # built India a 5 km radius catches many vegetation fires. OSM
        # therefore supplies attribution and confidence, not the class.
        if recurrent and not spreading:
            evidence.append(
                f"Detected on {nights} separate nights from a fixed position "
                f"- recurrence above the {RECURRENCE_MIN_NIGHTS}-night industrial threshold"
            )
            if has_osm:
                prediction = "Industrial"
                confidence = 0.90 if persistent else 0.84
                evidence.append(
                    f"{entity_name.replace('_', ' ')} mapped {entity_distance:.2f} km away "
                    f"(within the {OSM_EVIDENCE_RADIUS_KM:.0f} km evidence radius)"
                )
            elif warm:
                prediction = "Industrial"
                confidence = 0.75
                evidence.append(
                    f"Warm background ({float(row.get('mean_bright_ti5', 0)):.0f} K) "
                    "consistent with built-up industrial land, not rural vegetation"
                )
                evidence.append("No OSM match - candidate unmapped or unregistered facility")
            else:
                prediction = "Industrial"
                confidence = 0.68
                evidence.append("No OSM match and no warm-background corroboration")
            if static:
                evidence.append("Static, compact footprint consistent with a fixed facility")

        elif spreading and not osm_nearby:
            prediction = "Natural Fire"
            confidence = 0.78 if (migrating and bursting) else 0.70
            if migrating:
                drift = float(row.get("centroid_drift_km", 0.0) or 0.0)
                rate = float(row.get("spread_rate_km_per_day", 0.0) or 0.0)
                evidence.append(
                    f"Migrating front: centre of mass drifts {drift:.2f} km "
                    f"at {rate:.2f} km/day"
                )
            if bursting:
                evidence.append(
                    f"{int(row.get('burst_neighbor_count', 0))} co-located thermal "
                    f"events within {BURST_RADIUS_KM:.0f} km in the same "
                    f"{BURST_WINDOW_DAYS}-day window - a spreading burn, not a "
                    "fixed facility"
                )
            evidence.append(
                f"No industrial infrastructure mapped within "
                f"{NATURAL_FIRE_OSM_VETO_KM:.0f} km"
            )

        elif has_osm and is_incident:
            # Short and thermally extreme beside a mapped facility: an
            # industrial INCIDENT, not an industrial source. Identity is
            # supplied by OSM; severity supplies the urgency.
            prediction = "Industrial"
            confidence = 0.70
            evidence.append(
                f"Industrial incident signature: {float(row.get('max_frp', 0)):.0f} MW peak "
                f"over {nights} night(s) at a mapped "
                f"{entity_name.replace('_', ' ')} {entity_distance:.2f} km away"
            )
            evidence.append(
                f"Peak radiative power is in the top "
                f"{100 - INCIDENT_FRP_PERCENTILE}% of the analysed batch - "
                "short duration, extreme output"
            )

        elif has_osm:
            # Near a mapped facility but without recurrence. Measured
            # precision for this case is 19% against a 16% base rate --
            # indistinguishable from chance, so it is NOT called Industrial.
            prediction = "Uncertain"
            confidence = 0.45
            evidence.append(
                f"{entity_name.replace('_', ' ')} mapped {entity_distance:.2f} km away, "
                f"but detected on only {nights} night(s)"
            )
            evidence.append(
                "Proximity alone is not evidence of an industrial source in densely "
                "built terrain - insufficient recurrence to confirm"
            )

        else:
            prediction = "Uncertain"
            confidence = 0.40
            evidence.append(
                f"Transient event ({nights} active night(s)) with no industrial "
                "infrastructure nearby"
            )
            evidence.append("Insufficient evidence for a confident call")

        predictions.append(prediction)
        confidences.append(confidence)
        evidences.append(evidence)
        incidents.append(bool(is_incident and prediction == "Industrial"))

    df["base_prediction"] = base_predictions
    df["final_prediction"] = predictions
    df["classification_confidence"] = confidences
    df["classification_evidence"] = evidences
    df["nearest_entity"] = nearest_names
    df["nearest_entity_km"] = nearest_distances
    df["is_industrial_incident"] = incidents

    if ENABLE_THREE_CLASS:
        changed = int((df["base_prediction"] != df["final_prediction"]).sum())
        logger.info(
            "Decision layer: %s | %d of %d events reclassified vs V11 base",
            df["final_prediction"].value_counts().to_dict(), changed, len(df),
        )

    return df
