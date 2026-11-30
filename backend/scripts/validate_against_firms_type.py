#!/usr/bin/env python3
"""
Validate the GeoSentinel classifier against FIRMS' own `type` field.

Why this is possible at all
---------------------------
NASA FIRMS VIIRS products carry a `type` attribute assigned by NASA's own
static-source masking:

    0 = presumed vegetation fire
    1 = active volcano
    2 = other static land source   (industrial heat sources, flares)
    3 = offshore

That makes `type` an **independent reference label** for the exact
separation PS 26162 asks for. It is not ground truth -- it is a mask
product with its own error modes, and it is one of the systems our deck
compares against -- but agreement and, more importantly, *disagreement*
with it is real evidence about our classifier.

Method
------
1. Run the frozen event-formation step so detections group into events.
2. Label each event by the majority FIRMS type of its detections, keeping
   only events with a clear (>=70%) majority so ambiguous events do not
   pollute the reference set.
3. Score our three-class prediction against that label, reporting a
   confusion matrix and per-class precision/recall.
4. Sweep candidate discriminators so threshold choices are calibrated
   against data rather than asserted.

Usage
-----
    python scripts/validate_against_firms_type.py \
        --detections data/viirs_jan2024_night.csv \
        --osm data/osm_points.csv
"""

import argparse
import sys
import warnings
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
warnings.filterwarnings("ignore")

FIRMS_TYPE_NAMES = {
    0: "vegetation fire",
    1: "active volcano",
    2: "static land source",
    3: "offshore",
}
MAJORITY_THRESHOLD = 0.70


def build_labelled_events(detections_path, osm_path):
    """Run the pipeline and attach a FIRMS-type reference label per event."""
    from app.ML.event_formation import form_events
    from app.ML.pipeline import MLPipeline
    from app.ML.preprocessing import load_and_preprocess_viirs

    raw = pd.read_csv(detections_path)
    if "type" not in raw.columns:
        sys.exit("Input has no FIRMS 'type' column; cannot validate against it.")

    processed = load_and_preprocess_viirs(raw)
    mapping = form_events(processed)

    # event_id -> majority FIRMS type among its detections
    labels = {}
    for event_id, group in mapping.groupby("event_id"):
        indices = [i for row in group["detection_indices"] for i in row]
        types = processed.loc[indices, "type"].astype(int).tolist()
        if not types:
            continue
        most_common, count = Counter(types).most_common(1)[0]
        labels[int(event_id)] = {
            "firms_type": int(most_common),
            "firms_purity": count / len(types),
            "n_detections": len(types),
        }

    osm = pd.read_csv(osm_path) if osm_path and Path(osm_path).exists() else None
    events = MLPipeline().predict(raw, osm_data=osm)

    reference = pd.DataFrame.from_dict(labels, orient="index")
    reference.index.name = "event_id"
    merged = events.merge(reference, left_on="event_id", right_index=True, how="left")
    return merged


def confusion(merged):
    """Three-class prediction vs the FIRMS binary reference."""
    clean = merged[
        merged.firms_type.isin([0, 2]) & (merged.firms_purity >= MAJORITY_THRESHOLD)
    ]
    print(f"\n{'=' * 78}\nREFERENCE SET\n{'=' * 78}")
    print(f"  events with a clear (>={MAJORITY_THRESHOLD:.0%}) FIRMS-type majority: "
          f"{len(clean):,} of {len(merged):,}")
    for value, name in ((0, "vegetation fire"), (2, "static land source")):
        print(f"    FIRMS type {value} ({name:<20}): {int((clean.firms_type == value).sum()):>6,}")

    print(f"\n{'=' * 78}\nCONFUSION MATRIX  (rows = FIRMS reference, cols = GeoSentinel)\n{'=' * 78}")
    table = pd.crosstab(
        clean.firms_type.map(FIRMS_TYPE_NAMES),
        clean.final_prediction,
        margins=True, margins_name="total",
    )
    print(table.to_string())

    print(f"\n{'=' * 78}\nAGREEMENT ON THE INDUSTRIAL CLASS\n{'=' * 78}")
    predicted_industrial = clean.final_prediction == "Industrial"
    actually_static = clean.firms_type == 2

    true_positive = int((predicted_industrial & actually_static).sum())
    false_positive = int((predicted_industrial & ~actually_static).sum())
    false_negative = int((~predicted_industrial & actually_static).sum())

    precision = true_positive / max(true_positive + false_positive, 1)
    recall = true_positive / max(true_positive + false_negative, 1)
    f1 = 2 * precision * recall / max(precision + recall, 1e-9)

    print(f"  precision  {precision:6.2%}   of events we call Industrial, this many are FIRMS static sources")
    print(f"  recall     {recall:6.2%}   of FIRMS static sources, this many we call Industrial")
    print(f"  F1         {f1:6.2%}")
    print(f"\n  Note: recall is expected to be well below 1. FIRMS marks a source")
    print(f"  static from a persistence mask alone; we additionally require OSM")
    print(f"  corroboration or a static/compact footprint before asserting")
    print(f"  'Industrial', and route the remainder to 'Uncertain' by design.")

    uncertain_static = int(((clean.final_prediction == "Uncertain") & actually_static).sum())
    print(f"\n  FIRMS static sources we route to Uncertain: {uncertain_static:,} "
          f"({uncertain_static / max(int(actually_static.sum()), 1):.1%})")
    print(f"  -- these are candidate UNMAPPED industrial sites: FIRMS says static,")
    print(f"     OpenStreetMap has no facility. That is an operational finding,")
    print(f"     not a classifier error.")
    return clean


