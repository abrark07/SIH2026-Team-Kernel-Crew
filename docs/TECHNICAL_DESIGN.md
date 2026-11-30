# Technical Design Document

**GeoSentinel** — AI-Based Detection and Classification of Industrial Fires
and Persistent Thermal Sources Using NASA FIRMS, OSM & Satellite Data
Smart India Hackathon 2026 · Problem Statement 26162 · Disaster Management
Team Kernel Crew (141733)

---

## 1. Problem and scope

NASA FIRMS publishes thermal anomaly detections within ~3 hours of satellite
overpass, free and globally. It answers one question — **where is it hot?** —
and leaves the operational question unanswered: **what is it, and should I
care right now?**

A steel plant, a gas flare, a brick kiln, a forest fire and a stubble burn
arrive as the same record: a latitude, a longitude, a brightness temperature
and a fire radiative power. GeoSentinel performs that separation, scores how
far each source deviates from normal, ranks what deserves attention, and
attaches the reasoning to every conclusion.

### 1.1 The three-axis model

Triage requires three *independent* judgments. Every system we benchmarked
against answers at most one.

| Axis | Question | Output | Module |
|---|---|---|---|
| **Identity** | What kind of source is this? | Industrial / Natural Fire / Uncertain, plus subtype | `ML/decision.py`, `ML/subtype.py` |
| **Behaviour** | Is it acting normally *for itself*? | Normal / Elevated / Abnormal | `ML/anomaly.py`, `ML/baseline.py` |
| **Exposure** | What is at risk if it fails? | Population, infrastructure proximity | `ML/exposure.py` |

Independence is the design's load-bearing idea. A refinery flare is
*Industrial* and *Normal* every night of its life and must rank low. The same
refinery at 16× its usual radiative power is *Industrial* and *Abnormal* and
must rank first — its identity never changed, only its behaviour.

`priority = f(identity, behaviour, exposure)`, composed transparently and
reported component by component.

---

## 2. System architecture

```
┌─────────────┐   ┌──────────────┐   ┌───────────────┐   ┌──────────────┐
│ NASA FIRMS  │   │ OpenStreetMap│   │   WorldPop    │   │  ESA World-  │
│ VIIRS/MODIS │   │  industrial  │   │  1km raster   │   │    Cover     │
│   REST API  │   │   extract    │   │  (offline)    │   │  (optional)  │
└──────┬──────┘   └──────┬───────┘   └───────┬───────┘   └──────┬───────┘
       │                 │                   │                  │
       └─────────────────┴─────────┬─────────┴──────────────────┘
                                   ▼
                    ┌──────────────────────────────┐
                    │     ML pipeline (9 stages)   │
                    └──────────────┬───────────────┘
                                   ▼
            ┌──────────────────────────────────────────┐
            │  FastAPI  ·  repositories  ·  services   │
            └───┬───────────────┬──────────────┬───────┘
                ▼               ▼              ▼
     ┌────────────────┐  ┌────────────┐  ┌──────────────┐
     │ PostGIS +      │  │ Alert      │  │  Behavioural │
     │ TimescaleDB    │  │ engine     │  │  reports PDF │
     └────────────────┘  │ (Twilio)   │  └──────────────┘
                         └────────────┘
                                   ▼
                    ┌──────────────────────────────┐
                    │ React · MapLibre · Chart.js  │
                    └──────────────────────────────┘
```

### 2.1 Pipeline stages

| # | Stage | Module | Responsibility |
|---|---|---|---|
| 1 | Preprocessing | `preprocessing.py` | Nighttime filter, cross-sensor column normalisation, type coercion |
| 2 | Event formation | `event_formation.py` | Daily complete-linkage clustering + 3-day temporal union-find |
| 3 | Feature engineering | `feature_engineering.py` | 11 frozen behaviour features + spread dynamics |
| 4 | OSM context | `context.py` | Nearest industrial entity per class, 8 entity types |
| 5 | Burst context | `context.py` | Co-located contemporaneous sibling count |
| 6 | Exposure | `exposure.py` | Population within radius, land cover |
| 7 | Behaviour model | `model.py` | **Frozen** RobustScaler + KMeans(k=2) |
| 8 | Anomaly + baselines | `anomaly.py`, `baseline.py` | Isolation Forest; site-relative upgrade |
| 9 | Decision + subtype + scoring | `decision.py`, `subtype.py`, `scoring.py` | Three-class, subtype, priority |

