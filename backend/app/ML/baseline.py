"""
Site-relative behavioural baselines.

The problem this solves
-----------------------
Batch-relative anomaly detection answers "is this unusual compared with
everything else analysed tonight?". That is a useful first cut, but it is
not what an operations team needs, and it is not what the project deck
promises. The deck promises a comparison with **past patterns**: is this
refinery unusual *for this refinery*?

Those are different questions with different answers. A steel plant is
permanently in the top percentile of any national batch -- batch-relative
scoring flags it every single night, which is exactly how an alert channel
becomes noise. Compared against its own 90-day history, the same plant is
unremarkable until the night it genuinely is not.

What this module provides
-------------------------
``derive_site_id``        stable spatial identity across runs and nights
``compute_site_baselines`` rolling per-site statistics from detection history
``apply_site_context``     site deviation, growth trend, 30-day persistence

Two-tier scoring
----------------
Sites with sufficient history get a **site-relative** deviation. Sites
without fall back to the **batch-relative** score from ``anomaly.py``.
Which tier was used is always reported in ``deviation_basis`` -- the system
never hides that it is reasoning from a thin baseline.
"""

import logging

import numpy as np
import pandas as pd

from .config import (
    BASELINE_MIN_ACTIVE_NIGHTS,
    BASELINE_MIN_SPAN_DAYS,
    BASELINE_WINDOW_DAYS,
    PERSISTENCE_WINDOW_DAYS,
    SITE_DEVIATION_Z_SATURATION,
    SITE_GRID_DEGREES,
    TREND_DECLINING_THRESHOLD,
    TREND_RISING_THRESHOLD,
    TREND_WINDOW_DAYS,
)

logger = logging.getLogger(__name__)


def derive_site_id(latitude, longitude, grid=SITE_GRID_DEGREES):
    """
    Stable identity for a location, so the same facility resolves to the
    same site across nights and across analysis runs.

    Deliberately a deterministic grid snap rather than a clustering step:
    it is reproducible, needs no state, and cannot drift as new events
    arrive. The cell is larger than both the sensor pixel and typical
    geolocation jitter, and smaller than the spacing between distinct
    facilities.
    """
    if latitude is None or longitude is None:
        return None
    if isinstance(latitude, float) and np.isnan(latitude):
        return None
    lat_cell = int(np.floor(float(latitude) / grid))
    lon_cell = int(np.floor(float(longitude) / grid))
    return f"S{lat_cell}_{lon_cell}"


def _robust_scale(values):
    """MAD-based scale, falling back to std, never zero."""
    median = float(np.median(values))
    mad = float(np.median(np.abs(values - median)))
    if mad > 0:
        return median, mad * 1.4826
    std = float(np.std(values))
    return median, (std if std > 0 else 1.0)


