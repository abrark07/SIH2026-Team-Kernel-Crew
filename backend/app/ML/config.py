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
    "classification": 0.18,   # what we think it is
    "persistence": 0.16,      # how continuously it burns
    "thermal": 0.18,          # how hot / energetic it is
    "anomaly": 0.20,          # how far from normal behaviour
    "proximity": 0.10,        # how tightly it binds to known infrastructure
    "population": 0.18,       # how many people are exposed
}

# When no population grid is installed the population component is
# unavailable. Rather than scoring it zero -- which would silently
# penalise every event equally and distort the ranking -- the remaining
# weights are renormalised and the UI reports that exposure is missing.
PRIORITY_WEIGHTS_NO_POPULATION = {
    "classification": 0.22,
    "persistence": 0.20,
    "thermal": 0.22,
    "anomaly": 0.24,
    "proximity": 0.12,
}

CLASS_PRIORITY_WEIGHT = {
    "Industrial": 1.00,
    "Natural Fire": 0.80,
    "Uncertain": 0.55,
}

RISK_HIGH_THRESHOLD = 7.0
RISK_MEDIUM_THRESHOLD = 5.0


# ===============================================================
# SUBTYPE CLASSIFICATION  (deck slide 6: "multi-class subtype")
# ===============================================================

# Subtype is strictly SUBORDINATE to the three-class decision: it
# refines "Industrial" into what kind of industry, and "Natural Fire"
# into what kind of burn. It never overrides the primary class.

SUBTYPE_INDUSTRIAL = [
    "Gas Flare",
    "Thermal Power",
    "Steel & Metal",
    "Cement & Kiln",
    "Brick Kiln",
    "Mining & Quarry",
    "Industrial (Other)",
]
SUBTYPE_NATURAL = ["Agricultural Burning", "Wildfire", "Natural Fire (Other)"]
SUBTYPE_UNKNOWN = "Unclassified"

# --- Sub-pixel flare detection (deck slide 6) -------------------
# A gas flare is far smaller than a 375 m VIIRS pixel, yet it is
# detectable, because a very hot sub-pixel source raises the 4 um band
# (bright_ti4) much more than the 11 um band (bright_ti5). Planck's law
# makes short-wavelength radiance far more sensitive to temperature, so
# the TI4-TI5 "thermal contrast" is a direct proxy for sub-pixel source
# temperature. This is the physical principle behind VIIRS Nightfire.
#
#   flare      : TI4 ~ 360 K, TI5 ~ 300 K  -> contrast ~ 60 K
#   biomass fire: TI4 ~ 330 K, TI5 ~ 295 K -> contrast ~ 35 K
#
# A high contrast on a spatially compact, persistent source is therefore
# strong evidence of a sub-pixel industrial flare rather than a spread
# surface fire.
SUBPIXEL_CONTRAST_K = 45.0          # minimum TI4-TI5 separation
SUBPIXEL_MAX_DIAMETER_KM = 1.0      # must be spatially compact
SUBPIXEL_MIN_ACTIVITY = 0.30        # and recur, not a one-off

# --- Flare signature --------------------------------------------
FLARE_MIN_ACTIVITY_FREQUENCY = 0.60   # burns most nights
FLARE_MAX_FRP_CV = 0.60               # steadily, not erratically
FLARE_MAX_DIAMETER_KM = 1.0           # from a single stack

# --- Steel vs cement separation ---------------------------------
# Both are recurrent OSM factory/works sites. Steel and metal melting
# runs hotter at the sensor than a cement rotary kiln.
#
# CALIBRATED, not assumed: across 165 OSM-attributed industrial events in
# the January 2024 reference data, max_bright_ti4 percentiles were
#   p50 305.5 K | p75 310.0 K | p90 322.7 K | p95 329.1 K | p99 333.4 K
# An initial 345 K threshold (taken from literature on open-hearth
# furnaces) sat at the 99.4th percentile and selected a single event.
# 325 K sits just above p90, separating the hottest decile.
#
# HONESTY NOTE: there is no labelled steel-vs-cement ground truth for
# India, so this split is reported at MODERATE confidence at best and is
# the weakest link in the subtype chain. See docs/VALIDATION.md.
STEEL_MIN_BRIGHTNESS_K = 325.0

# --- Mining / quarry --------------------------------------------
MINING_MIN_DIAMETER_KM = 1.0          # pit-scale footprint

# --- Indian seasonality (month numbers, 1-12) -------------------
# Brick kilns are fired in the dry season and shut for the monsoon.
BRICK_KILN_SEASON = {11, 12, 1, 2, 3, 4, 5, 6}
# Paddy residue (Oct-Nov) and wheat residue (Apr-May) burning windows.
AGRI_BURN_SEASON = {10, 11, 4, 5}
# Indian forest fire season.
WILDFIRE_SEASON = {2, 3, 4, 5, 6}

# Confidence awarded by evidence strength.
SUBTYPE_CONFIDENCE_STRONG = 0.80   # OSM entity match + matching signature
SUBTYPE_CONFIDENCE_MODERATE = 0.62  # signature only, or OSM only
SUBTYPE_CONFIDENCE_WEAK = 0.45      # fallback bucket


# ===============================================================
# SITE BASELINES  (deck 2.11 growth trend, 2.14 "past patterns",
#                  slide 6 "persistence tracking, 30-day rolling")
# ===============================================================

