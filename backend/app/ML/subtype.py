"""
Multi-class subtype refinement.

The three-class decision answers *what kind of thing* a thermal source is
(Industrial / Natural Fire / Uncertain). Subtype answers *what kind of
industry* or *what kind of burn* -- the distinction the problem statement
cares about operationally, because a brick kiln, a gas flare and a steel
furnace demand completely different responses.

Design constraints
------------------
1. **Subordinate, never overriding.** Subtype refines the primary class;
   it cannot change it. An event classified Natural Fire can never be
   given an industrial subtype.
2. **Evidence over confidence.** There is no labelled subtype ground
   truth for India, so every subtype ships a confidence and an evidence
   list, and an honest ``Unclassified`` bucket exists and is used.
3. **Two orthogonal inputs.** Infrastructure identity (which OSM entity
   class is nearest) and thermal behaviour (how it burns). Agreement
   between them yields strong confidence; either alone yields moderate.

Sub-pixel flare detection
-------------------------
A gas flare is metres across -- far smaller than a 375 m VIIRS pixel --
yet it is detectable. A very hot sub-pixel source raises the 4 um band
(``bright_ti4``) far more than the 11 um band (``bright_ti5``), because
Planck's law makes short-wavelength radiance much more sensitive to
temperature. The TI4-TI5 **thermal contrast** is therefore a direct proxy
for sub-pixel source temperature, and is the physical principle behind
VIIRS Nightfire.

    gas flare     TI4 ~ 360 K, TI5 ~ 300 K  ->  contrast ~ 60 K
    biomass fire  TI4 ~ 330 K, TI5 ~ 295 K  ->  contrast ~ 35 K

High contrast on a compact, recurring source is strong evidence of a
sub-pixel industrial flare rather than a spread surface fire.
"""

import logging

import numpy as np
import pandas as pd

from .config import (
    AGRI_BURN_SEASON,
    BRICK_KILN_SEASON,
    BURST_MIN_NEIGHBORS,
    FLARE_MAX_DIAMETER_KM,
    FLARE_MAX_FRP_CV,
    FLARE_MIN_ACTIVITY_FREQUENCY,
    MINING_MIN_DIAMETER_KM,
    STEEL_MIN_BRIGHTNESS_K,
    SUBPIXEL_CONTRAST_K,
    SUBPIXEL_MAX_DIAMETER_KM,
    SUBPIXEL_MIN_ACTIVITY,
    SUBTYPE_CONFIDENCE_MODERATE,
    SUBTYPE_CONFIDENCE_STRONG,
    SUBTYPE_CONFIDENCE_WEAK,
    SUBTYPE_UNKNOWN,
    WILDFIRE_SEASON,
)

logger = logging.getLogger(__name__)

# Which OSM entity class implies which industrial subtype.
ENTITY_TO_SUBTYPE = {
    "power": "Thermal Power",
    "brick": "Brick Kiln",
    "mine": "Mining & Quarry",
    "works": "Steel & Metal",
    "factory": "Steel & Metal",
    "industrial_zone": "Industrial (Other)",
    "depot": "Industrial (Other)",
    "other_industry": "Industrial (Other)",
}


def _month_of(value):
    """Month number of an event's start date, or None."""
    try:
        return int(pd.to_datetime(value).month)
    except (ValueError, TypeError):
        return None


def compute_thermal_contrast(events_df):
    """
    TI4 - TI5 separation, the sub-pixel temperature proxy.

    Added as its own column so it can be inspected, plotted and used by
    the sub-pixel test and the flare subtype alike.
    """
    df = events_df.copy()
    ti4 = df.get("max_bright_ti4", pd.Series(np.zeros(len(df)))).astype(float)
    ti5 = df.get("max_bright_ti5", pd.Series(np.zeros(len(df)))).astype(float)
    df["thermal_contrast_k"] = (ti4 - ti5).round(2)

    mean_ti4 = df.get("mean_bright_ti4", ti4).astype(float)
    mean_ti5 = df.get("mean_bright_ti5", ti5).astype(float)
    df["mean_thermal_contrast_k"] = (mean_ti4 - mean_ti5).round(2)
    return df


def detect_subpixel_flare(row):
    """
    True when the thermal signature indicates a hot source much smaller
    than the sensor pixel: high TI4-TI5 contrast, compact, recurring.
    """
    contrast = float(row.get("thermal_contrast_k", 0.0) or 0.0)
    diameter = float(row.get("spatial_diameter_km", 0.0) or 0.0)
    activity = float(row.get("activity_frequency", 0.0) or 0.0)

    return bool(
        contrast >= SUBPIXEL_CONTRAST_K
        and diameter <= SUBPIXEL_MAX_DIAMETER_KM
        and activity >= SUBPIXEL_MIN_ACTIVITY
    )