### 2.2 Frozen vs extension

`config.py` is split explicitly. The **FROZEN** block is the V11 methodology
validated in the research notebooks — the persisted `scaler.joblib` and
`kmeans.joblib` were fitted on exactly the 11 columns in `BEHAVIOR_FEATURES`,
in that order. The **EXTENSION** block is the innovation layer.

Every event carries `base_prediction` (the untouched V11 answer) alongside
`final_prediction`, and `ENABLE_THREE_CLASS = False` reverts to pure V11
behaviour. The validated baseline is never silently overwritten.

---

## 3. Key algorithms

### 3.1 Event formation

**Daily spatial clustering** uses complete linkage at 0.375 km. Complete
linkage is deliberate: it caps the *maximum* pairwise distance inside a
cluster, so a line of detections cannot chain into one blob the way
single-linkage or DBSCAN would.

**Temporal linking** joins daily object centroids within 0.375 km and 3 days
by union-find, producing stable `event_id`s across weeks.

**Scalability.** A naive implementation builds one dense `N×N` haversine
matrix per night — roughly 800 MB for one India-wide night. We first
partition each day into **connected components of the radius graph** and
solve complete linkage inside each component only.

This is **lossless, not approximate**. Every pair inside a complete-linkage
cluster is by definition within the threshold, so such a pair is always an
edge in the radius graph; a cluster can therefore never span two components.
Output is identical to the dense solve at a fraction of the memory, and
`test_component_partitioning_is_lossless` asserts byte-identical partitions
against brute force.

### 3.2 Three-class decision

V11's weakness: *every* persistent event became Industrial, so a multi-week
forest fire or seasonal agricultural burning belt was mislabelled industrial
— precisely the confusion PS 26162 asks us to resolve.

The refinement adds a physical discriminator:

| | Industrial source | Natural fire front |
|---|---|---|
| Position | static | migrates |
| Footprint | compact | grows |
| Radiative power | steady | volatile |
| Siblings | isolated or recurrent | dense contemporaneous cluster |

A natural-fire call additionally requires no industrial OSM entity within
10 km, so a flare stack inside a refinery is never mistaken for a wildfire.

Thresholds are **calibrated against the FIRMS `type` reference**, not
asserted — see the Validation & Findings Report.

### 3.3 Burst context

Event formation uses a deliberately tight 0.375 km link radius, so a fire
front moving faster than that is shattered into many short-lived sibling
events rather than one tracked front. `burst_neighbor_count` recovers the
lost signal by counting co-located, contemporaneous siblings: a burn front
sits in a dense cluster, a factory stands alone.

### 3.4 Anomaly strength

Isolation Forest over nine behavioural features, converted to a 0–100
percentile rank. Below 20 events it falls back to a median/MAD z-score
composite. Two guard rails keep the alert channel usable:

- Events with fewer than 3 detections across fewer than 2 nights are
  **capped** — behaviour cannot be called abnormal when barely observed.
- Short events that are **thermally extreme** (≥ p90 radiative power) are
  **exempt** from that cap. A two-night refinery fire is the thing this
  system exists to catch, not noise to suppress.

### 3.5 Site-relative baselines

Batch-relative scoring answers "unusual compared with tonight's batch". A
steel plant is permanently in the top percentile of any national batch, so
batch scoring flags it every night — which is how an alert channel becomes
noise.

