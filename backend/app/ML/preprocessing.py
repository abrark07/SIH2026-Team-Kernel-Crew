"""
VIIRS/MODIS detection loading and preprocessing.

Implements the V11 preprocessing contract (nighttime filtering, valid
thermal attributes, deterministic sort) plus a cross-sensor
normalisation step so that a MODIS FIRMS source does not crash the
VIIRS-tuned pipeline.
"""

import logging
from pathlib import Path

import pandas as pd

from .config import COLUMN_ALIASES

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS = [
    "latitude",
    "longitude",
    "acq_date",
    "frp",
    "bright_ti4",
    "bright_ti5",
]

NUMERIC_COLUMNS = ["latitude", "longitude", "frp", "bright_ti4", "bright_ti5"]


class PreprocessingError(ValueError):
    """Raised when the input detections cannot be made pipeline-ready."""


def normalize_columns(df):
    """
    Rename sensor-specific columns to the VIIRS vocabulary the pipeline
    speaks, and coerce numeric columns that arrive as CSV strings.

    MODIS ``brightness``/``bright_t31`` become ``bright_ti4``/``bright_ti5``.
    Existing VIIRS columns always win over an alias.
    """
    out = df.copy()
    out.columns = [str(c).strip().lower() for c in out.columns]

    for source_col, target_col in COLUMN_ALIASES.items():
        if source_col in out.columns and target_col not in out.columns:
            out[target_col] = out[source_col]
            logger.info(
                "Normalised sensor column '%s' -> '%s'", source_col, target_col
            )

    for col in NUMERIC_COLUMNS:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")

    return out


def load_and_preprocess_viirs(df_or_path, start_date=None, end_date=None):
    """
    Load and preprocess thermal detections as validated in V11.

    Expected columns (after normalisation): acq_date, latitude, longitude,
    daynight, frp, bright_ti4, bright_ti5.

    Returns a DataFrame with a clean RangeIndex.  Raises PreprocessingError
    if a required column is absent, so the caller gets an actionable
    message instead of a KeyError deep in feature engineering.
    """
    if isinstance(df_or_path, (str, Path)):
        df = pd.read_csv(df_or_path)
    else:
        df = df_or_path.copy()

    df = normalize_columns(df)

    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise PreprocessingError(
            "Detection data is missing required column(s): "
            f"{', '.join(missing)}. Present columns: {', '.join(df.columns)}"
        )

    if not pd.api.types.is_datetime64_any_dtype(df["acq_date"]):
        df["acq_date"] = pd.to_datetime(df["acq_date"], errors="coerce")

    # Nighttime filtering (critical as per V11 -- removes solar reflection
    # false positives from rooftops, water bodies and bare rock).
    if "daynight" in df.columns:
        night = df[df["daynight"].astype(str).str.strip().str.lower() == "n"].copy()
        logger.info(
            "Nighttime filter: %d of %d detections retained", len(night), len(df)
        )
    else:
        logger.warning(
            "No 'daynight' column present; proceeding without nighttime filtering."
        )
        night = df.copy()

    if start_date is not None:
        night = night[night["acq_date"] >= pd.to_datetime(start_date)]
    if end_date is not None:
        night = night[night["acq_date"] <= pd.to_datetime(end_date)]

    # Drop records with invalid essential thermal attributes.
    before = len(night)
    night = night.dropna(subset=REQUIRED_COLUMNS)
    if before != len(night):
        logger.info("Dropped %d detections with invalid attributes", before - len(night))

    # Deterministic sort (V11 requirement -- clustering must be reproducible).
    night = night.sort_values(
        ["acq_date", "latitude", "longitude"]
    ).reset_index(drop=True)

    return night
