# Validation & Findings Report

**GeoSentinel** — AI-Based Detection and Classification of Industrial Fires
and Persistent Thermal Sources
Smart India Hackathon 2026 · Problem Statement 26162 · Team Kernel Crew (141733)

---

## Executive summary

We validated the GeoSentinel classifier against an **independent reference
label** — NASA FIRMS' own `type` field — over **13,609 real VIIRS nighttime
detections across India (January 2024)**. The exercise produced four results
that materially changed the system.

| # | Finding | Consequence |
|---|---|---|
| 1 | Rebuilding the decision rule on swept evidence raised industrial-class precision from **48.6% → 72.7%** and F1 from **18.4% → 30.3%** | Shipped. False positives nearly halved (126 → 67). |
| 2 | The **sub-pixel flare hypothesis was refuted** — vegetation fires show *higher* TI4−TI5 thermal contrast than static sources at every threshold | The flag is retained as a diagnostic and explicitly **excluded** from classification. Promoting it would have misclassified 122 vegetation fires. |
| 3 | **OSM proximity is a weak classifier** (29.5% precision against a 21.6% base rate) with the current sparse extract | OSM was demoted from a classification gate to an attribution-and-confidence signal. |
| 4 | The reference label is **partly circular** — FIRMS assigns `type 2` from its own persistence mask | Quantified and disclosed. We state what this validation can and cannot establish. |

A fifth result shaped the architecture: separating *what a source is* from
*what is happening at it now*, after discovering that the deck's flagship
two-night refinery-fire scenario falls below the calibrated recurrence bar.

**Every number in this report is reproducible** with
`python scripts/validate_against_firms_type.py`.

---

## 1. Why validation was possible at all

NASA FIRMS VIIRS products carry a `type` attribute assigned by NASA's own
static-source masking:

| Value | Meaning | Count in our sample |
|---|---|---|
| 0 | presumed vegetation fire | 5,338 |
| 1 | active volcano | 0 |
| 2 | other static land source (industrial heat, flares) | 8,169 |
| 3 | offshore | 102 |

This is an **independent reference** for precisely the separation PS 26162
asks for. It is *not* ground truth — it is a mask product with its own error
modes, and it is one of the systems our own comparison table benchmarks
against — but agreement and disagreement with it are real evidence.

### 1.1 The dataset

| Property | Value |
|---|---|
| Source | VIIRS 375 m, S-NPP, FIRMS archive |
| Period | 1–31 January 2024 (31 distinct nights) |
| Extent | India (8.24–34.63 °N, 68.58–97.08 °E) |
| Detections | 13,609 (13,609 nighttime; 1 daytime excluded) |
| Confidence | 13,599 nominal, 10 high, 0 low |
| FRP | median 1.26 MW, p99 5.52 MW, max 28.63 MW |

**Caveat on representativeness.** Detections per night range 217–825 with a
median of 428, and low-confidence detections are absent entirely. This is a
**filtered extract, not a complete FIRMS month** — India in January typically
yields substantially more. Absolute rates here should not be read as national
totals. Relative comparisons between classes, which is all we use it for,
remain valid.

### 1.2 Method

1. Run the frozen V11 event-formation step so detections group into events.
2. Label each event by the **majority FIRMS type** of its constituent
   detections, keeping only events with a clear (≥70%) majority so ambiguous
   events do not pollute the reference set. This yields **4,838 labelled
   events** (1,046 static, 3,792 vegetation).
3. Score the three-class prediction against that label.
4. Sweep candidate discriminators so thresholds are chosen from data.

---

## 2. Finding 1 — Rebuilding the decision rule

### 2.1 Baseline

The inherited rule — V11's *persistent → Industrial*, plus *transient + OSM
within 5 km → Industrial* — scored:

| Metric | Value |
|---|---|
| Precision | 48.57% |
| Recall | 11.38% |
| F1 | 18.44% |
| Events called Industrial | 245 (126 of them vegetation fires) |

More than half of everything we called industrial was, by the reference, a
vegetation fire.

### 2.2 Single-signal sweep

| Rule | Precision | Recall | F1 |
|---|---|---|---|
| `active_days ≥ 3` | **79.96%** | 34.32% | **48.03%** |
| `active_days ≥ 4` | 84.66% | 27.44% | 41.44% |
| `active_days ≥ 5` | 86.62% | 22.28% | 35.44% |
| `active_days ≥ 10` | 93.16% | 10.42% | 18.74% |
| `mean_bright_ti5 ≥ 285 K` | 33.18% | 74.09% | 45.83% |
| `OSM industrial within 5 km` | 29.45% | 4.59% | 7.94% |
| compact footprint ≤ 0.5 km | 18.43% | 81.07% | 30.03% |

