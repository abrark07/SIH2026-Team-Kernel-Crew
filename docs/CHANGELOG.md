# Changelog

Progress log for GeoSentinel. Every entry that changes a capability also
updates the Status column of the corresponding row in
[`ALIGNMENT.md`](./ALIGNMENT.md), in the same pull request.

Format: newest first. Tags — **Fixed** · **Added** · **Changed** ·
**Removed** · **Docs**.

---

## 2026-11-30 — Phase 0: language correctness and documentation integrity

First phase of the post-ground-truth build. Scope deliberately small: make the
project's central claim say exactly what its evidence supports, and make both
properties enforceable rather than remembered.

**Fixed** — Four places claimed or implied a legal status the data cannot
establish, calling an unmapped thermal source "unregistered": the ML evidence
chain (`ML/decision.py`), the facility detail page, `IDEATION.md` (×2) and
`VALIDATION.md`. All now say "unmapped", with the reason attached. See ADR-014.

**Fixed** — The confusion matrix in `VALIDATION.md` §2.4, labelled "(final)",
was the **pre-split** matrix from before the identity-vs-incident decision. It
implied precision 74.52% and recall 18.74% while the document's own headline
claimed 72.73% and 19.12%. Corrected to the live figures (200 / 358 / 488;
75 / 932 / 2,785; 275 / 1,290 / 3,273). See ADR-015.

**Added** — `tests/test_language_discipline.py`: scans the 63 production source
files in `backend/app/` and `frontend/src/` and fails the build on
`unregistered`, `illegal`, `unlicensed` or `unauthorised`, with a `lang-ok`
escape hatch. Test files are out of scope — the guard caught its own sibling
`ui.test.jsx`, which names the word in order to assert its absence. Verified to
fail on an injected violation in `decision.py`. Backend suite: 73 → 140
collected, 137 passed, 3 skipped.

**Added** — `tests/test_docs_consistency.py`: recomputes precision, recall and
F1 from the published confusion matrix and asserts agreement with the published
headline, row/column sums, and the prose Uncertain count. Verified to fail on
the restored stale matrix.

**Added** — `ui.test.jsx` renders an event with no OSM match and asserts both
that the bounded wording is present and that the rendered DOM contains none of
the forbidden words.

**Fixed** — `frontend/package-lock.json` was missing `chart.js` and
`react-chartjs-2` entirely while still carrying the Recharts and redux
dependency trees, so `npm ci` failed outright: *"Missing: chart.js@4.6.2 from
lock file"*. Any clean reproducible install of the frontend was broken. CI
stayed green only because the workflow used `npm install`, which reconciles a
divergent lockfile silently. Regenerated: 544 → 509 packages, chart.js
present, Recharts gone, and all 12 Windows-only optional packages preserved —
the concern that had deferred this fix did not materialise. See ADR-016.

**Changed** — CI frontend job now runs `npm ci` instead of `npm install`, so a
lockfile that disagrees with `package.json` fails the build rather than being
quietly repaired. Closes the TODO the workflow itself carried.

**Docs** — `docs/BUILD_LOG.md` opened as the running record of findings and
decisions for this build.

---

## 2026-10-13 (evening) — Prototype completion and live verification

Deployment deliberately deferred. This cycle made the prototype genuinely
*demonstrable* and verified every screen by driving the real UI in a browser
against the real backend.

### Added

- **Offline sample mode** (`services/sample_data_service.py`). The full
  pipeline runs on the bundled 13,609-detection VIIRS extract with **no FIRMS
  key and no network**, reproducing the validated results exactly. A
  prototype that needs a live key and conference wifi is not demonstrable.
- **Automatic alert dispatch on run completion.** Previously alerts only
  fired from a manual endpoint; a notification system that needs a human to
  press "evaluate" is not a notification system.
- **Per-run alert budget.** A nationwide sweep qualified **85 alerts in one
  run** — indistinguishable from spam. Highest-priority events now spend a
  configurable budget first; the rest are suppressed with a stated reason.
- **Analysis controls** — source, region preset and date range, defaulting so
  the first half of the bundled month becomes the site baseline.
- **Alerts page** — subscriptions with geofence and thresholds, plus the full
  delivery log with suppression reasoning.
- **Real per-night observations** (`nightly`) carried to the detail chart.
- **Site baselines in sample mode**, so growth trend, 30-day persistence and
  site-relative deviation are demonstrable without a database.
- **Keyless fallback basemap.** The map used to refuse to render without a
  MapTiler key, breaking the most visible part of the product on a fresh
  clone. It now renders a self-contained schematic style and says so.
- `docs/DEMO_WALKTHROUGH.md` and `docs/screenshots/` — the running prototype,
  captured from a real browser session.

### Fixed — found by running the real thing

- **Read-only array crash.** `apply_site_context` wrote into a NumPy view
  that pandas returns read-only when the dtype already matches, failing every
  nationwide run with baselines. Small fixtures never caught it because
  `astype` happened to copy; a 6,431-detection run did. Regression test added.
