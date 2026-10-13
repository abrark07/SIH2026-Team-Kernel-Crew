# GeoSentinel ML Pipeline

Classifies VIIRS/MODIS nighttime thermal detections into **Industrial**,
**Natural Fire** and **Uncertain** events, scores how far each is deviating
from normal behaviour, and ranks them by operational priority.

## Pipeline

```
detections
  1. preprocessing       night filter, cross-sensor column normalisation
  2. event formation     daily complete-linkage + 3-day temporal union-find
  3. feature engineering frozen 11 behaviour features + spread dynamics
  4. OSM context         nearest industrial entity, per entity class
  5. burst context       co-located contemporaneous sibling events
  6. behaviour model     FROZEN RobustScaler + KMeans(k=2)
  7. anomaly strength    Isolation Forest (or robust z-score fallback)
  8. domain decision     three-class + confidence + evidence
  9. priority scoring    transparent weighted composite, 0-10
```

## What is frozen vs what is an extension

`config.py` is split into a **FROZEN** block and an **EXTENSION** block.

**Frozen** (steps 1-3, 6) is the V11 methodology validated in the research
notebooks. The persisted `artifacts/scaler.joblib` and `artifacts/kmeans.joblib`
were fitted on exactly the 11 columns in `BEHAVIOR_FEATURES`, in that order.
Changing that list invalidates the artifacts.

**Extension** (steps 5, 7-9) is the innovation layer. Every event carries
`base_prediction` — the untouched V11 answer — alongside `final_prediction`,
so the two can be compared and audited. Set `ENABLE_THREE_CLASS = False` to
ship pure V11 behaviour.

## Key design decisions

### Scalability: lossless component partitioning
A naive daily complete-linkage solve builds one dense `N x N` haversine matrix.
For a single India-wide night that is roughly 800 MB. Stage 2 instead partitions
each day into connected components of the `SPATIAL_RADIUS_KM` neighbourhood
graph and solves inside each component only.

This is **lossless, not an approximation**: every pair inside a complete-linkage
cluster is by definition within the threshold, so such a pair is always an edge
in the radius graph — a cluster can never span two components. `tests/` asserts
byte-identical output against the dense solve.

### Three-class decision
V11's weakness is that *every* persistent event becomes Industrial, so a
multi-week forest fire or a seasonal agricultural burning belt is labelled
industrial — precisely the confusion PS 26162 asks us to resolve. The
refinement adds a physical discriminator:

| | Industrial source | Natural fire front |
|---|---|---|
| Position | static | migrates |
| Footprint | compact | grows |
| Radiative power | steady | volatile |
| Siblings | isolated / recurrent | dense contemporaneous cluster |

A natural-fire call additionally requires no industrial OSM entity within
`NATURAL_FIRE_OSM_VETO_KM`, so a flare stack inside a refinery is never
mistaken for a wildfire.

### Burst context
Event formation uses a deliberately tight 0.375 km link radius, so a front
moving faster than that is shattered into many short-lived sibling events
rather than one tracked front. `burst_neighbor_count` recovers the lost
signal by counting co-located, contemporaneous siblings: a burn front sits in
a dense cluster, a factory stands alone.

### Anomaly strength
Isolation Forest over the batch, converted to a 0-100 percentile rank. Below
`ANOMALY_MIN_SAMPLES` events it falls back to a median/MAD z-score composite.

Two guard rails stop the alert channel from becoming noise:
- Events with fewer than 3 detections across fewer than 2 nights are **capped**
  — you cannot call a behaviour abnormal when you have barely observed it.
- Short events that are **thermally extreme** (>= 90th percentile radiative
  power) are **exempt** from that cap — a two-night refinery fire is the thing
  this system exists to catch, not noise to suppress.

### Priority scoring
Five normalised components weighted per `PRIORITY_WEIGHTS`, scaled 0-10, with
the per-component breakdown attached to every event so an analyst can see *why*
something ranks first. Note that `activity_frequency` alone is 1.0 for a
single-night event, so persistence is scaled by observed lifetime.

**Documented gap:** the problem statement calls for population-at-risk
weighting. That needs a gridded population raster (WorldPop / GHS-POP) which is
not in this repo, so `population_nearby` is emitted as `None` rather than
invented. Add it as a sixth component in `scoring.py` when the raster lands.

## Installation

```bash
pip install -r ../../requirements.txt
```

## Usage

```python
from app.ML.pipeline import MLPipeline

pipeline = MLPipeline()                       # loads frozen artifacts
events = pipeline.predict(
    viirs_data="detections.csv",              # path or DataFrame
    osm_data="../data/osm_points.csv",        # optional
)
```

## Inputs

**Detections** — `acq_date`, `latitude`, `longitude`, `daynight`, `frp`,
`bright_ti4`, `bright_ti5`. MODIS `brightness` / `bright_t31` are auto-renamed.
A missing required column raises `PreprocessingError` with an actionable
message rather than a `KeyError` deep in feature engineering.

**OSM** — `latitude`, `longitude`, `industrial`, `landuse`, `power`,
`man_made`, `building`. If absent, contextual evidence is disabled and the
pipeline degrades gracefully to thermal/temporal reasoning only; transient
events then fall through to `Uncertain`.

## Outputs

One row per event. Beyond the V11 fields:

| Column | Meaning |
|---|---|
| `base_prediction` | untouched V11 answer |
| `final_prediction` | Industrial / Natural Fire / Uncertain |
| `classification_confidence` | 0-1 |
| `classification_evidence` | list of human-readable reasons |
| `anomaly_score` | 0-100 deviation strength |
| `behavior_status` | Normal / Elevated / Abnormal |
| `anomaly_evidence` | list of human-readable reasons |
| `priority_score` | 0-10 |
| `risk_level` | high / medium / low |
| `priority_components` | per-component breakdown |
| `nearest_entity`, `nearest_entity_km` | closest mapped industrial entity |
| `burst_neighbor_count` | co-located contemporaneous siblings |
| `centroid_drift_km`, `spread_rate_km_per_day`, `frp_cv` | spread dynamics |