Recurrence dominates. Every added conjunction cost more recall than it bought
in precision — a textbook over-constraining failure that the original rule
exhibited.

### 2.3 Selected rule

```
Industrial  ⟸  active_days ≥ 3  AND  NOT bursting  AND  NOT spreading
            with OSM evidence or ambient warmth raising confidence
```

| Metric | Before | After | Δ |
|---|---|---|---|
| Precision | 48.57% | **72.73%** | +24.2 pts |
| Recall | 11.38% | **19.12%** | +7.7 pts |
| F1 | 18.44% | **30.28%** | +11.8 pts |
| False positives | 126 | **67** | −47% |

Three nights was selected over four or five because it maximises F1 while
holding precision near 75%. The burst and spread guards are what prevent
agricultural burning from being swept in.

### 2.4 Confusion matrix (final)

| FIRMS reference ↓ / GeoSentinel → | Industrial | Natural Fire | Uncertain | total |
|---|---|---|---|---|
| **static land source** | 200 | 358 | 488 | 1,046 |
| **vegetation fire** | 75 | 932 | 2,785 | 3,792 |
| **total** | 275 | 1,290 | 3,273 | 4,838 |

**Recall is intentionally low.** FIRMS marks a source static from a
persistence mask alone. We additionally require that an event not be
spreading or bursting before asserting "Industrial", and route the remainder
to "Uncertain" by design. For an alerting product, a false positive costs an
operator's trust; a conservative "Uncertain" costs nothing.

**The 488 static sources we route to Uncertain are an operational finding,
not a classifier error**: FIRMS says static, OpenStreetMap has no facility.
These are candidate **unmapped industrial sites** — arguably the most
actionable output the system produces. "Unmapped" describes OpenStreetMap
coverage, not registration or legality; `GROUND_TRUTH.md` reports a blinded
high-resolution imagery check of this exact population.

---

## 3. Finding 2 — The sub-pixel flare hypothesis, refuted

### 3.1 The hypothesis

A gas flare is metres across — far smaller than a 375 m VIIRS pixel — yet
detectable. Planck's law makes short-wavelength radiance far more sensitive
to temperature, so a very hot sub-pixel source should raise the 4 µm band
(`bright_ti4`) much more than the 11 µm band (`bright_ti5`). The **TI4−TI5
thermal contrast** should therefore act as a sub-pixel temperature proxy.

Expected:

| Source | TI4 | TI5 | contrast |
|---|---|---|---|
| gas flare | ~360 K | ~300 K | ~60 K |
| biomass fire | ~330 K | ~295 K | ~35 K |

This is the principle behind VIIRS Nightfire, so the hypothesis had strong
prior support.

### 3.2 The test

| Threshold | Static sources above | Vegetation fires above | Lift |
|---|---|---|---|
| ≥ 25 K | 15.85% | 31.36% | **0.51×** |
| ≥ 35 K | 4.66% | 12.76% | **0.37×** |
| ≥ 45 K | 1.33% | 5.02% | **0.27×** |
| ≥ 55 K | 0.24% | 1.91% | **0.13×** |
| ≥ 65 K | 0.04% | 0.56% | **0.07×** |

**Lift is below 1 at every threshold, and falls monotonically.** The
relationship runs in the *opposite* direction to the hypothesis: vegetation
fires are consistently the higher-contrast population. Conditioning on FRP
(≥2 MW, ≥5 MW) does not rescue it.

### 3.3 Why

VIIRS Nightfire performs sub-pixel temperature retrieval from **750 m M-band
radiances (M7–M13)** — a multi-band inversion. The 375 m I-band product that
FIRMS publishes carries only **two** thermal bands, which is insufficient for
that inversion. Our adaptation was not a simplification of the Nightfire
method; it was a different and invalid method wearing its clothes.

### 3.4 What we did about it

The flag is **retained as a diagnostic** — it marks compact, high-contrast,
recurring sources worth an analyst's eye — and is **explicitly excluded from
the classification path**, enforced by
`config.SUBPIXEL_IS_DIAGNOSTIC_ONLY = True` and by a regression test.

Had we promoted it as planned, **122 vegetation fires carrying the sub-pixel
signature would have been classified as industrial.**

> We are reporting this because it is the single most useful thing the
> validation produced. A negative result that prevents a wrong design is
> worth more than a positive result that confirms one we already had.

---

## 4. Finding 3 — OSM proximity is weak for classification

| Rule | n | Precision | Base rate | Lift |
|---|---|---|---|---|
| OSM industrial entity within 5 km | 163 | 29.45% | 21.62% | 1.36× |
| …restricted to short events | 129 | 19.38% | 15.65% | 1.24× |