# A "site" is a stable spatial cell, so the same facility observed on
# different nights and in different analysis runs resolves to the same
# identity. 0.01 degrees is ~1.1 km at Indian latitudes -- larger than
# the 375 m pixel and the geolocation jitter, smaller than the spacing
# between distinct facilities.
SITE_GRID_DEGREES = 0.01

# Rolling windows.
BASELINE_WINDOW_DAYS = 90      # how much history defines "normal"
PERSISTENCE_WINDOW_DAYS = 30   # the deck's 30-day rolling persistence
TREND_WINDOW_DAYS = 30         # recent half of the growth-trend comparison

# A site needs this much history before its own baseline is trusted;
# below it, anomaly falls back to the batch-relative score.
BASELINE_MIN_ACTIVE_NIGHTS = 5
BASELINE_MIN_SPAN_DAYS = 14

# Growth trend classification, as a fraction change in mean nightly FRP
# between the earlier and the most recent TREND_WINDOW_DAYS.
TREND_RISING_THRESHOLD = 0.25      # +25% or more
TREND_DECLINING_THRESHOLD = -0.25  # -25% or less

# Site-relative deviation: robust z-score (median/MAD) of the current
# event's peak FRP against the site's own history, mapped to 0-100.
SITE_DEVIATION_Z_SATURATION = 6.0  # z >= this maps to 100


# ===============================================================
# EXPOSURE LAYER  (deck 2.10 population nearby, 2.4 land cover)
# ===============================================================

# Radius within which people are considered exposed to a thermal event.
# 5 km is the scale at which an industrial incident's immediate effects
# (thermal radiation, smoke plume, evacuation zone) are felt.
EXPOSURE_RADIUS_KM = 5.0

# Population is heavy-tailed: a refinery beside Mumbai and one beside a
# district town differ by three orders of magnitude. The priority
# component therefore uses log scaling, saturating at this many people
# so that a single megacity event does not flatten every other score.
POPULATION_SATURATION = 500_000

# Exposure bands used for display and alert thresholds.
POPULATION_BANDS = [
    (0,        "negligible"),
    (1_000,    "low"),
    (10_000,   "moderate"),
    (100_000,  "high"),
    (500_000,  "severe"),
]


# ===============================================================
# EVIDENCE-CALIBRATED DECISION PARAMETERS
# ===============================================================
# These values are not asserted -- they were selected by sweeping
# candidate rules against NASA FIRMS' own `type` field over 13,609 real
# VIIRS detections (January 2024, India). See docs/VALIDATION.md and
# scripts/validate_against_firms_type.py for the full experiment.

# Minimum nights of recurrence before a source is called Industrial.
# Sweep result (precision / recall / F1 against FIRMS static sources):
#   >=3 nights  74.5% / 18.7% / 30.0%   <- selected
#   >=4 nights  81.3% / 14.2% / 24.1%
#   >=5 nights  85.4% / 10.6% / 18.9%
# Three nights maximises F1 while holding precision near 75%; an alerting
# system is punished far harder by false positives than by misses.
RECURRENCE_MIN_NIGHTS = 3

# Ambient background warmth. Industrial sites sit on built-up, thermally
# retentive surfaces; vegetation fires sit in cooler rural backgrounds.
# Measured as the strongest INDEPENDENT discriminator in the reference
# data (rank-biserial effect size -0.46 on bright_ti5, and a 1.7x
# precision lift even among short events where the persistence signal is
# unavailable). Used to raise confidence, never as a gate on its own --
# alone it yields only ~33% precision.
AMBIENT_WARM_TI5_K = 287.0

# --- Sub-pixel flare detection: VALIDATED NEGATIVE RESULT -------
# The TI4-TI5 thermal contrast hypothesis (the principle behind VIIRS
# Nightfire) was tested against the FIRMS type field and REFUTED for the
# 375 m I-band product: vegetation fires show HIGHER contrast than static
# sources at every threshold (lift 0.27x at 45 K).
#
# Cause: VIIRS Nightfire performs sub-pixel temperature retrieval from
# 750 m M-band radiances (M7-M13). The 375 m I-band feed that FIRMS
# publishes carries only two thermal bands, which is insufficient for
# that inversion.
#
# The flag is therefore retained as a DIAGNOSTIC -- it marks compact,
# high-contrast, recurring sources that are worth an analyst's eye -- but
# it is deliberately NOT used as evidence for the Industrial class.
# Promoting it would have misclassified 122 vegetation fires.
SUBPIXEL_IS_DIAGNOSTIC_ONLY = True


# --- Industrial incident detection ------------------------------
# A source's IDENTITY and an EVENT at that source are different
# questions. "Industrial" as a classification requires recurrence. But a
# short, thermally extreme event beside a mapped facility -- the IOC
# Vadodara refinery fire in our deck burned for two nights -- is an
# industrial INCIDENT, and suppressing it to preserve classifier
# precision would defeat the system's headline purpose.
#
# Measured trade-off against the FIRMS reference set:
#   adds n=12 events at 33% precision (2.1x the 15.7% short-event base)
#   overall industrial precision 74.5% -> 72.7%  (-1.8 points)
#   overall recall               18.7% -> 19.1%  (+0.4 points)
# Accepted deliberately: a missed refinery fire costs more than a
# false positive an analyst dismisses in one click.
INCIDENT_FRP_PERCENTILE = 90       # of the analysed batch
INCIDENT_MAX_NIGHTS = 2            # short by nature
