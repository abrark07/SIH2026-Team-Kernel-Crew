"""
Anomaly-strength layer (innovation Card B).

Answers a question V11 never asked: *is this thermal source behaving
normally for its own kind, or is it deviating?*  A refinery that flares
every night is persistent but normal; the same refinery at four times its
usual radiative power for three consecutive nights is the thing a
disaster-management officer actually needs paged about.

Method
------
Primary: Isolation Forest over the behavioural/thermal feature space of
the whole analysed batch.  The raw isolation score is converted to a
0-100 percentile rank so the number is interpretable and stable.

Fallback: when fewer than ANOMALY_MIN_SAMPLES events are present an
Isolation Forest is not meaningful, so a robust (median/MAD) z-score
composite over the same features is used instead.

Both paths emit the same contract: ``anomaly_score`` (0-100),
``behavior_status`` (Normal / Elevated / Abnormal), ``anomaly_method``
and a human-readable ``anomaly_evidence`` list for explainability.
"""

import logging

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import RobustScaler

from .config import (
    ANOMALY_ABNORMAL_THRESHOLD,
    ANOMALY_CONTAMINATION,
    ANOMALY_ELEVATED_THRESHOLD,
    ANOMALY_FEATURES,
    ANOMALY_MIN_ACTIVE_DAYS,
    ANOMALY_MIN_DETECTIONS,
    ANOMALY_MIN_SAMPLES,
    ANOMALY_SEVERITY_EXEMPT_PERCENTILE,
    ANOMALY_TRIVIAL_CAP,
    RANDOM_STATE,
)

logger = logging.getLogger(__name__)


def _robust_z(values):
    """Median/MAD z-score, resistant to the outliers we are hunting."""
    median = np.median(values)
    mad = np.median(np.abs(values - median))
    scale = mad * 1.4826 if mad > 0 else (values.std() or 1.0)
    return (values - median) / scale


def _status_from_score(score):
    if score >= ANOMALY_ABNORMAL_THRESHOLD:
        return "Abnormal"
    if score >= ANOMALY_ELEVATED_THRESHOLD:
        return "Elevated"
    return "Normal"


def _build_evidence(row, reference):
    """
    Explain the score in plain language by comparing the event with the
    batch median.  Only genuinely notable deviations are reported.
    """
    evidence = []

    def ratio(column):
        baseline = reference.get(column, 0.0)
        value = row.get(column, 0.0)
        if baseline and baseline > 0:
            return value / baseline
        return None

    frp_ratio = ratio("max_frp")
    if frp_ratio and frp_ratio >= 2.0:
        evidence.append(
            f"Peak radiative power is {frp_ratio:.1f}x the median for this batch "
            f"({row['max_frp']:.1f} MW)"
        )

    duration_ratio = ratio("duration_days")
    if duration_ratio and duration_ratio >= 2.0:
        evidence.append(
            f"Event has persisted {int(row['duration_days'])} days vs a typical "
            f"{int(reference['duration_days'])} days"
        )

    if row.get("activity_frequency", 0) >= 0.8 and row.get("active_days", 0) >= 5:
        evidence.append(
            f"Detected on {int(row['active_days'])} of "
            f"{int(row['duration_days'])} days - near-continuous burning"
        )

    if row.get("frp_cv", 0) >= 0.8:
        evidence.append(
            f"Highly volatile radiative power (CV {row['frp_cv']:.2f}) - "
            "inconsistent with steady industrial operation"
        )

    diameter_ratio = ratio("spatial_diameter_km")
    if diameter_ratio and diameter_ratio >= 2.5:
        evidence.append(
            f"Spatial footprint {row['spatial_diameter_km']:.2f} km is "
            f"{diameter_ratio:.1f}x the batch median"
        )

    if row.get("spread_rate_km_per_day", 0) >= 0.5:
        evidence.append(
            f"Centre of mass migrating {row['spread_rate_km_per_day']:.2f} km/day "
            "- spreading front"
        )

    if not evidence:
        evidence.append("Behaviour consistent with the analysed population")

    return evidence


