"""
Event-level feature engineering.

The 11 columns listed in config.BEHAVIOR_FEATURES are FROZEN -- the
persisted RobustScaler/KMeans were fitted on exactly those, in order.
Everything else computed here is additive and feeds the extension layer
(three-class decision, anomaly strength, priority scoring).

Added beyond V11
----------------
``centroid_drift_km``      how far the centre of mass wanders
``displacement_km``        first-day centroid to last-day centroid
``spread_rate_km_per_day`` migration speed
``max_daily_diameter_km``  largest single-night footprint
``frp_cv``                 coefficient of variation of radiative power

These four are the physical discriminators between a *moving, growing,
volatile* natural fire front and a *static, compact, steady* industrial
source.
"""

import logging

import numpy as np
import pandas as pd

from .config import EARTH_RADIUS_KM

logger = logging.getLogger(__name__)

# Above this many points, the pairwise diameter is estimated from a
# deterministic subsample instead of the full O(n^2) matrix.
_MAX_DIAMETER_POINTS = 3000


def _haversine_km(lat1, lon1, lat2, lon2):
    """Scalar/array haversine distance in km."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = np.sin(dlat / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def _max_pairwise_km(coords):
    """Maximum pairwise haversine distance (km) within a point set."""
    if len(coords) < 2:
        return 0.0

    if len(coords) > _MAX_DIAMETER_POINTS:
        step = int(np.ceil(len(coords) / _MAX_DIAMETER_POINTS))
        coords = coords[::step]

    rad = np.radians(coords)
    lat1 = rad[:, None, 0]
    lat2 = rad[None, :, 0]
    dlat = lat2 - lat1
    dlon = rad[None, :, 1] - rad[:, None, 1]
    a = np.sin(dlat / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
    return float((2 * np.arcsin(np.sqrt(np.clip(a, 0, 1))) * EARTH_RADIUS_KM).max())


def calculate_event_features(detections, event_mapping):
    """
    Build one feature row per thermal event.

    Args:
        detections: preprocessed detection DataFrame (RangeIndex).
        event_mapping: daily-object DataFrame from event formation,
            carrying event_id, acq_date, detection_indices and the daily
            object centroids.
    """
    event_stats = []

    for event_id, obj_group in event_mapping.groupby("event_id"):
        all_indices = []
        for indices in obj_group["detection_indices"]:
            all_indices.extend(indices)

        pts_df = detections.loc[all_indices]
        coords = pts_df[["latitude", "longitude"]].values

        centroid_lat = float(coords[:, 0].mean())
        centroid_lon = float(coords[:, 1].mean())
        spatial_diameter_km = _max_pairwise_km(coords)

        # --- Temporal properties ---
        start_date = pts_df["acq_date"].min()
        end_date = pts_df["acq_date"].max()
        active_days = int(pts_df["acq_date"].nunique())
        duration_days = int((end_date - start_date).days) + 1
        detection_count = len(all_indices)
        daily_object_count = len(obj_group)

        activity_frequency = active_days / duration_days if duration_days > 0 else 0.0
        detections_per_active_day = (
            detection_count / active_days if active_days > 0 else 0.0
        )

        # --- Spread dynamics (extension) ---
        daily = (
            pts_df.groupby("acq_date")[["latitude", "longitude"]]
            .mean()
            .sort_index()
        )
        daily_lat = daily["latitude"].to_numpy()
        daily_lon = daily["longitude"].to_numpy()

        if len(daily) >= 2:
            drift = _haversine_km(daily_lat, daily_lon, centroid_lat, centroid_lon)
            centroid_drift_km = float(np.max(drift))
            displacement_km = float(
                _haversine_km(daily_lat[0], daily_lon[0], daily_lat[-1], daily_lon[-1])
            )
        else:
            centroid_drift_km = 0.0
            displacement_km = 0.0

        spread_rate_km_per_day = (
            displacement_km / max(duration_days - 1, 1) if duration_days > 1 else 0.0
        )

        max_daily_diameter_km = 0.0
        for _, day_points in pts_df.groupby("acq_date"):
            if len(day_points) > 1:
                max_daily_diameter_km = max(
                    max_daily_diameter_km,
                    _max_pairwise_km(day_points[["latitude", "longitude"]].values),
                )

        # --- Real per-night series ---
        # The detail view plots this. Carrying the actual observations
        # means the chart never has to be synthesised from aggregates.
        nightly = [
            {
                "date": str(pd.Timestamp(night_date).date()),
                "max_frp": round(float(group["frp"].max()), 2),
                "mean_frp": round(float(group["frp"].mean()), 2),
                "detections": int(len(group)),
            }
            for night_date, group in pts_df.groupby("acq_date")
        ]

        # --- Thermal properties ---
        frp_vals = pts_df["frp"]
        ti4_vals = pts_df["bright_ti4"]
        ti5_vals = pts_df["bright_ti5"]

        mean_frp = float(frp_vals.mean())
        std_frp = float(frp_vals.std()) if len(frp_vals) > 1 else 0.0
        frp_cv = float(std_frp / mean_frp) if mean_frp > 0 else 0.0

        event_stats.append(
            {
                "event_id": int(event_id),
                "centroid_lat": centroid_lat,
                "centroid_lon": centroid_lon,

                "start_date": start_date,
                "end_date": end_date,
                "active_days": active_days,
                "duration_days": duration_days,
                "detection_count": detection_count,
                "daily_object_count": daily_object_count,
                "activity_frequency": activity_frequency,
                "detections_per_active_day": detections_per_active_day,
                "spatial_diameter_km": spatial_diameter_km,

                # extension: spread dynamics
                "nightly": nightly,
                "centroid_drift_km": centroid_drift_km,
                "displacement_km": displacement_km,
                "spread_rate_km_per_day": spread_rate_km_per_day,
                "max_daily_diameter_km": max_daily_diameter_km,

                "mean_frp": mean_frp,
                "max_frp": float(frp_vals.max()),
                "std_frp": std_frp,
                "frp_cv": frp_cv,

                "mean_bright_ti4": float(ti4_vals.mean()),
                "max_bright_ti4": float(ti4_vals.max()),
                "std_bright_ti4": float(ti4_vals.std()) if len(ti4_vals) > 1 else 0.0,

                "mean_bright_ti5": float(ti5_vals.mean()),
                "max_bright_ti5": float(ti5_vals.max()),
                "std_bright_ti5": float(ti5_vals.std()) if len(ti5_vals) > 1 else 0.0,

                "frp_range": float(frp_vals.max() - frp_vals.min()),
                "ti4_range": float(ti4_vals.max() - ti4_vals.min()),
                "ti5_range": float(ti5_vals.max() - ti5_vals.min()),
            }
        )

    features_df = pd.DataFrame(event_stats)

    # Fill residual NaNs (single-detection events) without touching dates.
    numeric_cols = features_df.select_dtypes(include=[np.number]).columns
    features_df[numeric_cols] = features_df[numeric_cols].fillna(0)

    return features_df
