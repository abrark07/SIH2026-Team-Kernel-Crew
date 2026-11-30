# Engineering Decision Log

**GeoSentinel** · SIH 2026 · PS 26162 · Team Kernel Crew (141733)

Architecture Decision Records. Each entry states the decision, what forced
it, what was rejected, and — where one exists — the measurement that settled
it. Decisions that were *reversed by evidence* are kept, not deleted.

---

## ADR-001 — Preserve the frozen V11 model and run the extension beside it

**Status** Accepted

**Context.** The V11 methodology (complete-linkage event formation, 11
behaviour features, RobustScaler + KMeans k=2) was validated in the research
notebooks and persisted as joblib artifacts. The extension layer needed to
change classification behaviour substantially.

**Decision.** Freeze V11 and run the refinement alongside it. Every event
carries `base_prediction` (V11's untouched answer) and `final_prediction`.
`ENABLE_THREE_CLASS = False` reverts entirely. `config.py` is physically
split into FROZEN and EXTENSION blocks.

**Rejected.** Replacing the V11 rule outright — it would have discarded the
only validated component and made regressions undetectable.

**Consequence.** On real data, 26.8% of events are reclassified relative to
V11, and that divergence is visible and auditable rather than silent.

---

## ADR-002 — Separate classification from behaviour as independent axes

**Status** Accepted

**Context.** The initial UI used the word "Anomaly" for both a *source type*
and a *deviation level*. The two are independent: a refinery is Industrial
whether it is behaving normally or not.

**Decision.** Two permanently distinct fields, in the API contract and the UI
legend. Classification: Industrial / Natural Fire / Uncertain. Behaviour:
Normal / Elevated / Abnormal.

**Consequence.** Required renaming the UI classes and is the reason the
priority score can express "known facility behaving abnormally" — the
system's most valuable output.

---

## ADR-003 — Lossless component partitioning, never an approximation

**Status** Accepted

**Context.** Daily complete-linkage clustering built one dense `N×N` haversine
matrix — roughly 800 MB for a single India-wide night, making nationwide
analysis infeasible.

**Decision.** Partition each day into connected components of the radius
graph and solve complete linkage within each component.

**Why it is exact.** Every pair inside a complete-linkage cluster is within
the threshold, so such a pair is always an edge in the radius graph; a
cluster can never span two components.

**Rejected.** Sampling, grid approximation, or switching to DBSCAN — all
would have traded correctness for speed in a system informing safety
decisions.

**Verification.** `test_component_partitioning_is_lossless` asserts
byte-identical partitions against brute force. Measured: 13,609 detections →
4,893 events in 13.6 s.

---

## ADR-004 — Recurrence, not OSM proximity, gates the Industrial class

**Status** Accepted · **supersedes an assumption in the project deck**

**Context.** The inherited rule called an event Industrial if it was
persistent *or* within 5 km of a mapped OSM industrial entity.

**Measurement.** Swept against the FIRMS `type` reference over 4,838 labelled
events:

| Rule | Precision | Recall | F1 |
|---|---|---|---|
| Inherited rule | 48.57% | 11.38% | 18.44% |
| `active_days ≥ 3` | 79.96% | 34.32% | 48.03% |
| OSM within 5 km (alone) | 29.45% | 4.59% | 7.94% |

OSM proximity scored 29.5% precision against a **21.6% base rate** — barely
better than chance. In densely built India a 5 km radius catches many
vegetation fires, and the committed extract holds only 1,981 points
nationally.

**Decision.** Industrial requires behavioural qualification — recurrence ≥ 3
nights, not bursting, not spreading. OSM supplies **attribution and
confidence**, not the class.

**Result.** Precision 48.57% → 72.73%, F1 18.44% → 30.28%, false positives
126 → 67.

**Consequence.** This contradicts an assumption in our own deck. We changed
the system rather than the measurement.

---

## ADR-005 — Reject the sub-pixel flare hypothesis after testing it

**Status** **Rejected by evidence** · retained as a diagnostic

**Context.** A gas flare is far smaller than a 375 m pixel. Planck's law
implies a hot sub-pixel source raises the 4 µm band far more than the 11 µm
band, so TI4−TI5 contrast should act as a sub-pixel temperature proxy. This
is the principle behind VIIRS Nightfire, and the project deck claims
sub-pixel flare detection.

**Measurement.** Lift of contrast for static sources over vegetation fires:

| Threshold | 25 K | 35 K | 45 K | 55 K | 65 K |
|---|---|---|---|---|---|
| Lift | 0.51× | 0.37× | 0.27× | 0.13× | 0.07× |

**Below 1 at every threshold, falling monotonically.** The relationship runs
*opposite* to the hypothesis.

**Cause.** VIIRS Nightfire inverts 750 m M-band radiances (M7–M13). The 375 m
I-band FIRMS feed carries only two thermal bands — insufficient for that
inversion. Our adaptation was not a simplification of Nightfire; it was a
different and invalid method.

**Decision.** Compute and display the flag as a **diagnostic**; exclude it
from the classification path, enforced by `SUBPIXEL_IS_DIAGNOSTIC_ONLY` and a
regression test.

**Counterfactual.** Promoting it as planned would have misclassified **122
vegetation fires** as industrial.

---

## ADR-006 — Separate source identity from incident

**Status** Accepted

**Context.** ADR-004 set the recurrence bar at three nights. The deck's
flagship scenario — the IOC Gujarat refinery benzene-tank fire — burned for
**two**, and would have been rejected.

**Measurement.** Severity could not rescue it: `OSM ≤ 5 km AND FRP ≥ p90`
gave 33.3% precision on n=12; past p95 the sample collapsed to n=4 and n=1.
The reference set cannot adjudicate this case — 65.7% of reference static
events are themselves shorter than three nights, and a genuine two-night
accident is not a *static source* by FIRMS' definition.

**Decision.** Split the question. `classification` answers "what **is** this
source" and requires recurrence. `is_industrial_incident` answers "what is
**happening** at it now" and requires OSM identity + ≤2 nights + FRP ≥ batch
p90. Identity comes from OSM; urgency from severity.

**Measured cost, accepted deliberately.** Precision 74.52% → 72.73%
(−1.79 pts); recall 18.74% → 19.12%. A missed refinery fire costs more than a
false positive dismissed in one click.

---

## ADR-007 — Site-relative baselines over batch-relative scoring

**Status** Accepted

**Context.** Anomaly scoring compared each event against the analysed batch.
A steel plant is permanently in the top percentile of any national batch, so
it was flagged every night — the fastest way to have an alert channel muted.
The deck also promises comparison against "past patterns".

**Decision.** Snap events to stable 0.01° site cells; compute rolling
median/MAD FRP, 30-day persistence and growth trend over 90 days; upgrade to
a site-relative deviation where history suffices (≥5 active nights spanning
≥14 days). Always report `deviation_basis`.

**Rejected.** Clustering-based site identity — it drifts as new events
arrive and is not reproducible across runs. A deterministic grid snap is
stateless and stable.

**Known gap.** In a half-month window only 118 of 2,179 sites had reliable
history. Growth trend needs ≥60 days.

---

## ADR-008 — Never fabricate a number

**Status** Accepted

**Context.** The deck's screenshot shows "12,400 people nearby". The code had
no population data source.

**Decision.** Absent data is `null` and renders as an em dash. Demonstration
data is labelled as such on every view. `has_data` distinguishes "nothing
analysed" from "analysed, found nothing".

**Follow-through.** Rather than leave the gap, WorldPop 1 km India was
integrated — and a **2° georeferencing bug** in our own preprocessing was
caught by validating against known city populations before shipping.

| Location | Computed (25 km) | Expected |
|---|---|---|
| Mumbai | 19.47 M | ~20 M |
| Delhi | 27.17 M | ~26 M |
| Thar desert | 0.10 M | near-empty |
| National | 1,380 M | 1.38 B |

**Consequence.** A dashboard that silently shows fabricated numbers as
satellite output is worse than one that shows nothing, because it destroys
trust in everything beside it.

---

## ADR-009 — Offline preprocessed grids, not runtime rasters

**Status** Accepted

**Context.** Population and land cover ship as GeoTIFFs needing GDAL/rasterio.

**Decision.** Aggregate once, offline, into compact NumPy arrays
(`scripts/build_population_grid.py`). The runtime memory-maps a 2.1 MB array
and samples it with vector arithmetic.

**Consequence.** The API image carries no geospatial C toolchain and performs
no I/O per event. Rebuilding the grid is one documented command.

**Accepted bias.** Radius sampling uses a latitude-corrected bounding box
rather than a true circle, over-counting ~27% at the corners. The bias is
uniform across events so it does not distort *ranking* — documented rather
than hidden.

---

## ADR-010 — De-duplication is the alert product

**Status** Accepted

**Context.** The deck promises WhatsApp/SMS alerts. The hard part is deciding
*not* to send.

**Decision.** Alerts key on stable `site_id`, not per-run `event_id`. A
cool-down window suppresses repeats; escalation (Elevated → Abnormal) breaks
it because that is new information. **Every decision, including every
suppression and its reason, is persisted.**

**Rejected.** Alerting per event — the same refinery would page on every run.

**Consequence.** "Why was I not paged?" is always answerable, which is what
makes an operations team keep the channel enabled.

---

## ADR-011 — Repository abstraction before the database existed

**Status** Accepted

**Context.** The POC used in-memory stores. The deck claims PostGIS and
TimescaleDB.

**Decision.** Keep all data access behind five repository methods, selected
by `STORAGE_BACKEND`.

**Result.** The SQL implementation required **zero changes** to any service
or route. Tests run fast on the memory backend; CI exercises the full spatial
schema against a real `timescaledb-ha` service container.

---

## ADR-012 — Adopt Chart.js to match the declared stack

**Status** Accepted

**Context.** The implementation used Recharts; the project deck's technical
stack names Chart.js. The deck cannot be modified.

**Decision.** Migrate to Chart.js + react-chartjs-2.

**Outcome.** Not merely cosmetic — the production bundle fell from **658 KB
to 474 KB**. Where the deck and the implementation disagreed on something
with no engineering cost, we moved the implementation.

---

## ADR-013 — Report negative results prominently

**Status** Accepted

**Context.** Validation refuted one of our own hypotheses (ADR-005),
contradicted a design assumption (ADR-004), and revealed partial circularity
in the reference label itself.

**Decision.** Publish all of it, with the measurements, in the Validation &
Findings Report — including an explicit section on what the validation
*cannot* establish.

**Rationale.** A judge will find these limitations. Finding them first, with
numbers attached and the design already corrected, is the difference between
a prototype and an engineering result. A negative result that prevents a
wrong design is worth more than a positive one confirming a design we already
had.