def _flare_signature(row):
    """Steady, compact, near-continuous burning from a single stack."""
    return (
        float(row.get("activity_frequency", 0.0) or 0.0) >= FLARE_MIN_ACTIVITY_FREQUENCY
        and float(row.get("frp_cv", 1.0) or 1.0) <= FLARE_MAX_FRP_CV
        and float(row.get("spatial_diameter_km", 99.0) or 99.0) <= FLARE_MAX_DIAMETER_KM
    )


def _industrial_subtype(row, entity, month):
    """Return (subtype, confidence, evidence) for an Industrial event."""
    evidence = []
    entity_subtype = ENTITY_TO_SUBTYPE.get(entity) if entity else None
    subpixel = bool(row.get("is_subpixel_flare", False))
    flare_like = _flare_signature(row)
    contrast = float(row.get("thermal_contrast_k", 0.0) or 0.0)
    brightness = float(row.get("max_bright_ti4", 0.0) or 0.0)
    diameter = float(row.get("spatial_diameter_km", 0.0) or 0.0)

    # --- Gas flare: the sub-pixel signature is decisive ---
    if subpixel and flare_like:
        evidence.append(
            f"Sub-pixel thermal contrast {contrast:.0f} K (TI4-TI5) indicates a "
            "source far hotter and smaller than the 375 m pixel"
        )
        evidence.append(
            f"Burns on {float(row.get('activity_frequency', 0)):.0%} of observed "
            f"nights with low volatility (CV {float(row.get('frp_cv', 0)):.2f}) "
            "- steady flaring, not a fire"
        )
        if entity in ("power", "factory", "works", "other_industry"):
            evidence.append(f"Nearest mapped infrastructure is a {entity.replace('_', ' ')}")
            return "Gas Flare", SUBTYPE_CONFIDENCE_STRONG, evidence
        return "Gas Flare", SUBTYPE_CONFIDENCE_MODERATE, evidence

    # --- Brick kiln: OSM entity plus dry-season firing ---
    if entity == "brick":
        evidence.append("Mapped as a brickworks or kiln in OpenStreetMap")
        if month in BRICK_KILN_SEASON:
            evidence.append(
                f"Active in month {month}, within the Indian kiln firing season "
                "(kilns shut for the monsoon)"
            )
            return "Brick Kiln", SUBTYPE_CONFIDENCE_STRONG, evidence
        return "Brick Kiln", SUBTYPE_CONFIDENCE_MODERATE, evidence

    # --- Thermal power ---
    if entity == "power":
        evidence.append("Mapped as a power plant in OpenStreetMap")
        if float(row.get("activity_frequency", 0.0) or 0.0) >= 0.5:
            evidence.append("Near-continuous thermal output consistent with baseload generation")
            return "Thermal Power", SUBTYPE_CONFIDENCE_STRONG, evidence
        return "Thermal Power", SUBTYPE_CONFIDENCE_MODERATE, evidence

    # --- Mining / quarry ---
    if entity == "mine":
        evidence.append("Mapped as a mine or quarry in OpenStreetMap")
        if diameter >= MINING_MIN_DIAMETER_KM:
            evidence.append(f"Pit-scale footprint ({diameter:.2f} km) consistent with surface extraction")
            return "Mining & Quarry", SUBTYPE_CONFIDENCE_STRONG, evidence
        return "Mining & Quarry", SUBTYPE_CONFIDENCE_MODERATE, evidence

    # --- Steel vs cement: brightness separates melting from calcining ---
    if entity in ("factory", "works"):
        evidence.append(f"Mapped as an industrial {entity} in OpenStreetMap")
        if brightness >= STEEL_MIN_BRIGHTNESS_K:
            evidence.append(
                f"Peak brightness {brightness:.0f} K exceeds the {STEEL_MIN_BRIGHTNESS_K:.0f} K "
                "metal-melting threshold"
            )
            return "Steel & Metal", SUBTYPE_CONFIDENCE_STRONG, evidence
        evidence.append(
            f"Peak brightness {brightness:.0f} K is below the metal-melting threshold - "
            "consistent with a cement or rotary kiln"
        )
        return "Cement & Kiln", SUBTYPE_CONFIDENCE_MODERATE, evidence

    # --- Flare signature without OSM corroboration ---
    if flare_like and subpixel:
        evidence.append(f"Sub-pixel thermal contrast {contrast:.0f} K with no mapped facility nearby")
        return "Gas Flare", SUBTYPE_CONFIDENCE_MODERATE, evidence

    if entity_subtype:
        evidence.append(f"Attributed from the nearest mapped {entity.replace('_', ' ')}")
        return entity_subtype, SUBTYPE_CONFIDENCE_MODERATE, evidence

    evidence.append("Industrial signature with no distinguishing subtype evidence")
    return "Industrial (Other)", SUBTYPE_CONFIDENCE_WEAK, evidence


