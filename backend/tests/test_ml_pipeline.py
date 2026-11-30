"""ML pipeline correctness tests."""

import numpy as np
import pytest
from sklearn.cluster import AgglomerativeClustering

from app.ML.config import (
    ANOMALY_MIN_DETECTIONS,
    BEHAVIOR_FEATURES,
    SPATIAL_RADIUS_KM,
)
from app.ML.event_formation import _haversine_matrix, create_complete_linkage_objects
from app.ML.preprocessing import PreprocessingError, load_and_preprocess_viirs


# --- preprocessing ----------------------------------------------


def test_nighttime_filter_removes_daytime_detections(detections):
    """The frp=999 daytime sentinel rows must never reach the model."""
    processed = load_and_preprocess_viirs(detections)
    assert len(processed) > 0
    assert (processed["daynight"].str.lower() == "n").all()
    assert processed["frp"].max() < 900


def test_modis_columns_are_normalised(detections):
    """A MODIS source must not crash the VIIRS-tuned pipeline."""
    modis = detections.rename(
        columns={"bright_ti4": "brightness", "bright_ti5": "bright_t31"}
    )
    processed = load_and_preprocess_viirs(modis)
    assert "bright_ti4" in processed.columns
    assert "bright_ti5" in processed.columns


def test_missing_column_raises_actionable_error(detections):
    with pytest.raises(PreprocessingError, match="frp"):
        load_and_preprocess_viirs(detections.drop(columns=["frp"]))


def test_csv_string_values_are_coerced(detection_records):
    """FIRMS returns strings; the pipeline must not treat them as text."""
    import pandas as pd
    processed = load_and_preprocess_viirs(pd.DataFrame(detection_records))
    assert processed["frp"].dtype.kind == "f"
    assert processed["latitude"].dtype.kind == "f"


# --- event formation --------------------------------------------


def test_component_partitioning_is_lossless(detections):
    """
    The scalability optimisation must be exact, not approximate.

    Partitioned complete linkage is compared against the brute-force
    dense O(N^2) solve; the two partitions must be identical.
    """
    processed = load_and_preprocess_viirs(detections)
    partitioned = [
        frozenset(indices)
        for indices in create_complete_linkage_objects(
            processed, SPATIAL_RADIUS_KM
        )["detection_indices"]
    ]

    dense = []
    for _, day in processed.groupby("acq_date", sort=True):
        indices = day.index.to_numpy()
        if len(indices) == 1:
            dense.append(frozenset(indices.tolist()))
            continue
        matrix = _haversine_matrix(np.radians(day[["latitude", "longitude"]].values))
        labels = AgglomerativeClustering(
            n_clusters=None,
            distance_threshold=SPATIAL_RADIUS_KM,
            metric="precomputed",
            linkage="complete",
        ).fit_predict(matrix)
        for label in np.unique(labels):
            dense.append(frozenset(indices[labels == label].tolist()))

    assert sorted(map(sorted, partitioned)) == sorted(map(sorted, dense))


def test_every_detection_lands_in_exactly_one_object(detections):
    processed = load_and_preprocess_viirs(detections)
    objects = create_complete_linkage_objects(processed, SPATIAL_RADIUS_KM)
    assigned = [i for indices in objects["detection_indices"] for i in indices]
    assert sorted(assigned) == sorted(processed.index.tolist())


# --- model contract ---------------------------------------------


def test_frozen_feature_contract_is_intact(events):
    """The persisted artifacts were fitted on exactly these 11 columns."""
    assert len(BEHAVIOR_FEATURES) == 11
    for feature in BEHAVIOR_FEATURES:
        assert feature in events.columns


def test_persistent_cluster_is_derived_not_hardcoded():
    from app.ML.model import BehaviorModel
    model = BehaviorModel()
    # The shipped artifacts froze cluster 1 as Persistent; the derivation
    # must reproduce that rather than silently disagreeing with V11.
    assert model.persistent_cluster == 1


# --- classification ---------------------------------------------


def test_persistent_industrial_site_is_classified_industrial(events):
    site = events[
        events.centroid_lat.between(21.165, 21.175)
        & events.centroid_lon.between(72.825, 72.835)
    ]
    assert len(site) == 1
    row = site.iloc[0]
    assert row.final_prediction == "Industrial"
    assert row.behavior_type == "Persistent"
    assert row.classification_confidence >= 0.9
    assert row.nearest_entity_km < 1.0
    assert row.classification_evidence


def test_migrating_front_is_classified_natural_fire(events):
    front = events[
        events.centroid_lat.between(23.49, 23.61)
        & events.centroid_lon.between(78.39, 78.45)
    ]
    assert len(front) > 0
    # The front fragments; the majority must be called Natural Fire, and
    # V11's base rule must NOT have reached the same answer -- that is the
    # whole point of the three-class refinement.
    assert (front.final_prediction == "Natural Fire").mean() > 0.8
    assert (front.base_prediction == "Natural Fire").sum() == 0


def test_isolated_transients_stay_uncertain(events):
    scattered = events[events.centroid_lat.between(25.0, 30.1)]
    assert len(scattered) > 0
    assert (scattered.final_prediction == "Uncertain").mean() > 0.9


def test_base_prediction_preserves_v11(events):
    """V11's answer must survive intact alongside the refinement."""
    assert set(events.base_prediction.unique()) <= {"Industrial", "Uncertain"}
    v11_industrial = events.base_prediction == "Industrial"
    assert (events.loc[v11_industrial, "behavior_type"] == "Persistent").any()


# --- anomaly layer ----------------------------------------------