def compute_site_baselines(detections, as_of=None, window_days=BASELINE_WINDOW_DAYS):
    """
    Build per-site rolling statistics from raw detection history.

    Args:
        detections: DataFrame with latitude, longitude, acq_date, frp
            (and optionally bright_ti4). This is the *historical archive*,
            not the current analysis window.
        as_of: end of the baseline window (defaults to the latest date).
        window_days: how much history defines "normal".

    Returns:
        DataFrame indexed by site_id with the baseline statistics, or an
        empty frame when there is no usable history.
    """
    empty = pd.DataFrame(
        columns=[
            "site_id", "baseline_median_frp", "baseline_scale_frp",
            "baseline_active_nights", "baseline_span_days",
            "baseline_mean_nightly_frp", "persistence_30d",
            "trend_recent_frp", "trend_previous_frp", "growth_trend",
            "growth_trend_pct", "trend_window_days", "baseline_reliable",
        ]
    ).set_index("site_id")

    if detections is None or len(detections) == 0:
        return empty

    df = detections.copy()
    if not pd.api.types.is_datetime64_any_dtype(df["acq_date"]):
        df["acq_date"] = pd.to_datetime(df["acq_date"], errors="coerce")

    # History arrives from several places -- a CSV extract, an asyncpg
    # row, a DataFrame -- and the CSV path delivers strings. Coerce at the
    # boundary: without this, pandas silently concatenates string FRP
    # values instead of summing them, producing nonsense baselines rather
    # than an error.
    for column in ("latitude", "longitude", "frp"):
        if column in df.columns:
            df[column] = pd.to_numeric(df[column], errors="coerce")

    df = df.dropna(subset=["acq_date", "latitude", "longitude", "frp"])
    if len(df) == 0:
        logger.info("No usable history after coercion; baselines unavailable.")
        return empty

    as_of = pd.to_datetime(as_of) if as_of is not None else df["acq_date"].max()
    window_start = as_of - pd.Timedelta(days=window_days)
    df = df[(df["acq_date"] > window_start) & (df["acq_date"] <= as_of)]
    if len(df) == 0:
        return empty

    df["site_id"] = [
        derive_site_id(lat, lon)
        for lat, lon in zip(df["latitude"].to_numpy(), df["longitude"].to_numpy())
    ]

    persistence_start = as_of - pd.Timedelta(days=PERSISTENCE_WINDOW_DAYS)

    # The trend compares the most recent window against the one before it.
    # A fixed 30-day split needs 60 days of history; with less than that
    # every detection lands in the "recent" half and the trend is
    # unknowable. Fall back to splitting whatever history exists down the
    # middle, which is the same comparison at a shorter baseline. The
    # window actually used is reported, so a short baseline is visible
    # rather than implied.
    span_start = df["acq_date"].min()
    available_days = max(int((as_of - span_start).days), 1)
    trend_window = (
        TREND_WINDOW_DAYS
        if available_days >= 2 * TREND_WINDOW_DAYS
        else max(available_days // 2, 1)
    )
    trend_split = as_of - pd.Timedelta(days=trend_window)
    logger.info(
        "Baseline trend window: %d days (history spans %d days)",
        trend_window, available_days,
    )

    records = []
    for site_id, group in df.groupby("site_id"):
        frp = group["frp"].to_numpy(dtype=float)
        median_frp, scale_frp = _robust_scale(frp)

        nights = group["acq_date"].dt.normalize()
        active_nights = int(nights.nunique())
        span_days = int((nights.max() - nights.min()).days) + 1

        # Deck: "persistence tracking (30-day rolling)".
        recent_nights = nights[nights > persistence_start]
        persistence_30d = round(
            recent_nights.nunique() / PERSISTENCE_WINDOW_DAYS, 4
        )

        # Deck: "growth trend".
        recent = group[group["acq_date"] > trend_split]["frp"]
        previous = group[group["acq_date"] <= trend_split]["frp"]
        recent_mean = float(recent.mean()) if len(recent) else np.nan
        previous_mean = float(previous.mean()) if len(previous) else np.nan

        if np.isnan(recent_mean) or np.isnan(previous_mean) or previous_mean <= 0:
            trend, trend_pct = "unknown", None
        else:
            change = (recent_mean - previous_mean) / previous_mean
            trend_pct = round(change * 100, 1)
            if change >= TREND_RISING_THRESHOLD:
                trend = "rising"
            elif change <= TREND_DECLINING_THRESHOLD:
                trend = "declining"
            else:
                trend = "stable"

        reliable = (
            active_nights >= BASELINE_MIN_ACTIVE_NIGHTS
            and span_days >= BASELINE_MIN_SPAN_DAYS
        )

        records.append({
            "site_id": site_id,
            "baseline_median_frp": round(median_frp, 3),
            "baseline_scale_frp": round(scale_frp, 3),
            "baseline_active_nights": active_nights,
            "baseline_span_days": span_days,
            "baseline_mean_nightly_frp": round(float(frp.mean()), 3),
            "persistence_30d": persistence_30d,
            "trend_recent_frp": None if np.isnan(recent_mean) else round(recent_mean, 3),
            "trend_previous_frp": None if np.isnan(previous_mean) else round(previous_mean, 3),
            "growth_trend": trend,
            "growth_trend_pct": trend_pct,
            "trend_window_days": trend_window,
            "baseline_reliable": reliable,
        })

    baselines = pd.DataFrame(records).set_index("site_id")
    logger.info(
        "Site baselines: %d sites over %d days, %d with reliable history",
        len(baselines), window_days, int(baselines["baseline_reliable"].sum()),
    )
    return baselines


def apply_site_context(events_df, baselines=None):
    """
    Attach site identity and, where history allows, a site-relative
    deviation that supersedes the batch-relative anomaly score.

    Adds:
        site_id, deviation_basis ('site' | 'batch'),
        site_deviation (0-100 or None), growth_trend, growth_trend_pct,
        persistence_30d, baseline_median_frp, and -- when a reliable
        baseline exists -- an updated anomaly_score plus an evidence line
        stated in terms of the site's own history.
    """
    df = events_df.copy()
    if len(df) == 0:
        return df

    df["site_id"] = [
        derive_site_id(lat, lon)
        for lat, lon in zip(df["centroid_lat"].to_numpy(), df["centroid_lon"].to_numpy())
    ]

    columns = [
        "site_deviation", "growth_trend", "growth_trend_pct", "persistence_30d",
        "baseline_median_frp", "baseline_active_nights",
    ]
    for column in columns:
        df[column] = None
    df["deviation_basis"] = "batch"

    if baselines is None or len(baselines) == 0:
        logger.info("No site baselines available; anomaly stays batch-relative.")
        return df

    upgraded = 0
    # np.asarray/to_numpy can hand back a READ-ONLY view of the DataFrame's
    # block when the dtype already matches, and writing to it raises
    # "assignment destination is read-only". Copy explicitly: this only
    # surfaces on larger frames, where astype() is a no-op rather than a
    # cast, so a small-fixture test will not catch it.
    anomaly_scores = np.array(
        df.get("anomaly_score", pd.Series(np.zeros(len(df)))).astype(float),
        dtype=float, copy=True,
    )
    evidence_column = (
        list(df["anomaly_evidence"]) if "anomaly_evidence" in df else [[] for _ in range(len(df))]
    )

    for position, (_, row) in enumerate(df.iterrows()):
        site_id = row["site_id"]
        if site_id is None or site_id not in baselines.index:
            continue

        baseline = baselines.loc[site_id]
        df.iat[position, df.columns.get_loc("growth_trend")] = baseline["growth_trend"]
        df.iat[position, df.columns.get_loc("growth_trend_pct")] = baseline["growth_trend_pct"]
        df.iat[position, df.columns.get_loc("persistence_30d")] = baseline["persistence_30d"]
        df.iat[position, df.columns.get_loc("baseline_median_frp")] = baseline["baseline_median_frp"]
        df.iat[position, df.columns.get_loc("baseline_active_nights")] = int(
            baseline["baseline_active_nights"]
        )

        if not bool(baseline["baseline_reliable"]):
            continue

        median = float(baseline["baseline_median_frp"])
        scale = float(baseline["baseline_scale_frp"]) or 1.0
        observed = float(row.get("max_frp", 0.0) or 0.0)

        z = (observed - median) / scale
        site_deviation = float(np.clip(z / SITE_DEVIATION_Z_SATURATION, 0.0, 1.0) * 100.0)

        df.iat[position, df.columns.get_loc("site_deviation")] = round(site_deviation, 1)
        df.iat[position, df.columns.get_loc("deviation_basis")] = "site"
        anomaly_scores[position] = site_deviation
        upgraded += 1

        ratio = observed / median if median > 0 else None
        line = (
            f"Peak radiative power is {ratio:.1f}x this site's own "
            f"{int(baseline['baseline_active_nights'])}-night median "
            f"({observed:.1f} MW vs {median:.1f} MW)"
            if ratio
            else f"Peak radiative power {observed:.1f} MW against this site's own history"
        )
        evidence_column[position] = [line] + list(evidence_column[position])

        if baseline["growth_trend"] in ("rising", "declining"):
            evidence_column[position].append(
                f"Site activity is {baseline['growth_trend']} "
                f"({baseline['growth_trend_pct']:+.0f}% over the last "
                f"{int(baseline.get('trend_window_days') or TREND_WINDOW_DAYS)} days)"
            )

    df["anomaly_score"] = np.round(anomaly_scores, 1)
    df["anomaly_evidence"] = evidence_column

    logger.info(
        "Site context: %d of %d events scored against their own history "
        "(the rest remain batch-relative)",
        upgraded, len(df),
    )
    return df