def _natural_subtype(row, month, land_cover=None):
    """Return (subtype, confidence, evidence) for a Natural Fire event."""
    evidence = []
    burst = int(row.get("burst_neighbor_count", 0) or 0)
    drift = float(row.get("centroid_drift_km", 0.0) or 0.0)
    duration = float(row.get("duration_days", 0.0) or 0.0)

    cropland = land_cover == "cropland"
    forest = land_cover in ("forest", "shrubland")

    # Agricultural burning: many short-lived siblings, in season, on cropland.
    agri_score = 0
    if burst >= BURST_MIN_NEIGHBORS:
        agri_score += 1
    if month in AGRI_BURN_SEASON:
        agri_score += 1
    if duration <= 3:
        agri_score += 1
    if cropland:
        agri_score += 2

    wildfire_score = 0
    if drift >= 1.0:
        wildfire_score += 1
    if month in WILDFIRE_SEASON:
        wildfire_score += 1
    if duration > 3:
        wildfire_score += 1
    if forest:
        wildfire_score += 2

    if agri_score >= 2 and agri_score > wildfire_score:
        if burst >= BURST_MIN_NEIGHBORS:
            evidence.append(
                f"{burst} co-located short-lived burns in the same window - "
                "field-by-field residue burning"
            )
        if month in AGRI_BURN_SEASON:
            evidence.append(
                f"Month {month} falls in an Indian crop-residue burning window "
                "(paddy Oct-Nov, wheat Apr-May)"
            )
        if cropland:
            evidence.append("Underlying land cover is cropland")
        confidence = SUBTYPE_CONFIDENCE_STRONG if cropland else SUBTYPE_CONFIDENCE_MODERATE
        return "Agricultural Burning", confidence, evidence

    if wildfire_score >= 2:
        if drift >= 1.0:
            evidence.append(f"Fire front migrated {drift:.2f} km across the event")
        if month in WILDFIRE_SEASON:
            evidence.append(f"Month {month} falls in the Indian forest fire season")
        if forest:
            evidence.append(f"Underlying land cover is {land_cover}")
        confidence = SUBTYPE_CONFIDENCE_STRONG if forest else SUBTYPE_CONFIDENCE_MODERATE
        return "Wildfire", confidence, evidence

    evidence.append("Natural fire signature without a distinguishing seasonal or spatial pattern")
    return "Natural Fire (Other)", SUBTYPE_CONFIDENCE_WEAK, evidence


def classify_subtype(events_df):
    """
    Attach subtype, subtype_confidence, subtype_evidence,
    is_subpixel_flare and thermal_contrast_k to every event.
    """
    if len(events_df) == 0:
        return events_df

    df = compute_thermal_contrast(events_df)
    df["is_subpixel_flare"] = [detect_subpixel_flare(row) for _, row in df.iterrows()]

    subtypes, confidences, evidences = [], [], []

    for _, row in df.iterrows():
        classification = row.get("final_prediction")
        month = _month_of(row.get("start_date"))
        entity = row.get("nearest_entity") if row.get("osm_industrial_evidence") else None
        land_cover = row.get("land_cover")          # supplied by the exposure layer

        if classification == "Industrial":
            subtype, confidence, evidence = _industrial_subtype(row, entity, month)
        elif classification == "Natural Fire":
            subtype, confidence, evidence = _natural_subtype(row, month, land_cover)
        else:
            subtype = SUBTYPE_UNKNOWN
            confidence = 0.0
            evidence = ["Primary classification is Uncertain - no subtype attempted"]

        subtypes.append(subtype)
        confidences.append(round(confidence, 2))
        evidences.append(evidence)

    df["subtype"] = subtypes
    df["subtype_confidence"] = confidences
    df["subtype_evidence"] = evidences

    logger.info(
        "Subtype layer: %s | %d sub-pixel flare signatures",
        df["subtype"].value_counts().to_dict(),
        int(df["is_subpixel_flare"].sum()),
    )
    return df
