"""
End-to-end GeoSentinel ML pipeline.

    detections
      -> preprocess (night filter, cross-sensor normalisation)
      -> event formation (daily complete linkage + temporal union-find)
      -> feature engineering (frozen 11 + spread dynamics)
      -> OSM context enrichment (nearest industrial entity per class)
      -> burst context (co-located contemporaneous sibling events)
      -> exposure (population at risk, land cover)
      -> behaviour model (frozen RobustScaler + KMeans)
      -> anomaly strength (Isolation Forest / robust z-score)
      -> site baselines (site-relative deviation, growth trend)
      -> domain decision (three-class + confidence + evidence)
      -> subtype (flare / kiln / steel / mining / agri / wildfire)
      -> priority scoring (transparent weighted composite)

Returns one row per thermal event, ready for the API layer.
"""

import logging

from .anomaly import compute_anomaly_strength
from .baseline import apply_site_context, compute_site_baselines
from .context import add_burst_context, enrich_with_context
from .decision import apply_domain_decision
from .event_formation import form_events
from .exposure import apply_exposure
from .feature_engineering import calculate_event_features
from .model import BehaviorModel
from .preprocessing import load_and_preprocess_viirs
from .scoring import compute_priority
from .subtype import classify_subtype

logger = logging.getLogger(__name__)


class MLPipeline:
    """Stateless predictor built on the frozen behaviour model."""

    def __init__(self, artifacts_dir=None):
        self.model = BehaviorModel(artifacts_dir)

    def predict(self, viirs_data, osm_data=None, history=None):
        """
        Run the complete prediction pipeline.

        Args:
            viirs_data: path to a detections CSV or a pandas DataFrame.
            osm_data: path to osm_points.csv or a DataFrame. When None,
                contextual evidence is disabled and the pipeline degrades
                gracefully to thermal/temporal reasoning only.
            history: optional DataFrame of *historical* detections used to
                build per-site baselines. When supplied, anomaly scoring
                becomes site-relative rather than batch-relative.

        Returns:
            DataFrame with one row per event, or None when there is
            nothing to classify.
        """
        detections = load_and_preprocess_viirs(viirs_data)
        if len(detections) == 0:
            logger.info("Pipeline: no valid detections after preprocessing.")
            return None

        event_mapping = form_events(detections)
        if len(event_mapping) == 0:
            logger.info("Pipeline: event formation produced no events.")
            return None

        events_df = calculate_event_features(detections, event_mapping)
        events_df = enrich_with_context(events_df, osm_data)
        events_df = add_burst_context(events_df)
        events_df = apply_exposure(events_df)
        events_df = self.model.predict(events_df)
        events_df = compute_anomaly_strength(events_df)

        baselines = compute_site_baselines(history) if history is not None else None
        events_df = apply_site_context(events_df, baselines)

        events_df = apply_domain_decision(events_df)
        events_df = classify_subtype(events_df)
        events_df = compute_priority(events_df)

        logger.info(
            "Pipeline complete: %d detections -> %d events",
            len(detections), len(events_df),
        )
        return events_df
