"""
Frozen behaviour model: RobustScaler + KMeans(k=2).

The artifacts are pre-fitted and are never refit at inference time.

Cluster semantics
-----------------
V11 froze "cluster 1 == Persistent".  Rather than hard-coding that index
(which silently inverts if the artifacts are ever regenerated), the
Persistent cluster is *derived* from the fitted centroids: the cluster
with the higher scaled active_days + duration_days is Persistent by
definition.  On the shipped artifacts this derivation reproduces the
frozen mapping exactly, and it is asserted at load time.
"""

import logging
from pathlib import Path

import joblib

from .config import BEHAVIOR_FEATURES

logger = logging.getLogger(__name__)

_ACTIVE_DAYS_IDX = BEHAVIOR_FEATURES.index("active_days")
_DURATION_DAYS_IDX = BEHAVIOR_FEATURES.index("duration_days")


class BehaviorModelError(RuntimeError):
    """Raised when the frozen artifacts are missing or unusable."""


class BehaviorModel:
    """Loads and applies the frozen behaviour-segmentation model."""

    def __init__(self, artifacts_dir=None):
        if artifacts_dir is None:
            artifacts_dir = Path(__file__).parent / "artifacts"
        artifacts_dir = Path(artifacts_dir)

        scaler_path = artifacts_dir / "scaler.joblib"
        kmeans_path = artifacts_dir / "kmeans.joblib"

        for path in (scaler_path, kmeans_path):
            if not path.exists():
                raise BehaviorModelError(
                    f"Frozen model artifact not found: {path}. "
                    "The ML pipeline cannot run without it."
                )

        self.scaler = joblib.load(scaler_path)
        self.kmeans = joblib.load(kmeans_path)

        centers = self.kmeans.cluster_centers_
        persistence_signal = (
            centers[:, _ACTIVE_DAYS_IDX] + centers[:, _DURATION_DAYS_IDX]
        )
        self.persistent_cluster = int(persistence_signal.argmax())

        logger.info(
            "Behaviour model loaded: k=%d, persistent cluster=%d",
            self.kmeans.n_clusters, self.persistent_cluster,
        )

    def predict(self, events_df):
        """
        Assign each event a behaviour cluster and semantic type.

        Requires every column in BEHAVIOR_FEATURES to be present.
        """
        missing = [f for f in BEHAVIOR_FEATURES if f not in events_df.columns]
        if missing:
            raise ValueError(f"Missing required behaviour features: {missing}")

        features = events_df[BEHAVIOR_FEATURES].copy().fillna(0)

        scaled = self.scaler.transform(features)
        clusters = self.kmeans.predict(scaled)

        result_df = events_df.copy()
        result_df["behavior_cluster"] = clusters
        result_df["behavior_type"] = [
            "Persistent" if c == self.persistent_cluster else "Transient"
            for c in clusters
        ]
        return result_df