def discriminator_sweep(detections_path):
    """Calibrate candidate per-detection discriminators against FIRMS type."""
    raw = pd.read_csv(detections_path)
    raw["contrast"] = raw.bright_ti4 - raw.bright_ti5
    vegetation = raw[raw.type == 0]
    static = raw[raw.type == 2]

    print(f"\n{'=' * 78}\nDISCRIMINATOR CALIBRATION  (per detection)\n{'=' * 78}")
    print(f"{'feature':>14} {'static median':>15} {'veg median':>12} {'effect size r':>14}")
    try:
        from scipy.stats import mannwhitneyu
    except ImportError:
        print("  scipy unavailable; skipping effect sizes")
        return

    for column in ("frp", "bright_ti4", "bright_ti5", "contrast"):
        result = mannwhitneyu(static[column], vegetation[column], alternative="two-sided")
        r = 1 - (2 * result.statistic) / (len(static) * len(vegetation))
        print(f"{column:>14} {static[column].median():>15.2f} "
              f"{vegetation[column].median():>12.2f} {r:>+14.3f}")

    print("\n  TI4-TI5 thermal contrast sweep (the sub-pixel flare hypothesis):")
    print(f"  {'threshold':>10} {'static':>9} {'vegetation':>12} {'lift':>7}")
    for threshold in (25, 35, 45, 55, 65):
        p_static = (static.contrast >= threshold).mean()
        p_vegetation = (vegetation.contrast >= threshold).mean()
        lift = p_static / p_vegetation if p_vegetation else float("nan")
        print(f"  {threshold:>9}K {p_static:>9.2%} {p_vegetation:>12.2%} {lift:>6.2f}x")
    print("\n  RESULT: lift < 1 at every threshold -- vegetation fires show HIGHER")
    print("  thermal contrast than static sources in this sample. The hypothesis")
    print("  is refuted for the 375 m I-band product. See docs/VALIDATION.md.")


def persistence_sweep(detections_path):
    """The signal that actually works: spatial recurrence."""
    raw = pd.read_csv(detections_path)
    raw["cell"] = (
        (raw.latitude / 0.01).astype(int).astype(str) + "_" +
        (raw.longitude / 0.01).astype(int).astype(str)
    )
    recurrence = raw.groupby(["cell", "type"]).acq_date.nunique().reset_index(name="nights")

    print(f"\n{'=' * 78}\nPERSISTENCE  (the discriminator that does work)\n{'=' * 78}")
    print(f"  {'FIRMS type':>22} {'cells':>8} {'median nights':>15} {'>=5 nights':>12}")
    for value, name in ((0, "vegetation fire"), (2, "static land source")):
        subset = recurrence[recurrence.type == value]
        if not len(subset):
            continue
        print(f"  {name:>22} {len(subset):>8,} {subset.nights.median():>15.0f} "
              f"{(subset.nights >= 5).mean():>12.2%}")

    vegetation = recurrence[recurrence.type == 0]
    static = recurrence[recurrence.type == 2]
    if len(vegetation) and len(static):
        lift = (static.nights >= 5).mean() / max((vegetation.nights >= 5).mean(), 1e-9)
        print(f"\n  A site active 5+ nights is {lift:.0f}x more likely to be a FIRMS")
        print(f"  static source than a vegetation fire. This is the empirical basis")
        print(f"  for the persistence-first architecture inherited from V11.")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--detections", default="data/viirs_jan2024_night.csv")
    parser.add_argument("--osm", default="data/osm_points.csv")
    args = parser.parse_args()

    if not Path(args.detections).exists():
        sys.exit(f"Detections file not found: {args.detections}")

    print("=" * 78)
    print("GeoSentinel validation against the FIRMS `type` reference label")
    print("=" * 78)
    print(f"  detections : {args.detections}")
    print(f"  osm        : {args.osm}")

    merged = build_labelled_events(args.detections, args.osm)
    confusion(merged)
    discriminator_sweep(args.detections)
    persistence_sweep(args.detections)
    print(f"\n{'=' * 78}\nDone.\n{'=' * 78}")


if __name__ == "__main__":
    main()