`baseline.py` snaps each event to a stable 0.01° **site cell**, computes
rolling median/MAD FRP, 30-day persistence and growth trend over a 90-day
window, and upgrades the anomaly score to a **site-relative** deviation where
history is sufficient (≥5 active nights spanning ≥14 days). `deviation_basis`
always reports which tier was used — the system never hides that it is
reasoning from a thin baseline.

### 3.6 Subtype

A decision table over two orthogonal inputs — OSM entity class and thermal
behaviour — refined by Indian seasonality.

| Subtype | Signature |
|---|---|
| Gas Flare | compact, near-continuous, low FRP volatility |
| Thermal Power | OSM `power`, near-continuous |
| Steel & Metal | OSM factory/works, peak brightness ≥ 325 K |
| Cement & Kiln | OSM factory/works, below that threshold |
| Brick Kiln | OSM `brick`/kiln, dry-season firing (Nov–Jun) |
| Mining & Quarry | OSM `mine`, pit-scale footprint |
| Agricultural Burning | burst cluster, Oct–Nov or Apr–May, short duration |
| Wildfire | migrating centroid, Feb–Jun, longer duration |

Subtype is strictly **subordinate**: it refines the primary class and can
never override it. A Natural Fire can never receive an industrial subtype, as
asserted by `test_subtype_never_overrides_classification`.

### 3.7 Priority scoring

Six normalised components, weighted and scaled 0–10, with the per-component
breakdown attached to every event.

| Component | Weight | Source |
|---|---|---|
| Classification | 0.18 | Industrial > Natural Fire > Uncertain |
| Persistence | 0.16 | activity frequency × observed lifetime |
| Thermal | 0.18 | log-FRP percentile within batch |
| Anomaly | 0.20 | site- or batch-relative deviation |
| Proximity | 0.10 | distance to nearest mapped facility |
| **Population** | **0.18** | WorldPop count within 5 km, log-scaled |

When no population grid is installed the remaining weights are
**renormalised** rather than scoring population zero, which would penalise
every event identically and distort the ranking. `priority_basis` records
which weighting applied.

---

## 4. Data layer

### 4.1 Schema

| Table | Purpose | Notable |
|---|---|---|
| `analysis_runs` | Run metadata and status | |
| `detections` | Raw FIRMS rows | **TimescaleDB hypertable**, 7-day chunks |
| `events` | Classified events | **PostGIS** `GEOMETRY(Point,4326)` + GiST |
| `site_baselines` | Rolling per-site statistics | |
| `alert_subscriptions` | Geofence, thresholds, channel | PostGIS polygon |
| `alert_deliveries` | Every decision, sent or suppressed | De-duplication index |

Detections grow by ~10k rows per nationwide night and every baseline query is
"this site, last 90 days" — exactly the access pattern a hypertable serves.
Spatial filtering (`ST_DWithin`, `ST_MakeEnvelope`) runs in PostGIS rather
than Python, which is what makes "fast location-based queries" true.

### 4.2 Repository abstraction

`repositories/` exposes five methods behind which either an in-memory store
or the SQL implementation sits, selected by `STORAGE_BACKEND`. No service or
route code changes between them. This boundary existed before the database
did, and the swap required no changes above it.

### 4.3 Offline grids

Population and land cover are preprocessed **once, offline** into compact
NumPy arrays (`scripts/build_population_grid.py`). The API therefore carries
no GDAL/rasterio dependency and performs no I/O per event — a 2.1 MB array is
memory-mapped and sampled with vector arithmetic.

---

## 5. API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/health` | Service + dependency readiness |
| POST | `/api/v1/analysis/run` | Start a run; returns 202 immediately |
| GET | `/api/v1/analysis/runs` | Recent runs |
| GET | `/api/v1/analysis/runs/{id}` | Poll status |
| GET | `/api/v1/events` | GeoJSON FeatureCollection, filterable |
| GET | `/api/v1/events/{id}` | Full detail + evidence chains |
| GET | `/api/v1/dashboard/summary` | Aggregate statistics |
| GET/POST | `/api/v1/alerts/subscriptions` | Manage subscriptions |
| POST | `/api/v1/alerts/evaluate/{run_id}` | Evaluate and dispatch |
| GET | `/api/v1/alerts/deliveries` | Delivery audit log |
| GET | `/api/v1/reports/behavioural` | PDF report |

