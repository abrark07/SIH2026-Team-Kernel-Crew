# GeoSentinel Roadmap

> Phased by **dependency order and effort**, not by calendar — no fixed
> deadline is set. Each phase is independently demoable and closes specific
> rows in [`ALIGNMENT.md`](./ALIGNMENT.md).
>
> Effort: **S** ≈ 1–2 days · **M** ≈ 3–5 days · **L** ≈ 1–2 weeks (one person).

## Dependency graph

```
P0 Deck alignment ──────────────────────────────────┐
                                                     │
P1 Exposure axis (population) ──────────┐            │
                                         │            │
P2 Persistence + deployment ──┬── P4 Historical baselines ── P5 Alerts
                              │          │
                              └── P3 Multi-class subtype
                                         │
                                    P6 Validation & reports
```

`P0` and `P1` have no dependencies and can run in parallel with everything.
`P4` genuinely requires `P2` (baselines need durable time-series storage).
`P5` requires `P2` (alert de-duplication needs state) and is far more precise
after `P4`.

---

## P0 — Deck alignment · **S** · no code

**Goal:** the deck and the prototype say exactly the same thing *today*.

Apply every **[now]** edit in [`ALIGNMENT.md` §5](./ALIGNMENT.md#5-slide-by-slide-edit-list).
The three that matter most:

1. **Slide 6: the multi-class subtype row.** It is marked ✓ against every
   competitor and is not built. Change to ◐ *(in progress)* or remove it. This
   is the most exposed claim in the deck.
2. **Slide 3: re-capture the dashboard screenshot** with the corrected
   `Industrial / Natural Fire / Uncertain` legend.
3. **Slide 3: mark PostGIS / TimescaleDB / Twilio / Docker / Render as
   *Planned***, or move them to a "Deployment roadmap" strip.

Then **promote the ten unclaimed capabilities** in [`ALIGNMENT.md` §4](./ALIGNMENT.md#4-built-but-not-claimed--promote-these-into-the-deck).
The evidence-chain row in particular is a column we win outright.

**Done when:** every deck claim maps to a ✅ row, or is visibly labelled
*Planned* with a phase number.

---

## P1 — Exposure axis: population at risk · **M**

**Closes:** 2.10 (population ranking), 2.12 (registration status), the
screenshot's "12,400 people nearby".
**Depends on:** nothing.

**Why first.** It is the most visible promise in the deck — the screenshot
states a population figure — and it completes the third axis of the ideation
model. Today `population_nearby` is `null` by design; this makes it real.

**Approach.** Avoid a runtime raster dependency entirely:

1. Download **GHS-POP 2025** (or WorldPop India) at 100 m / 1 km.
2. Offline preprocessing script (`backend/scripts/build_population_grid.py`)
   clips to the India bounding box and aggregates to a regular ~1 km grid,
   saved as a compressed `.npz` (origin, cell size, `uint32` counts).
   Expect roughly 10–30 MB — committable, or fetched by a setup script.
3. Runtime sampling in `ML/exposure.py`: a vectorised window-sum over a
   configurable impact radius (default 5 km). Pure NumPy — no `rasterio`,
   no network, no API key, fully offline and reproducible.
4. Add `population` as the **sixth** component in `PRIORITY_WEIGHTS`, and
   rebalance (suggested: classification 0.18, persistence 0.16, thermal 0.18,
   anomaly 0.20, proximity 0.10, **population 0.18**).
5. Surface `osm_attributed` in the UI as **"Registration status: Mapped
   facility / Unmapped"** — this closes 2.12 almost for free.

**Acceptance:** an event near Jamnagar returns a plausible non-null population;
the priority breakdown shows six components; `null` is still returned (not
zero) for anything outside grid coverage; UI renders both cases.

**Risk.** Licensing — GHS-POP is CC BY 4.0 and WorldPop CC BY 4.0; attribute in
the README and on the dashboard footer.

---

## P2 — Persistence and deployment · **L**

**Closes:** 2.6 (PostGIS), 2.15 (Docker), 3.6 (TimescaleDB), 3.8, 3.15, 3.17,
methodology steps 02 and 05.
**Depends on:** nothing. **Blocks:** P4, P5.

**Why now.** Everything downstream needs durable state. Historical baselines
cannot exist without a time-series store, and an alert engine cannot
de-duplicate without one. It is also the phase that produces a **live URL a
judge can open**, which is worth more than any slide.

**Approach.**

1. **Schema** (`backend/migrations/`):
   - `detections` — TimescaleDB hypertable on `acq_datetime`, raw FIRMS rows
   - `events` — PostGIS `GEOMETRY(Point, 4326)` centroid + GiST index, plus
     every classification / anomaly / priority field
   - `analysis_runs` — run metadata and status
   - `site_baselines` — reserved for P4
2. **Swap the repositories only.** `repositories/event_repository.py` and
   `analysis_repository.py` already isolate all data access behind five
   methods; no service or route code changes. Keep the in-memory
   implementation behind a `STORAGE_BACKEND` setting so tests stay fast.
3. **Move spatial queries into PostGIS** — `ST_DWithin` for radius filters,
   GiST for bbox. This is what makes the deck's "fast location queries" true.
4. **`docker-compose.yml`** — `timescale/timescaledb-ha` (ships PostGIS),
   backend, frontend. One `docker compose up` for the whole stack.
5. **Deploy to Render** — managed Postgres + two services; wire the live URL
   into the deck and the README.

**Acceptance:** events survive a backend restart; `/events?bbox=` filters in
PostGIS rather than Python; `docker compose up` yields a working stack from a
clean clone; a public URL responds.

**Risk.** TimescaleDB + PostGIS in one image — use `timescaledb-ha`, which
bundles both. Render's free Postgres has no TimescaleDB extension; budget for
the paid tier or use a managed Timescale Cloud free instance.

---

## P3 — Multi-class subtype · **M**

**Closes:** slide 6's boldest row; 2.4 and 3.13 (WorldCover) in part.
**Depends on:** P2 preferred (not strictly required).

**Why it is cheaper than it looks.** We already compute the two hardest
inputs — the **OSM industrial entity class** of the nearest facility, and a
full **thermal/temporal signature** per event. Subtype is largely a decision
table over data already in hand.

| Subtype | Signature |
|---|---|
| **Gas flare** | OSM `power`/oil, very high FRP, tiny footprint, `activity_frequency` ≈ 1, **low** `frp_cv` |
| **Steel / metal** | OSM `factory`/`works`, persistent, high `max_bright_ti4`, moderate footprint |
| **Cement** | OSM `factory`/`works`, persistent, moderate FRP, low volatility |
| **Brick kiln** | OSM `entity_brick` or `man_made=kiln`, persistent, **seasonal** (Oct–Jun in India) |
| **Mining / quarry** | OSM `entity_mine`, intermittent, large footprint |
| **Thermal power** | OSM `entity_power`, near-continuous |
| **Agricultural burning** | Natural Fire + high `burst_neighbor_count` + seasonal + cropland land cover |
| **Wildfire** | Natural Fire + migrating centroid + forest/shrub land cover |

**Approach.**
1. `ML/subtype.py` — rule-based decision table emitting `subtype` +
   `subtype_confidence` + evidence, **subordinate to** the existing
   three-class result (subtype never overrides classification).
2. Add **ESA WorldCover 10 m** land-cover sampling, preprocessed to a compact
   grid exactly as in P1. This is what cleanly separates agricultural burning
   from wildfire, and closes "India-specific land cover tuning".
3. Add seasonality features (month-of-year, India brick-kiln season flag).
4. UI: subtype as a secondary chip on the marker popup and a list column.

**Acceptance:** every Industrial event carries a subtype or an explicit
`Unclassified subtype`; the agri-vs-wildfire split is demonstrable on a Punjab
stubble-burning window; slide 6's row can honestly return to ✓.

**Risk.** No labelled subtype ground truth. Mitigate by reporting
`subtype_confidence` and never letting subtype override the primary class.

---

## P4 — Historical baselines · **L**

**Closes:** 2.11 (growth trend), 2.14 (compares with **past patterns**), slide
6's "persistence tracking (30-day rolling)", methodology step 01 (archive).
**Depends on:** **P2** (hard).

**Why it matters.** This is the honest gap in the deck's strongest claim.
Anomaly strength today is *batch-relative* — "unusual compared with everything
else analysed tonight". The deck promises *site-relative* — "unusual compared
with **this site's** own history". Those are different products.

**Approach.**
1. Ingest the FIRMS **science-quality archive** (`VIIRS_SNPP_SP`) for a 12–24
   month backfill over India; store in the `detections` hypertable.
2. Nightly job computes per-site rolling baselines into `site_baselines`:
   median and MAD of FRP, typical event duration, detection frequency,
   seasonal profile.
3. Upgrade `ML/anomaly.py` to a **two-tier** score:
   `site_deviation` (vs own baseline, preferred) falling back to
   `batch_deviation` (current behaviour) for sites with no history. Report
   which tier was used — never hide it.
4. Derive `growth_trend` (rising / stable / declining) from the baseline
   series. The UI already has the trend column and the chart component.
5. The FacilityDetail chart becomes **real** instead of demo-only.

**Acceptance:** a known refinery shows a stable baseline and a near-zero site
deviation on a normal night; an injected synthetic surge produces a high site
deviation; the evidence text reads *"4.2× this site's own 90-day median"*.

**Risk.** Archive volume. Scope the backfill to industrial-corridor bounding
boxes first, not all of India.

---

## P5 — Alert engine · **M**

**Closes:** 2.13, 3.7 (Twilio), methodology steps 05 and 06.
**Depends on:** **P2** (hard — de-duplication needs state), **P4** (strongly
recommended for precision).

**Approach.**
1. `services/alert_service.py` — evaluates completed runs against subscription
   rules (geofence, minimum severity, subtype filter).
2. **De-duplication and hysteresis** are the whole game: one alert per event
   per escalation, a cool-down window, and an explicit resolve notification.
   An alert engine without this is a pager that nobody keeps enabled.
3. Twilio WhatsApp/SMS delivery with a templated message carrying the
   **evidence chain** — the alert should explain itself in one screen.
4. `subscriptions` table, admin UI for geofence + threshold.
5. Delivery log so every alert is auditable.

**Acceptance:** a synthetic Abnormal high-risk event triggers exactly one
message containing facility, classification, deviation and evidence; a repeat
run does not re-alert; a resolve fires when behaviour normalises.

**Risk.** Twilio WhatsApp needs a verified sender and template approval — start
that process early; fall back to SMS for the demo.

---

## P6 — Validation, reports and hardening · **L**

**Closes:** slide 6 "behavioural reports"; the open scientific gap.
**Depends on:** P3, P4.

1. **Threshold validation — the highest-value scientific work remaining.**
   The three-class spread thresholds are currently derived from physical
   reasoning, not fitted to labelled data. Validate against the **VIIRS
   Nightfire (VNF) flare catalogue** (usable ground truth for the industrial
   class) and a curated set of known Indian forest-fire events. Report
   precision/recall per class and publish the confusion matrix in the deck.
   *This is the question a technically sharp judge will ask.*
2. **Behavioural reports** — scheduled PDF per facility/region: trend,
   deviation history, evidence. Closes delivery step 06.
3. **Hardening** — rate limiting, API keys, structured logging, an NTRO-facing
   audit trail.

---

## Progress flow

How a phase is actually executed, so documentation never drifts from code:

1. **Branch** `phase/pN-short-name`.
2. **Build**, with tests. CI must stay green — backend pytest, frontend lint +
   Vitest + build.
3. **In the same PR**, update:
   - the Status column of every affected row in [`ALIGNMENT.md`](./ALIGNMENT.md)
   - a dated entry in [`CHANGELOG.md`](./CHANGELOG.md)
4. **Close the phase** by applying that phase's deck edits from
   [`ALIGNMENT.md` §5](./ALIGNMENT.md#5-slide-by-slide-edit-list) and
   re-capturing the screenshot if the UI changed.
5. **Re-run the alignment review** — the scorecard in §6 should move.

> **The invariant:** at any moment, someone can open the deck, open the
> prototype, and find no claim in one that is absent from the other. Anything
> not yet built is visibly labelled *Planned* with a phase number.

## Suggested ordering if effort is constrained

| If you have | Do |
|---|---|
| A few days | **P0** only. Costs nothing, removes every exposed claim. |
| ~1 week | **P0 + P1.** Closes the most visible screenshot promise and completes the ideation model's third axis. |
| ~3 weeks | **P0 + P1 + P2.** Adds durable storage and a live URL judges can open. |
| ~6 weeks | Add **P3**. Slide 6's boldest row becomes honest. |
| Longer | **P4 → P5 → P6**, in that order. P4 is what makes the alerts in P5 worth receiving. |