def compute_anomaly_strength(events_df):
    """
    Attach anomaly_score, behavior_status, anomaly_method and
    anomaly_evidence to every event.
    """
    df = events_df.copy()

    available = [f for f in ANOMALY_FEATURES if f in df.columns]
    if not available:
        logger.warning("No anomaly features available; defaulting to Normal.")
        df["anomaly_score"] = 0.0
        df["behavior_status"] = "Normal"
        df["anomaly_method"] = "unavailable"
        df["anomaly_evidence"] = [["Insufficient features for anomaly scoring"]] * len(df)
        return df

    features = df[available].astype(float).replace([np.inf, -np.inf], np.nan).fillna(0.0)

    if len(df) >= ANOMALY_MIN_SAMPLES:
        scaled = RobustScaler().fit_transform(features)
        forest = IsolationForest(
            contamination=ANOMALY_CONTAMINATION,
            random_state=RANDOM_STATE,
            n_estimators=200,
        )
        forest.fit(scaled)
        # score_samples: lower = more anomalous. Negate so higher = more anomalous.
        raw = -forest.score_samples(scaled)
        method = "isolation_forest"
    else:
        z_scores = np.column_stack([_robust_z(features[c].to_numpy()) for c in available])
        raw = np.abs(z_scores).max(axis=1)
        method = "robust_zscore"
        logger.info(
            "Only %d events (< %d); using robust z-score anomaly fallback.",
            len(df), ANOMALY_MIN_SAMPLES,
        )

    # Percentile-rank to a stable, interpretable 0-100 scale.
    if len(df) == 1:
        scores = np.array([0.0])
    else:
        scores = pd.Series(raw).rank(pct=True).to_numpy() * 100.0

    # An event observed once, on one night, carries almost no
    # behavioural information.  Percentile ranking would still hand a
    # quarter of such events an "Abnormal" badge, which is exactly how an
    # alerting system trains its operators to ignore it.  Cap them.
    detection_count = df.get("detection_count", pd.Series(np.full(len(df), 99))).to_numpy()
    active_days = df.get("active_days", pd.Series(np.full(len(df), 99))).to_numpy()
    sparse = (detection_count < ANOMALY_MIN_DETECTIONS) | (
        active_days < ANOMALY_MIN_ACTIVE_DAYS
    )

    # A short event that is thermally extreme is not uninformative -- it
    # is the industrial accident this system exists to catch.  Exempt it.
    max_frp = df.get("max_frp", pd.Series(np.zeros(len(df)))).astype(float).to_numpy()
    severity_gate = (
        np.percentile(max_frp, ANOMALY_SEVERITY_EXEMPT_PERCENTILE)
        if len(max_frp) > 1
        else np.inf
    )
    severe = max_frp >= severity_gate

    trivial = sparse & ~severe
    scores = np.where(trivial, np.minimum(scores, ANOMALY_TRIVIAL_CAP), scores)

    df["anomaly_score"] = np.round(scores, 1)
    df["anomaly_raw"] = np.round(raw, 4)
    df["anomaly_method"] = method
    df["anomaly_insufficient_data"] = trivial
    df["behavior_status"] = [_status_from_score(s) for s in scores]

    reference = features.median().to_dict()
    evidence = []
    for (_, row), is_trivial in zip(df.iterrows(), trivial):
        if is_trivial:
            evidence.append([
                f"Only {int(row.get('detection_count', 0))} detection(s) over "
                f"{int(row.get('active_days', 0))} night(s) - too little history "
                "to assess behavioural deviation"
            ])
        else:
            evidence.append(_build_evidence(row, reference))
    df["anomaly_evidence"] = evidence

    logger.info(
        "Anomaly layer: %d of %d events capped for insufficient observations "
        "(%d short events exempted as thermally severe)",
        int(trivial.sum()), len(df), int((sparse & severe).sum()),
    )

    logger.info(
        "Anomaly layer (%s): %d Abnormal, %d Elevated, %d Normal",
        method,
        int((df["behavior_status"] == "Abnormal").sum()),
        int((df["behavior_status"] == "Elevated").sum()),
        int((df["behavior_status"] == "Normal").sum()),
    )
    return df