The ML pipeline is CPU-bound pandas/scikit-learn work, dispatched with
`asyncio.to_thread`. Measured: `POST /analysis/run` accepts in **37 ms** and
`/health` answers in **1 ms** while a pipeline runs.

The GeoJSON `properties` block deliberately carries the full display payload
so the dashboard renders map, watchlist and filters from one request.

---

## 6. Alerting

De-duplication is the product. A detector that pages every night gets muted.

- **Site-level keys**, not per-run event ids — the same refinery across ten
  runs pages once.
- **Cool-down window** per site and subscription.
- **Escalation breaks the cool-down** — Elevated → Abnormal is new
  information.
- **Every decision is audited**, including every suppression and its reason,
  so "why was I not paged?" is answerable.

Messages carry the evidence chain: an alert that only says "anomaly detected"
forces the recipient to open a laptop, defeating the purpose.

---

## 7. Frontend

React 18 + Vite, MapLibre GL via MapTiler, Chart.js, Tailwind v4.

Two orthogonal visual axes, deliberately never conflated:
**classification** (what the source is) and **behaviour status** (how it is
acting). An earlier iteration used "Anomaly" for both, collapsing two
independent dimensions into one.

All three views read from one shared hook, so live and demo data render
through identical code paths. Live responses legitimately contain nulls, so
every display path passes through null-safe formatters — an unguarded
`population.toLocaleString()` is what used to white-screen the dashboard, and
a regression test now guards it.

---

## 8. Deployment

`docker compose up --build` brings up TimescaleDB-HA (PostGIS + TimescaleDB
in one server), the FastAPI backend and an nginx-served frontend build. The
backend image runs as a non-root user and carries a health check.

CI runs on every push: backend pytest **against a real timescaledb-ha service
container**, the FIRMS validation script, frontend lint, Vitest and build.

---

## 9. Security and data handling

- `FIRMS_MAP_KEY` is loaded via pydantic-settings with `repr=False`, and
  httpx request logging is suppressed because FIRMS embeds the key in the URL
  path.
- A global exception handler returns generic 500s; tracebacks never reach
  clients.
- Input validation on bbox bounds, date ordering and a hard
  `MAX_ANALYSIS_DAYS` ceiling.
- All data sources are open: NASA FIRMS (public domain), OpenStreetMap
  (ODbL), WorldPop (CC BY 4.0). No personal data is processed.

---

## 10. Testing

| Suite | Count | Covers |
|---|---|---|
| ML pipeline | 24 | Frozen contract, lossless partitioning proof, three-class behaviour, anomaly caps, calibrated rules |
| API | 23 | Full `analysis → events → dashboard` chain, filters, guard rails, failure handling |
| SQL repositories | 3 | Persistence, filtering, aggregation against live PostgreSQL |
| Alerts & reports | 13 | Gating, de-duplication, escalation, audit, PDF generation |
| Frontend | 16 | Adapter contract, null-heavy live data, demo fallback, evidence rendering |
| **Total** | **79** | |

Plus a 40-check live-server audit against real uvicorn, which TestClient
would mask because it runs background tasks synchronously.

---

## 11. Known limitations

Stated here so they are stated by us.

1. **Recall is intentionally low** (19.1%) — conservative by design for an
   alerting product; the remainder routes to Uncertain.
2. **Sub-pixel flare detection does not work on the 375 m I-band product** —
   demonstrated, not assumed. Retained as a diagnostic only.
3. **Sparse OSM extract** (1,981 points nationally) bounds attribution.
4. **Subtype accuracy is unmeasured** — no labelled ground truth exists.
5. **Single-month validation** — seasonal thresholds are provisional.
6. **Land cover is optional and not installed by default.**
7. **Global coverage is not claimed** — thresholds and vocabulary are
   India-specific.