- **Silent type bug in baselines.** `compute_site_baselines` never coerced
  numerics, so CSV-string history concatenated instead of summing
  (`'0.791.41.29'`). Now coerced at the boundary.
- **MapLibre worker never shipped.** `optimizeDeps.exclude: ["maplibre-gl"]`
  — a dev-server workaround inherited from the original repo — suppressed
  emission of MapLibre's module worker in production builds. Markers kept
  working, so the failure was invisible, but MapLibre parses every GeoJSON
  source in that worker: **the density heatmap rendered blank** with only a
  console warning. A Vite plugin now emits the worker beside its chunk.
  Console errors went from 6 to **0**.
- **Saturated heatmap.** A fixed 60 px radius floods an entire country at
  national zoom. Radius, intensity and opacity are now interpolated over zoom.
- **Unreadable marker density.** 4,893 markers at once; capped to the top 300
  by priority, with the cap stated. Watchlist capped to 50, rankings paginated.
- **Order-dependent tests.** Alert cool-down state lives in the delivery log,
  so one test's alerts suppressed the next test's. `AlertRuntime.reset()`
  added and used in both suites.

### Verified

Full stack driven in a real browser: cold start, run panel, live run
(6,431 detections → 2,708 events in ~17 s), event selection, heatmap,
rankings, detail and alerts. **Zero console errors.** 70 backend tests,
16 frontend tests, 42 live-server audit checks.

---

## 2026-10-13 (later) — Prototype completion against the frozen deck

The pitch deck is fixed and cannot be edited, so every claim it makes was
closed **in code**. Backend `0.2.0 → 0.3.0`.

### Added — closing deck claims

- **Multi-class subtype** (`ML/subtype.py`). Seven industrial and two natural
  subtypes from a decision table over OSM entity class, thermal behaviour and
  Indian seasonality. Strictly subordinate to the primary class.
- **Population exposure** (`ML/exposure.py`). WorldPop 1 km UN-adjusted India
  aggregated offline to a 2.1 MB grid; sixth priority component at weight
  0.18. A 2° georeferencing bug in the preprocessing was found and fixed
  before shipping; the grid now validates against known city populations.
- **Site-relative baselines** (`ML/baseline.py`). Rolling 90-day median/MAD
  per site, 30-day persistence, growth trend. Anomaly scoring is upgraded
  from batch-relative to site-relative where history suffices, and always
  reports which tier was used.
- **PostGIS + TimescaleDB** (`migrations/`, `app/db/`). Events in PostGIS with
  GiST indexing and SQL-side spatial filtering; detections in a TimescaleDB
  hypertable. Swapping the backend required **zero** service or route changes.
- **Docker deployment**. `docker-compose.yml` with timescaledb-ha, non-root
  backend image, nginx-served frontend.
- **Alert engine** (`services/alert_service.py`). Twilio WhatsApp/SMS with
  site-level de-duplication, cool-down, escalation-breaks-cooldown, and a
  complete audit of every decision including suppressions.
- **Behavioural reports** (`services/report_service.py`). Filing-quality PDF
  with priority ranking and per-event evidence chains.
- **Registration status** surfaced as Mapped facility / Unmapped.
- **Validation harness** (`scripts/validate_against_firms_type.py`).

### Changed — on evidence

- **Industrial classification rebuilt.** Swept against the FIRMS `type`
  reference over 4,838 labelled events. Recurrence (≥3 nights, not bursting,
  not spreading) replaced OSM proximity as the gate.
  **Precision 48.57% → 72.73%, F1 18.44% → 30.28%, false positives 126 → 67.**
- **OSM demoted** from classification gate to attribution/confidence signal
  after measuring 29.5% precision against a 21.6% base rate.
- **Source identity separated from incident.** The deck's two-night Vadodara
  scenario falls below the recurrence bar, so `is_industrial_incident` was
  added rather than weakening a calibrated threshold. Cost: −1.79 pts
  precision, accepted and documented.
- **Steel/cement threshold recalibrated** 345 K → 325 K after measuring that
  345 K sat at the 99.4th percentile and selected one event.
- **Chart.js replaces Recharts** to match the deck's declared stack. Bundle
  658 KB → 474 KB.

### Rejected — by measurement

- **Sub-pixel flare detection via TI4−TI5 contrast.** Tested against the
  FIRMS reference and **refuted**: lift < 1 at every threshold, falling
  monotonically. VIIRS Nightfire needs 750 m M-band radiances; the 375 m
  I-band feed has only two thermal bands. Retained as a diagnostic and
  excluded from classification, enforced by a regression test. Promoting it
  would have misclassified 122 vegetation fires.

### Docs

- `docs/TECHNICAL_DESIGN.md`, `docs/VALIDATION.md`, `docs/DECISION_LOG.md`,
  `docs/DATA_SOURCES.md`, plus five rendered PDFs in `docs/pdf/`.

### Tests

79 automated tests (60 backend + 3 SQL integration + 16 frontend) plus a
40-check live-server audit. CI now runs against a real timescaledb-ha service
container and executes the FIRMS validation on every push.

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
