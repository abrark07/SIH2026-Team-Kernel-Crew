"""
Frozen configuration for the GeoSentinel ML pipeline.

Everything in the "FROZEN" block was validated in the V11 / Validation
notebooks and must NOT be changed -- the persisted scaler and K-Means
artifacts in ``artifacts/`` depend on it.

Everything in the "EXTENSION" block is the innovation layer added on top
of V11 (three-class decision, anomaly strength, priority scoring).  These
are additive: ``base_prediction`` always preserves the original V11 answer
so the two can be compared and audited side by side.
"""

# ===============================================================
# FROZEN -- do not modify (artifacts depend on these)
# ===============================================================

# Number of behaviour clusters
N_CLUSTERS = 2
RANDOM_STATE = 42

# OSM geographic threshold for industrial evidence
OSM_EVIDENCE_RADIUS_KM = 5.0

# V11 event formation parameters
EARTH_RADIUS_KM = 6371.0088
SPATIAL_RADIUS_KM = 0.375
TEMPORAL_GAP_DAYS = 3

# Radius used when linking daily objects ACROSS days.  V11 reused
# SPATIAL_RADIUS_KM, so the default preserves V11 output exactly.
# Raising it (e.g. 0.75 = two VIIRS pixels) tolerates more geolocation
# jitter and keeps slowly migrating fronts inside one event, at the cost
# of possible chaining in dense industrial zones.  Tune deliberately.
TEMPORAL_LINK_RADIUS_KM = SPATIAL_RADIUS_KM

# Frozen behaviour features -- the exact 11 columns, in the exact order,
# that the persisted RobustScaler + KMeans were fitted on.
BEHAVIOR_FEATURES = [
    "mean_frp",
    "max_frp",
    "mean_bright_ti4",
    "max_bright_ti4",
    "mean_bright_ti5",
    "max_bright_ti5",
    "active_days",
    "duration_days",
    "activity_frequency",
    "detections_per_active_day",
    "spatial_diameter_km",
]

# OSM entity definitions
OSM_ENTITIES = [
    "industrial_zone",
    "factory",
    "works",
    "mine",
    "brick",
    "depot",
    "power",
    "other_industry",
]


# ===============================================================
# EXTENSION -- innovation layer (safe to tune)
# ===============================================================

# --- Cross-sensor column normalisation --------------------------
# FIRMS returns different column names per satellite product.  The
# pipeline speaks VIIRS; MODIS columns are renamed on ingest so a
# source switch does not crash the pipeline.
COLUMN_ALIASES = {
    "brightness": "bright_ti4",   # MODIS band 21/22 brightness temp
    "bright_t31": "bright_ti5",   # MODIS band 31 brightness temp
}

# --- Scalability -------------------------------------------------
# Daily clustering partitions detections into connected components of
# the SPATIAL_RADIUS_KM neighbourhood graph before running the dense
# complete-linkage solve.  This is LOSSLESS (a complete-linkage cluster
# can never span two components, since every intra-cluster pair is
# <= the threshold) but turns one O(N^2) matrix into many small ones.
# Components above this size still solve, with a warning.
MAX_COMPONENT_SIZE = 6000

# --- Three-class decision ---------------------------------------
# Set False to fall back to pure V11 behaviour (Industrial / Uncertain).
ENABLE_THREE_CLASS = True

# A wider radius used only to *veto* a natural-fire call: if any
# industrial entity sits within this distance we will not call the
# event a wildfire.
NATURAL_FIRE_OSM_VETO_KM = 10.0

# Spreading-fire signature thresholds.  Wildfires move and grow;
# industrial sources are spatially static and compact.
SPREAD_MIN_DIAMETER_KM = 2.0        # footprint large enough to be a front
SPREAD_MIN_CENTROID_DRIFT_KM = 1.0  # centre of mass physically migrates
SPREAD_MIN_RATE_KM_PER_DAY = 0.5    # migration is fast
SPREAD_MIN_FRP_CV = 0.60            # highly volatile radiative power

# Static/compact signature -- supports an industrial call without OSM.
STATIC_MAX_DIAMETER_KM = 1.5
STATIC_MAX_CENTROID_DRIFT_KM = 0.5

# --- Burst context (fragmented-front detection) -----------------
# A spreading fire moves faster than TEMPORAL_LINK_RADIUS_KM, so event
# formation shatters it into many short-lived sibling events rather than
# one tracked front.  Measuring how many co-located, contemporaneous
# siblings an event has recovers that signal: a burn front sits in a
# dense cluster of siblings, a factory stands alone.
BURST_RADIUS_KM = 5.0
BURST_WINDOW_DAYS = 3
BURST_MIN_NEIGHBORS = 4

# --- Anomaly strength -------------------------------------------
# Isolation Forest needs a reasonable sample to be meaningful; below
# this many events we fall back to a robust z-score composite.
ANOMALY_MIN_SAMPLES = 20
ANOMALY_CONTAMINATION = "auto"

ANOMALY_FEATURES = [
    "max_frp",
    "mean_frp",
    "max_bright_ti4",
    "active_days",
    "duration_days",
    "activity_frequency",
    "detections_per_active_day",
    "spatial_diameter_km",
    "frp_cv",
]

# anomaly_score (0-100) -> behaviour status
ANOMALY_ELEVATED_THRESHOLD = 55
ANOMALY_ABNORMAL_THRESHOLD = 78

# An event seen once, on one night, carries almost no behavioural
# information -- calling it "Abnormal" would be noise, and an alerting
# system that cries wolf gets switched off.  Such events are capped.
ANOMALY_MIN_DETECTIONS = 3
ANOMALY_MIN_ACTIVE_DAYS = 2
ANOMALY_TRIVIAL_CAP = 40.0

# ...but a short event that is thermally extreme is NOT uninformative --
# it is exactly the industrial accident this system exists to catch (the
# IOC Vadodara refinery fire burned for two nights).  Events at or above
# this percentile of batch radiative power are exempt from the cap.
ANOMALY_SEVERITY_EXEMPT_PERCENTILE = 90

# --- Priority: persistence shaping ------------------------------
# activity_frequency alone is 1.0 for a single-night event (1 active day
# / 1 duration day), which would rank the most transient possible event
# as maximally persistent.  Scale it by observed lifetime instead.
PERSISTENCE_SATURATION_DAYS = 30

# --- Priority scoring -------------------------------------------
# Weights sum to 1.0; the final score is scaled to 0-10.
PRIORITY_WEIGHTS = {
    "classification": 0.22,   # what we think it is
    "persistence": 0.20,      # how continuously it burns
    "thermal": 0.22,          # how hot / energetic it is
    "anomaly": 0.24,          # how far from normal behaviour
    "proximity": 0.12,        # how tightly it binds to known infrastructure
}

CLASS_PRIORITY_WEIGHT = {
    "Industrial": 1.00,
    "Natural Fire": 0.80,
    "Uncertain": 0.55,
}

RISK_HIGH_THRESHOLD = 7.0
RISK_MEDIUM_THRESHOLD = 5.0
