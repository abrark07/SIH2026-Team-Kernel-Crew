"""
V11 event formation: daily spatial objects -> temporally linked events.

Two stages:

1. **Daily spatial clustering** with complete linkage at
   SPATIAL_RADIUS_KM.  Complete linkage is deliberate: it caps the
   *maximum* pairwise distance inside a cluster, so a line of detections
   cannot chain into one giant blob the way single-linkage/DBSCAN would.

2. **Temporal linking** of daily object centroids via BallTree + union
   find, merging objects within SPATIAL_RADIUS_KM and TEMPORAL_GAP_DAYS.

Scalability note
----------------
A naive implementation builds one dense N x N haversine matrix per day,
which is ~800 MB for a single India-wide night.  Stage 1 therefore first
partitions each day into connected components of the radius graph and
solves complete linkage inside each component only.

This is **lossless**: every pair inside a complete-linkage cluster is by
definition within the threshold, so such a pair is always an edge in the
radius graph -- a cluster can never span two components.  Output is
identical to the dense solve, at a fraction of the memory.
"""

import logging

import numpy as np
import pandas as pd
from sklearn.cluster import AgglomerativeClustering
from sklearn.neighbors import BallTree

from .config import (
    EARTH_RADIUS_KM,
    MAX_COMPONENT_SIZE,
    SPATIAL_RADIUS_KM,
    TEMPORAL_GAP_DAYS,
    TEMPORAL_LINK_RADIUS_KM,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------
# Union-Find
# ---------------------------------------------------------------


class _UnionFind:
    """Union-find with path halving and union by size."""

    def __init__(self, n):
        self.parent = np.arange(n)
        self.size = np.ones(n, dtype=np.int64)

    def find(self, x):
        parent = self.parent
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.size[ra] < self.size[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        self.size[ra] += self.size[rb]

    def labels(self):
        return np.array([self.find(i) for i in range(len(self.parent))])


# ---------------------------------------------------------------
# Stage 1 -- daily spatial objects
# ---------------------------------------------------------------


def _connected_components(coords_rad, radius_km):
    """
    Label connected components of the radius-neighbourhood graph.

    Returns an integer label per point.  Used to partition a day's
    detections before the dense complete-linkage solve.
    """
    n = len(coords_rad)
    if n <= 1:
        return np.zeros(n, dtype=np.int64)

    tree = BallTree(coords_rad, metric="haversine")
    neighbourhoods = tree.query_radius(coords_rad, r=radius_km / EARTH_RADIUS_KM)

    uf = _UnionFind(n)
    for i, neighbours in enumerate(neighbourhoods):
        for j in neighbours:
            if j > i:
                uf.union(i, int(j))
    return uf.labels()


def _haversine_matrix(coords_rad):
    """Dense pairwise haversine distance matrix in km."""
    lat = coords_rad[:, 0][:, None]
    lon = coords_rad[:, 1][:, None]
    dlat = lat - lat.T
    dlon = lon - lon.T
    a = np.sin(dlat / 2) ** 2 + np.cos(lat) * np.cos(lat.T) * np.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def create_complete_linkage_objects(df, radius_km):
    """
    Create spatial objects independently for each acquisition day using
    complete linkage, partitioned by connected component for scalability.
    """
    object_records = []
    object_id = 0

    for date, day_data in df.groupby("acq_date", sort=True):
        day_indices = day_data.index.to_numpy()
        coords_rad = np.radians(day_data[["latitude", "longitude"]].values)

        if len(day_indices) == 1:
            object_records.append(
                {
                    "daily_object_id": object_id,
                    "acq_date": date,
                    "detection_count": 1,
                    "detection_indices": day_indices.tolist(),
                }
            )
            object_id += 1
            continue

        component_labels = _connected_components(coords_rad, radius_km)

        # Iterate components in a deterministic order (by first member).
        order = {}
        for position, label in enumerate(component_labels):
            order.setdefault(label, position)

        for label in sorted(order, key=lambda key: order[key]):
            member_mask = component_labels == label
            member_indices = day_indices[member_mask]

            if len(member_indices) == 1:
                object_records.append(
                    {
                        "daily_object_id": object_id,
                        "acq_date": date,
                        "detection_count": 1,
                        "detection_indices": member_indices.tolist(),
                    }
                )
                object_id += 1
                continue

            if len(member_indices) > MAX_COMPONENT_SIZE:
                logger.warning(
                    "Day %s: spatial component of %d detections exceeds "
                    "MAX_COMPONENT_SIZE (%d); dense solve may be slow.",
                    date, len(member_indices), MAX_COMPONENT_SIZE,
                )

            distance_matrix_km = _haversine_matrix(coords_rad[member_mask])

            model = AgglomerativeClustering(
                n_clusters=None,
                distance_threshold=radius_km,
                metric="precomputed",
                linkage="complete",
            )
            labels = model.fit_predict(distance_matrix_km)

            for cluster_label in np.unique(labels):
                detection_indices = member_indices[labels == cluster_label]
                object_records.append(
                    {
                        "daily_object_id": object_id,
                        "acq_date": date,
                        "detection_count": len(detection_indices),
                        "detection_indices": detection_indices.tolist(),
                    }
                )
                object_id += 1

    return pd.DataFrame(object_records)


# ---------------------------------------------------------------
# Stage 2 -- temporal linking
# ---------------------------------------------------------------


def temporal_link_complete_linkage(
    detections, daily_objects, spatial_radius_km, temporal_gap_days
):
    """
    Link daily spatial objects temporally by centroid proximity using
    union-find.  Vectorised: one batched BallTree query and numpy date
    arithmetic instead of a per-object Python loop.
    """
    objects = daily_objects.copy()
    objects["acq_date"] = pd.to_datetime(objects["acq_date"])

    lat_values = detections["latitude"].to_numpy()
    lon_values = detections["longitude"].to_numpy()
    position_of = pd.Series(
        np.arange(len(detections)), index=detections.index
    )

    centroid_lat = np.empty(len(objects))
    centroid_lon = np.empty(len(objects))
    for row_position, indices in enumerate(objects["detection_indices"]):
        positions = position_of.loc[indices].to_numpy()
        centroid_lat[row_position] = lat_values[positions].mean()
        centroid_lon[row_position] = lon_values[positions].mean()

    objects["centroid_lat"] = centroid_lat
    objects["centroid_lon"] = centroid_lon

    coords = np.radians(objects[["centroid_lat", "centroid_lon"]].values)
    tree = BallTree(coords, metric="haversine")
    neighbourhoods = tree.query_radius(coords, r=spatial_radius_km / EARTH_RADIUS_KM)

    day_numbers = objects["acq_date"].values.astype("datetime64[D]").astype(np.int64)

    uf = _UnionFind(len(objects))
    for i, neighbours in enumerate(neighbourhoods):
        neighbours = neighbours[neighbours > i]
        if len(neighbours) == 0:
            continue
        gaps = np.abs(day_numbers[neighbours] - day_numbers[i])
        for j in neighbours[gaps <= temporal_gap_days]:
            uf.union(i, int(j))

    roots = uf.labels()

    # Re-map arbitrary root ids to dense, deterministic event ids.
    root_to_event = {}
    event_ids = []
    for root in roots:
        if root not in root_to_event:
            root_to_event[root] = len(root_to_event)
        event_ids.append(root_to_event[root])

    objects["event_id"] = event_ids
    return objects


def form_events(detections):
    """Complete V11 event formation: detections -> thermal events."""
    daily_objects = create_complete_linkage_objects(detections, SPATIAL_RADIUS_KM)
    if len(daily_objects) == 0:
        return daily_objects

    logger.info(
        "Event formation: %d detections -> %d daily objects",
        len(detections), len(daily_objects),
    )

    events_df = temporal_link_complete_linkage(
        detections, daily_objects, TEMPORAL_LINK_RADIUS_KM, TEMPORAL_GAP_DAYS
    )

    logger.info(
        "Event formation: %d daily objects -> %d events",
        len(daily_objects), events_df["event_id"].nunique(),
    )
    return events_df
