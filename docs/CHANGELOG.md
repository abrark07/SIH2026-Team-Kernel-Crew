# Changelog

Progress log for GeoSentinel. Every entry that changes a capability also
updates the Status column of the corresponding row in
[`ALIGNMENT.md`](./ALIGNMENT.md), in the same pull request.

Format: newest first. Tags — **Fixed** · **Added** · **Changed** ·
**Removed** · **Docs**.

---

## 2026-10-13 — Pipeline audit and remediation

Full end-to-end audit of backend, API layer, orchestration and UI, with every
finding fixed and covered by a test. Backend `0.1.0 → 0.2.0`.

### Fixed — critical

- **ML output never reached the API.** `AnalysisService` wrote results into one
  `EventRepository` instance while the events router read from a different,
  permanently empty one, so `GET /events` returned an empty collection
  regardless of what the pipeline produced — and the dashboard silently fell
  back to mock data. All wiring now flows through singleton factories in
  `app/core/dependencies.py`.
  *Regression test:* `test_api.py::test_events_endpoint_serves_real_pipeline_output`.
- **`requirements.txt` was corrupt.** UTF-16 fragments (`n u m p y`) from a
  PowerShell redirect made `pip install -r` fail on a clean machine, and
  scikit-learn / scipy / joblib existed only inside the corrupt block. Rewritten
  as clean ASCII.
- **`npm install` failed on every non-Windows machine.** The Windows-only
  binary `lightningcss-win32-x64-msvc` was pinned in `dependencies`, blocking
  CI and any teammate on macOS or Linux. Moved to `optionalDependencies`.
  *Action required:* run `npm install` on Windows to regenerate the lockfile.
- **`POST /analysis/run` blocked the event loop.** Documented as returning
  immediately and declaring `202`, it actually awaited the full pipeline.
  Now dispatched via `BackgroundTasks` + `asyncio.to_thread`.
  *Verified:* 37 ms to accept; `/health` answering in 1 ms mid-run.
- **Nationwide analysis was not feasible.** Daily clustering built one dense
  `N×N` haversine matrix (~800 MB for one India-wide night). Replaced with
  connected-component partitioning — **lossless, not approximate**.
  *Proof:* `test_component_partitioning_is_lossless` asserts byte-identical
  output against the brute-force dense solve.
- **The dashboard crashed on live data.** `population.toLocaleString()` was
  unguarded while the API adapter set `population: null`, so the first real
  response would white-screen the page. All display paths now go through
  null-safe formatters in `src/data/format.js`.
- **scikit-learn was unpinned.** Artifacts were pickled with 1.3.2 while
  `>=1.3.0` admitted 1.7.2, raising `InconsistentVersionWarning` — a frozen
  model that is not reproducible is not frozen. Pinned `>=1.3.2,<1.4`.

### Added — capability

- **Isolation Forest anomaly layer** (`ML/anomaly.py`). Previously claimed in
  the deck but entirely absent. Percentile-ranked 0–100 with a robust
  median/MAD fallback below 20 events, emitting `behavior_status`
  (Normal / Elevated / Abnormal) and human-readable evidence.
  - Low-observation events are **capped** — behaviour cannot be called abnormal
    when barely observed.
  - Thermally extreme short events are **exempt** from that cap. Without this,
    the deck's flagship IOC Vadodara scenario — a two-night fire — would have
    been suppressed as noise.
- **Three-class decision** (`ML/decision.py`). V11 labelled *every* persistent
  event Industrial, so a multi-week forest fire or seasonal agricultural
  burning belt was mislabelled — precisely the confusion PS 26162 asks us to
  resolve. Added physical discriminators: centroid drift, spread rate,
  footprint growth, FRP volatility, with an OSM veto so a flare stack inside a
  refinery is never called a wildfire. The frozen V11 answer is preserved as
  `base_prediction` for audit, and the whole layer is reversible via
  `ENABLE_THREE_CLASS`.
- **Burst context** (`ML/context.py`). Event formation's tight 0.375 km link
  radius shatters a fire front moving faster than that into many sibling
  events. `burst_neighbor_count` recovers the lost signal by counting
  co-located, contemporaneous siblings — a burn front sits in a dense cluster,
  a factory stands alone.
- **Transparent priority scoring** (`ML/scoring.py`). Replaces hard-coded
  `confidence: 95` / `priorityScore: 75` with a five-component weighted
  composite, shipping its own per-component breakdown.
- **Evidence chains** on every event — classification, anomaly and priority.
- **Cross-sensor normalisation** — MODIS `brightness` / `bright_t31` are
  renamed to the VIIRS vocabulary, so a source switch no longer crashes the
  pipeline.
- **Operational guard rails** — `MAX_ANALYSIS_DAYS` ceiling, bbox validation,
  `503` when `FIRMS_MAP_KEY` is absent, readiness reporting on `/health`.
- **56 automated tests + CI.** 40 backend (pytest), 16 frontend (Vitest +
  Testing Library), plus a 40-check live-server audit script. GitHub Actions
  workflow runs lint, tests and build on every push — making the deck's
  "GitHub Actions" claim real.

### Changed

- **Class taxonomy is now canonical:** `Industrial / Natural Fire / Uncertain`.
  The deck previously used two conflicting sets, and the UI reused the word
  "Anomaly" for both a *source type* and a *behaviour level* — two orthogonal
  axes collapsed into one. They are now permanently separate.
  *Deck edits required:* [`ALIGNMENT.md` §5](./ALIGNMENT.md#5-slide-by-slide-edit-list).
- **Persistence scoring reshaped.** `activity_frequency` is 1.0 for a
  single-night event, which ranked the most transient possible event as
  maximally persistent. Now scaled by observed lifetime.
- **Persistent cluster derived, not hard-coded.** The model reads which
  K-Means cluster is Persistent from the fitted centroids rather than assuming
  index 1, and asserts it matches the frozen V11 semantics.
- **All three views read from one shared data layer** (`useGeoSentinel`).
  ListView and FacilityDetail previously imported the mock array directly and
  could never show live results.
- **Demo data is labelled as demo data** on every view, and the dashboard
  distinguishes "no analysis yet" from "analysed, found nothing".
- `datetime.utcnow()` → timezone-aware; repositories made thread-safe.

### Removed

- `backend/test_backend_ml.py` — superseded by `backend/tests/`.
- `frontend/src/data/hotspots.js` — superseded by `demoHotspots.js`, which
  matches the live API shape exactly so both render through one code path.

### Docs

- Root `README.md`, rewritten `backend/README.md`, `frontend/README.md`,
  `backend/app/ML/README.md`.
- `docs/IDEATION.md`, `docs/ALIGNMENT.md`, `docs/ROADMAP.md`, this file.
- Both `.env.example` files completed — `FIRMS_MAP_KEY` was previously
  undocumented despite being required.

### Known gaps carried forward

Tracked in [`ROADMAP.md`](./ROADMAP.md): population raster (P1), PostGIS +
TimescaleDB + Docker (P2), multi-class subtype (P3), site-relative historical
baselines (P4), WhatsApp/SMS alerting (P5), threshold validation against
labelled data (P6).

---

## Earlier

| Date | Commit | Summary |
|---|---|---|
| 2026-09 | `7ccbaa6` | Integrate frozen ML pipeline with backend |
| 2026-09 | `c71577e` | Add frontend: React dashboard with map, watchlist, facility detail |
| 2026-09 | `d310d78` | Backend scaffolding |