In densely built India a 5 km radius catches a great many vegetation fires,
and the committed OSM extract holds only **1,981 industrial points for the
entire country**. Proximity to one of them is weak evidence of industrial
origin.

**Consequence.** OSM was demoted from a classification gate to an
*attribution and confidence* signal. It answers "**which** facility is this?"
— which it does well and nothing else can — rather than "**is** this
industrial?". This directly contradicts an assumption in our own design and
is the correction we are most confident about.

**Highest-leverage data improvement available:** expanding the OSM extract.

---

## 5. Finding 4 — The reference label is partly circular

FIRMS assigns `type 2` using its own static-source mask, which is itself
persistence-derived. "Persistence predicts FIRMS-static" is therefore
**partly the same signal measured twice**.

We quantified it by splitting on recurrence:

| Event population | n | Static base rate |
|---|---|---|
| active ≤ 2 nights | 4,389 | **15.65%** |
| active ≥ 3 nights | 449 | **79.96%** |
| all events | 4,838 | 21.62% |

At the site level the separation is starker: cells with FIRMS type-2
detections are active a **median of 6 nights with 57.95% active 5+ nights**,
versus **1 night and 2.34%** for type-0 cells — a **25× difference** in the
probability of sustained recurrence.

### 5.1 What this validation does and does not establish

**Does establish**
- Our pipeline reproduces NASA's static-source determination with
  quantifiable precision.
- The three-class refinement reduces false positives by 47% over the
  inherited rule.
- The sub-pixel contrast discriminator does not work on this product
  (this test is *not* circular — contrast is independent of persistence).
- Ambient warmth (`bright_ti5`) carries genuine independent signal.

**Does not establish**
- That persistence is the *correct* physical discriminator — only that we
  agree with FIRMS, which uses it too.
- Subtype accuracy. No labelled subtype ground truth exists for India.
- Performance on high-FRP flares, which this filtered extract barely contains.

### 5.2 The independent signal

Within short events — where the persistence signal is unavailable and the
circularity therefore broken — only one feature separates the classes:

| Feature | Precision on short events | Base 15.65% | Lift |
|---|---|---|---|
| `mean_bright_ti5 ≥ 289 K` | 26.57% | | **1.70×** |
| `mean_bright_ti5 ≥ 287 K` | 24.90% | | 1.59× |
| OSM within 5 km | 19.38% | | 1.24× |
| compact footprint ≤ 0.4 km | 15.55% | | 0.99× |
| not bursting | 14.19% | | 0.91× |

Across all detections, `bright_ti5` is the strongest single discriminator by
effect size:

| Feature | Static median | Vegetation median | Rank-biserial r |
|---|---|---|---|
| `bright_ti5` | 288.18 K | 283.80 K | **−0.464** |
| `frp` | 1.38 MW | 1.06 MW | −0.237 |
| TI4−TI5 contrast | 15.92 K | 19.66 K | +0.221 |
| `bright_ti4` | 303.93 K | 302.53 K | −0.099 |

**Physical interpretation:** industrial sites sit on built-up, thermally
retentive ground; vegetation fires sit in cooler rural backgrounds. The 11 µm
band measures that scene temperature. We therefore use ambient warmth to
*raise confidence* — never as a gate, since alone it yields only ~33%
precision.

---

## 6. Finding 5 — Source identity vs incident

Calibration set the recurrence bar at three nights. The project deck's
flagship scenario — the November 2024 Indian Oil Corporation Gujarat refinery
benzene-tank fire — **burned for two nights**, and would have been rejected.

We tested whether thermal severity could justify an override:

| Subset | n | Precision | Lift over 15.65% base |
|---|---|---|---|
| OSM ≤ 5 km, any FRP | 129 | 19.38% | 1.24× |
| OSM ≤ 5 km, FRP ≥ p90 | 12 | 33.33% | 2.13× |
| OSM ≤ 5 km, FRP ≥ p95 | 4 | 0.00% | — |
| FRP ≥ p95, no OSM requirement | 187 | 6.42% | 0.41× |

Sample sizes collapse past p90, so the reference set **cannot adjudicate this
case** — and by construction it never could: a genuine two-night accident is
not a *static source*, so FIRMS would not label it type 2. **65.7% of
reference static events are themselves shorter than three nights**, which
caps achievable recall regardless of rule.

### 6.1 The design change

Rather than weaken a calibrated threshold, we separated two questions the
system had been conflating:

| Question | Mechanism | Requires |
|---|---|---|
| What **is** this source? | `classification` | recurrence ≥ 3 nights |
| What is **happening** at it now? | `is_industrial_incident` | OSM identity + ≤ 2 nights + FRP ≥ batch p90 |