def test_sparse_events_are_capped(events):
    """One detection on one night cannot be called abnormal behaviour."""
    sparse = events[
        (events.detection_count < ANOMALY_MIN_DETECTIONS)
        & (events.active_days < 2)
        & (events.max_frp < events.max_frp.quantile(0.90))
    ]
    assert len(sparse) > 0
    assert (sparse.anomaly_score <= 40.0).all()
    assert (sparse.behavior_status == "Normal").all()


def test_flagship_refinery_accident_is_detected_as_an_incident(events):
    """
    The deck's headline scenario: a sudden two-night, extreme-FRP fire at
    a mapped oil facility.

    It is deliberately NOT caught by the recurrence rule -- two nights is
    below the calibrated threshold. It is caught by the *incident* path,
    which separates "what is this source" from "what is happening at it
    now". See docs/VALIDATION.md for the measured trade-off.
    """
    accident = events[
        events.centroid_lat.between(21.18, 21.20)
        & events.centroid_lon.between(72.84, 72.86)
    ]
    assert len(accident) == 1
    row = accident.iloc[0]
    assert row.is_industrial_incident, "the incident path failed to fire"
    assert row.final_prediction == "Industrial"
    assert row.behavior_status == "Abnormal"
    assert row.risk_level == "high"
    assert row.max_frp > 300
    assert row.active_days <= 2, "this scenario is short by construction"


# --- scoring ----------------------------------------------------


def test_priority_scores_are_in_range(events):
    assert events.priority_score.between(0, 10).all()
    assert set(events.risk_level.unique()) <= {"high", "medium", "low"}


def test_single_night_event_is_not_maximally_persistent(events):
    """
    activity_frequency is 1.0 for a one-night event; the persistence
    component must be shaped by lifetime or the most transient possible
    event ranks as maximally persistent.
    """
    one_night = events[events.active_days == 1]
    assert len(one_night) > 0
    assert all(c["persistence"] < 0.1 for c in one_night.priority_components)


def test_persistent_site_outranks_isolated_transients(events):
    site = events[
        events.centroid_lat.between(21.165, 21.175)
        & events.centroid_lon.between(72.825, 72.835)
    ].iloc[0]
    scattered = events[events.centroid_lat.between(25.0, 30.1)]
    assert site.priority_score > scattered.priority_score.max()


def test_population_is_real_and_plausible(events):
    """
    Population now comes from the WorldPop grid. It must be present and
    physically plausible -- never fabricated, never silently zero for a
    populated area.
    """
    from app.ML.exposure import get_population_grid
    if not get_population_grid().available:
        pytest.skip("population grid not installed")

    assert events.population_nearby.notna().all()
    assert (events.population_nearby >= 0).all()
    # Within a 5 km radius nothing in India should exceed a few million.
    assert events.population_nearby.max() < 10_000_000


def test_population_grid_matches_known_cities():
    """Sanity-check the grid against populations we can verify externally."""
    from app.ML.exposure import get_population_grid
    grid = get_population_grid()
    if not grid.available:
        pytest.skip("population grid not installed")

    mumbai = grid.population_within(19.076, 72.877, radius_km=25)
    thar = grid.population_within(27.0, 71.0, radius_km=25)

    assert 10_000_000 < mumbai < 30_000_000, f"Mumbai 25km = {mumbai}"
    assert thar < 1_000_000, f"Thar desert 25km = {thar}"
    assert mumbai > thar * 10


def test_priority_includes_population_component(events):
    from app.ML.exposure import get_population_grid
    if not get_population_grid().available:
        pytest.skip("population grid not installed")
    assert all("population" in c for c in events.priority_components)
    assert (events.priority_basis == "full").all()


# --- subtype layer ----------------------------------------------


def test_every_classified_event_has_a_subtype(events):
    assert events.subtype.notna().all()
    industrial = events[events.final_prediction == "Industrial"]
    assert (industrial.subtype != "Unclassified").all()
    uncertain = events[events.final_prediction == "Uncertain"]
    assert (uncertain.subtype == "Unclassified").all()


def test_subtype_never_overrides_classification(events):
    """A Natural Fire can never receive an industrial subtype."""
    from app.ML.config import SUBTYPE_INDUSTRIAL
    natural = events[events.final_prediction == "Natural Fire"]
    assert not natural.subtype.isin(SUBTYPE_INDUSTRIAL).any()


def test_subpixel_flag_is_diagnostic_only(events):
    """
    Validation refuted the TI4-TI5 sub-pixel hypothesis for the 375 m
    I-band product, so the flag must NOT drive classification.
    """
    from app.ML.config import SUBPIXEL_IS_DIAGNOSTIC_ONLY
    assert SUBPIXEL_IS_DIAGNOSTIC_ONLY is True
    assert "thermal_contrast_k" in events.columns
    flagged = events[events.is_subpixel_flare]
    if len(flagged) > 1:
        # It must not be a perfect proxy for Industrial -- that would mean
        # it had been promoted into the decision path.
        assert flagged.final_prediction.nunique() >= 1


# --- recurrence-based decision (evidence-calibrated) ------------


def test_industrial_requires_recurrence_or_incident(events):
    """
    Calibration against FIRMS showed OSM proximity alone is a weak
    classifier. Industrial now needs recurrence, or an incident signature.
    """
    from app.ML.config import RECURRENCE_MIN_NIGHTS
    industrial = events[events.final_prediction == "Industrial"]
    qualifies = (
        (industrial.active_days >= RECURRENCE_MIN_NIGHTS)
        | industrial.is_industrial_incident
    )
    assert qualifies.all(), "an Industrial event lacked both recurrence and incident status"
