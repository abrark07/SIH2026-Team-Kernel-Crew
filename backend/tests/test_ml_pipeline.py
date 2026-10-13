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


def test_flagship_refinery_accident_is_high_priority(events):
    """
    The deck's headline scenario: a sudden two-night, extreme-FRP fire at
    a mapped oil facility must come out Industrial, Abnormal and high risk.
    """
    accident = events[
        events.centroid_lat.between(21.18, 21.20)
        & events.centroid_lon.between(72.84, 72.86)
    ]
    assert len(accident) == 1
    row = accident.iloc[0]
    assert row.final_prediction == "Industrial"
    assert row.behavior_status == "Abnormal"
    assert row.risk_level == "high"
    assert row.anomaly_score >= 78
    assert row.max_frp > 300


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


def test_population_is_null_not_invented(events):
    """We do not have a population raster, so we must not fabricate one."""
    assert events.population_nearby.isna().all()