A facility's identity comes from OSM; the urgency comes from severity. The
alert engine fires on incidents; the classifier is not corrupted by them.

**Measured cost, accepted deliberately:**

| Metric | Without incident path | With | Δ |
|---|---|---|---|
| Precision | 74.52% | 72.73% | −1.79 pts |
| Recall | 18.74% | 19.12% | +0.38 pts |
| F1 | 29.95% | 30.28% | +0.33 pts |

A missed refinery fire costs more than a false positive an analyst dismisses
in one click.

---

## 7. Calibration of secondary thresholds

### 7.1 Steel vs cement

Across 165 OSM-attributed industrial events:

| percentile | p50 | p75 | p90 | p95 | p99 | max |
|---|---|---|---|---|---|---|
| `max_bright_ti4` | 305.5 K | 310.0 K | 322.7 K | 329.1 K | 333.4 K | 348.2 K |

An initial 345 K threshold, taken from open-hearth-furnace literature, sat at
the **99.4th percentile and selected a single event**. Recalibrated to
**325 K** (just above p90).

**Honesty note.** There is no labelled steel-vs-cement ground truth for
India. This split is reported at moderate confidence at best and is the
weakest link in the subtype chain.

### 7.2 Population grid

The WorldPop 1 km UN-adjusted India raster was aggregated to a ~1.85 km grid.
A **2° georeferencing bug** was found and fixed during development: a window
extending beyond the raster is silently clipped by `rasterio.read()` while
`window_transform()` still describes the *requested* origin, so array and
georeferencing disagreed.

Post-fix validation against externally known figures:

| Location | Population within 25 km | Expected |
|---|---|---|
| Mumbai | 19.47 M | ~20 M metro |
| Delhi | 27.17 M | ~26 M metro |
| Kolkata | 18.16 M | ~15 M metro |
| Chennai | 10.19 M | ~11 M metro |
| Thar desert | 0.10 M | near-empty |
| **National total** | **1,380 M** | 1.38 B (2020) |

---

## 8. Performance

| Workload | Detections | Events | Wall clock |
|---|---|---|---|
| Full January 2024, India | 13,609 | 4,893 | **13.6 s** |
| Half month with baselines | 6,431 | 2,708 | **11.2 s** |

The daily clustering step was changed from a dense `N×N` haversine matrix
(~800 MB for one nationwide night) to **connected-component partitioning**.
This is **lossless, not approximate**: every pair inside a complete-linkage
cluster is within the threshold, so such a pair is always an edge in the
radius graph and a cluster can never span two components.
`test_component_partitioning_is_lossless` asserts byte-identical output
against the brute-force solve.

API responsiveness under load (live uvicorn, not TestClient):

| Measure | Value |
|---|---|
| `POST /analysis/run` acceptance | 37 ms |
| `/health` served *during* pipeline execution | 1 ms |

---

## 9. Threats to validity

1. **Reference circularity** (§5) — quantified and disclosed.
2. **Filtered extract** (§1.1) — low-confidence detections absent; absolute
   rates are not national totals.
3. **Single month** — January captures the rabi stubble-burning season but
   not the summer forest-fire peak. Seasonal thresholds are therefore
   provisional.
4. **Sparse OSM** — 1,981 points nationally bounds attribution recall.
5. **No subtype ground truth** — subtype accuracy is unmeasured and reported
   with explicit confidence levels.
6. **Low-FRP regime** — max 28.63 MW. Behaviour on high-intensity flares,
   where sub-pixel methods normally operate, is untested here.

---

## 10. Reproducing these results

```bash
cd backend
pip install -r requirements.txt
python scripts/validate_against_firms_type.py \
    --detections data/viirs_jan2024_night.csv \
    --osm data/osm_points.csv
```

Runs in CI on every push. The population grid is rebuilt with:

```bash
python scripts/build_population_grid.py --download
```

---

## 11. What we would do next

| Priority | Work | Why |
|---|---|---|
| 1 | Expand the OSM industrial extract | Bounds both attribution and the subtype chain |
| 2 | Multi-season validation | January alone cannot calibrate seasonal thresholds |
| 3 | VIIRS Nightfire (VNF) cross-match | The only path to real sub-pixel flare validation, and genuine high-FRP ground truth |
| 4 | Longer archive for site baselines | Growth trend needs ≥60 days; only 118 of 2,179 sites had reliable history in a half-month window |
| 5 | Subtype ground truth from industrial registries | The one unmeasured component |

---

*Thermal detections: NASA FIRMS (VIIRS). Infrastructure context:
OpenStreetMap contributors (ODbL). Population: WorldPop (CC BY 4.0).*
