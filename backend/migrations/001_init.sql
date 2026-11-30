-- GeoSentinel schema: PostGIS + TimescaleDB
--
-- Two extensions, two jobs:
--   PostGIS      spatial indexing and radius queries on event centroids
--   TimescaleDB  hypertable partitioning for the detection time series
--
-- The detections table grows by ~10k rows per night of nationwide
-- coverage, and every baseline query is "this site, last 90 days" --
-- exactly the access pattern a hypertable is built for.

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS timescaledb;

-- ---------------------------------------------------------------
-- Analysis runs
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS analysis_runs (
    run_id           TEXT PRIMARY KEY,
    bbox             DOUBLE PRECISION[] NOT NULL,
    start_date       DATE NOT NULL,
    end_date         DATE NOT NULL,
    status           TEXT NOT NULL DEFAULT 'queued',
    message          TEXT,
    error            TEXT,
    detection_count  INTEGER,
    event_count      INTEGER,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at       TIMESTAMPTZ,
    completed_at     TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_runs_created ON analysis_runs (created_at DESC);

-- ---------------------------------------------------------------
-- Raw detections  (TimescaleDB hypertable)
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS detections (
    id           BIGSERIAL,
    acq_date     TIMESTAMPTZ NOT NULL,
    latitude     DOUBLE PRECISION NOT NULL,
    longitude    DOUBLE PRECISION NOT NULL,
    geom         GEOMETRY(Point, 4326)
                 GENERATED ALWAYS AS
                 (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326))
                 STORED,
    frp          REAL,
    bright_ti4   REAL,
    bright_ti5   REAL,
    daynight     CHAR(1),
    satellite    TEXT,
    confidence   TEXT,
    firms_type   SMALLINT,
    site_id      TEXT,
    run_id       TEXT REFERENCES analysis_runs(run_id) ON DELETE SET NULL,
    PRIMARY KEY (id, acq_date)
);

SELECT create_hypertable('detections', 'acq_date',
                         chunk_time_interval => INTERVAL '7 days',
                         if_not_exists => TRUE);

CREATE INDEX IF NOT EXISTS idx_detections_geom ON detections USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_detections_site ON detections (site_id, acq_date DESC);

-- ---------------------------------------------------------------
-- Classified events
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS events (
    event_id                  TEXT PRIMARY KEY,
    run_id                    TEXT NOT NULL REFERENCES analysis_runs(run_id) ON DELETE CASCADE,
    site_id                   TEXT,
    name                      TEXT,
    -- Derived, never written: a stored generated column guarantees geom is
    -- always exactly the point described by longitude/latitude, for every
    -- writer, forever.  ST_SetSRID and ST_MakePoint are IMMUTABLE, which is
    -- what makes them legal here.
    geom                      GEOMETRY(Point, 4326)
                              GENERATED ALWAYS AS
                              (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326))
                              STORED,
    latitude                  DOUBLE PRECISION NOT NULL,
    longitude                 DOUBLE PRECISION NOT NULL,

    classification            TEXT NOT NULL,
    base_classification       TEXT,
    classification_confidence REAL,
    classification_evidence   JSONB DEFAULT '[]'::jsonb,
    subtype                   TEXT,
    subtype_confidence        REAL,
    subtype_evidence          JSONB DEFAULT '[]'::jsonb,
    is_industrial_incident    BOOLEAN DEFAULT FALSE,
    is_subpixel_flare         BOOLEAN DEFAULT FALSE,
    thermal_contrast_k        REAL,

    behavior_type             TEXT,
    behavior_cluster          SMALLINT,
    behavior_status           TEXT,
    anomaly_score             REAL,
    anomaly_method            TEXT,
    anomaly_evidence          JSONB DEFAULT '[]'::jsonb,
    deviation_basis           TEXT,
    site_deviation            REAL,
    growth_trend              TEXT,
    growth_trend_pct          REAL,
    persistence_30d           REAL,

    priority_score            REAL,
    risk_level                TEXT,
    priority_basis            TEXT,
    priority_components       JSONB DEFAULT '{}'::jsonb,
    population_nearby         INTEGER,
    population_band           TEXT,
    exposure_radius_km        REAL,
    land_cover                TEXT,

    first_detected            DATE,
    last_detected             DATE,
    active_days               INTEGER,
    duration_days             INTEGER,
    detection_count           INTEGER,
    persistence_pct           INTEGER,

    mean_frp                  REAL,
    max_frp                   REAL,
    frp_cv                    REAL,
    mean_brightness           REAL,
    max_brightness            REAL,

    spatial_diameter_km       REAL,
    centroid_drift_km         REAL,
    spread_rate_km_per_day    REAL,
    burst_neighbor_count      INTEGER,

    nearest_entity            TEXT,
    nearest_entity_label      TEXT,
    nearest_entity_km         REAL,
    osm_attributed            BOOLEAN DEFAULT FALSE,
    nearest_osm               JSONB DEFAULT '{}'::jsonb,

    created_at                TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- The spatial index that makes "fast location-based queries" true.
CREATE INDEX IF NOT EXISTS idx_events_geom     ON events USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_events_run      ON events (run_id);
CREATE INDEX IF NOT EXISTS idx_events_priority ON events (run_id, priority_score DESC);
CREATE INDEX IF NOT EXISTS idx_events_class    ON events (run_id, classification);
CREATE INDEX IF NOT EXISTS idx_events_site     ON events (site_id, last_detected DESC);

-- ---------------------------------------------------------------
-- Per-site rolling baselines
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS site_baselines (
    site_id                 TEXT PRIMARY KEY,
    geom                    GEOMETRY(Point, 4326),
    baseline_median_frp     REAL,
    baseline_scale_frp      REAL,
    baseline_active_nights  INTEGER,
    baseline_span_days      INTEGER,
    persistence_30d         REAL,
    growth_trend            TEXT,
    growth_trend_pct        REAL,
    baseline_reliable       BOOLEAN DEFAULT FALSE,
    computed_at             TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_baselines_geom ON site_baselines USING GIST (geom);

-- ---------------------------------------------------------------
-- Alert subscriptions and delivery log
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS alert_subscriptions (
    id                 BIGSERIAL PRIMARY KEY,
    label              TEXT NOT NULL,
    channel            TEXT NOT NULL,              -- whatsapp | sms
    destination        TEXT NOT NULL,
    geofence           GEOMETRY(Polygon, 4326),
    min_priority       REAL DEFAULT 7.0,
    min_behavior       TEXT DEFAULT 'Abnormal',
    classifications    TEXT[] DEFAULT ARRAY['Industrial'],
    active             BOOLEAN DEFAULT TRUE,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_subscriptions_geom ON alert_subscriptions USING GIST (geofence);

CREATE TABLE IF NOT EXISTS alert_deliveries (
    id               BIGSERIAL PRIMARY KEY,
    subscription_id  BIGINT REFERENCES alert_subscriptions(id) ON DELETE CASCADE,
    event_id         TEXT,
    site_id          TEXT,
    run_id           TEXT,
    severity         TEXT,
    status           TEXT NOT NULL,               -- sent | suppressed | failed
    suppress_reason  TEXT,
    message          TEXT,
    provider_id      TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- De-duplication reads this: "have we already paged about this site?"
CREATE INDEX IF NOT EXISTS idx_deliveries_dedup
    ON alert_deliveries (subscription_id, site_id, created_at DESC);
