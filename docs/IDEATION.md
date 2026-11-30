# GeoSentinel — Ideation

> Smart India Hackathon 2026 · PS 26162 · Disaster Management
> Team Kernel Crew (141733)
>
> This document defines *what GeoSentinel is and why it is shaped the way it
> is.* It is the reference the deck, the API and the UI all answer to. If a
> design decision is not derivable from this document, it is probably wrong.

---

## 1. The problem, stated precisely

NASA FIRMS publishes thermal anomaly detections within ~3 hours of satellite
overpass, free, globally. It is an extraordinary public good — and it answers
exactly one question:

> **Where is it hot?**

It does not answer the question an operations officer actually has:

> **What is it, and should I care right now?**

A steel plant, a gas flare, a brick kiln, a forest fire and a stubble burn all
arrive as the same thing: a latitude, a longitude, a brightness temperature and
a fire radiative power. An industrial safety officer in Gujarat and a forest
officer in Odisha are reading the *same undifferentiated feed* and manually
discarding most of it.

The cost of that gap is asymmetric. A missed forest fire is a known failure
mode that existing wildfire systems already address. A missed **industrial**
thermal anomaly — a flare that has been burning four times hotter than normal
for three nights — has no owner at all. Nobody is watching, because nobody can
separate it from the noise.

**PS 26162 is that separation problem.** GeoSentinel is our answer to it.

---

## 2. The core insight: triage needs three independent judgments

Every existing system we compared against (FIRMS STA layer, VIIRS Nightfire,
Sentinel-2+VIIRS fusion, generic wildfire ML) answers at most *one* question.
Real triage requires three, and they are **mutually independent**:

| Axis | Question | Output | Where it lives |
|---|---|---|---|
| **1 · Identity** | What kind of thermal source is this? | Industrial / Natural Fire / Uncertain | `ML/decision.py` |
| **2 · Behaviour** | Is it acting normally *for what it is*? | Normal / Elevated / Abnormal | `ML/anomaly.py` |
| **3 · Exposure** | What is at risk if it goes wrong? | Population + infrastructure proximity | `ML/scoring.py` |

The independence matters and is the thing most easily got wrong:

- A refinery flare is **Industrial** *and* **Normal** every night of its life.
  It should rank low. It is not a problem; it is a factory working.
- The same refinery at 16× its usual radiative power is **Industrial** *and*
  **Abnormal**. It should rank first. Nothing about its *identity* changed —
  only its *behaviour*.
- A wildfire in uninhabited forest and a wildfire 2 km from a town are
  identical on axes 1 and 2, and must rank differently on axis 3.

> **Design consequence:** classification and behaviour are never the same field.
> An earlier iteration of the UI used the word "Anomaly" for both a *source
> type* and a *deviation level*, which collapsed two orthogonal axes into one
> and made the dashboard unreadable. They are now permanently separate, in the
> API contract and in the UI legend.

Priority is the composition of all three:

```
priority = f(identity, behaviour, exposure)
```

That composition is deliberately **transparent and weighted**, not learned —
every event ships the per-component breakdown that produced its score. An
operations team will not act on a number it cannot interrogate.

---

## 3. Who this is for

Taken from the use-case diagram on slide 2, with the job each actor is
actually trying to do:

| Actor | Job to be done | What GeoSentinel gives them |
|---|---|---|
| **Industrial safety officer** | "Is anything wrong at *my* sites tonight?" | Abnormal-behaviour alerts attributed to a named facility, with the evidence |
| **Disaster management authority** | "What needs a response team, ranked?" | Priority watchlist across a region, natural fires separated from industry |
| **GIS analyst** | "Give me defensible layers, not a black box" | GeoJSON API, evidence chains, V11 base prediction preserved for audit |
| **Environmental / pollution board** | "Which thermal sources aren't in our records?" | Persistent industrial signatures with *no* OSM match — candidate **unmapped** sources. OSM absence is a proxy for, not proof of, absence from an official register |
| **NTRO / strategic** | "Monitor wide areas without continuous inspection" | Nationwide sweep, reproducible, self-hostable, open API |

The unmapped-source use case is worth emphasising: a persistent, static,
compact thermal source with **no mapped industrial infrastructure within 10 km**
is one of the most operationally interesting things this system can surface, and
it falls out of the architecture for free.

The claim is deliberately bounded. OpenStreetMap is a volunteer map with uneven
rural coverage in India, so absence from it is evidence about *the map*, not
about a facility's legal standing. GeoSentinel says **unmapped**; upgrading that
to "unregistered" would require cross-referencing an authoritative register,
which this system does not do.

---

## 4. Design principles

These are not aspirations — each is enforced somewhere in the codebase, and
each is testable.

### 4.1 Never fabricate a number
If we do not have the data, the field is `null` and the UI renders an em dash.
`population_nearby` is `null` until a real population raster is integrated,
rather than estimated into existence. Demonstration data is labelled as
demonstration data on every view. *Enforced by:* `test_population_is_null_not_invented`,
`test_api.py::test_population_is_null_not_zero`, the demo banner tests.

> A dashboard that silently shows fabricated numbers as satellite output is
> worse than one that shows nothing, because it destroys trust in everything
> beside it.

### 4.2 Every call carries its reasoning
No classification, anomaly flag or priority score appears without a
human-readable evidence chain. Explainability is a **functional requirement**,
not a feature — government adoption depends on trust, and trust depends on
being able to ask "why?". *Enforced by:* `classification_evidence`,
`anomaly_evidence`, `priority_components` on every event.

### 4.3 The frozen model stays auditable
The V11 methodology validated in the research notebooks is frozen and its
answer is preserved as `base_prediction` on every event, alongside the refined
`final_prediction`. Where the two disagree, the UI says so explicitly. The
extension layer can be disabled entirely with one config flag. *Enforced by:*
`ENABLE_THREE_CLASS`, `test_base_prediction_preserves_v11`.

### 4.4 Degrade gracefully, loudly
Missing OSM context disables contextual evidence but does not crash the
pipeline — transient events simply fall through to `Uncertain`, and the service
logs why at startup. A missing MapTiler key explains itself instead of
rendering a blank panel. Every degradation is visible, never silent.

### 4.5 Optimisations must be lossless, not approximate
The scalability fix that makes nationwide analysis feasible is a connected-
component partitioning that is provably identical to the dense solve — and
there is a test that asserts it against brute force. We do not trade
correctness for speed in a system meant for safety decisions.

### 4.6 Absolute severity overrides statistical rarity
An alerting system that cries wolf gets switched off. Events with too little
observation history are capped and cannot be called "Abnormal" — **except**
when they are thermally extreme, because a two-night refinery fire is precisely
what this system exists to catch. *Enforced by:*
`test_flagship_refinery_accident_is_high_priority`.

---

## 5. The demonstration narrative

The deck's case study (IOC Gujarat refinery, benzene tank fire, November 2024)
is now reproducible end to end, and it is the spine of the live demo:

1. **Cold open.** Dashboard shows an honest empty state — no run has completed.
   We are not pretending.
2. **Run.** One click triggers a real FIRMS fetch over India. The run reports
   `fetching → running → completed` live; the server stays responsive
   throughout, which we can show by hitting another endpoint mid-run.
3. **The sweep.** Hundreds of raw detections collapse into a ranked watchlist.
   Natural fires are visibly separated from industry on the map.
4. **The find.** Top of the watchlist: a short-lived, extremely hot event at a
   mapped oil facility — classified **Industrial**, flagged **Abnormal**,
   **high risk**. Not because it is persistent (it is not), but because its peak
   radiative power is 16× the regional median.
5. **The "why".** Open it. Three lines of classification evidence, two of
   behavioural evidence, and the five-component bar chart that produced the
   priority score. *This is the moment the demo is won* — every competitor's
   output stops at a coloured dot.
6. **The counterpoint.** Open a neighbouring persistent flare: same facility
   type, **Normal** behaviour, low priority. Identity and behaviour are
   demonstrably independent.

---

## 6. What we deliberately do not claim

Stated here so it is stated by us, not discovered by a judge:

- **Global coverage.** Tuned for India; the OSM vocabulary and thresholds are
  India-specific. The deck's comparison table already marks this honestly.
- **Sub-pixel flare detection.** VIIRS 375 m is our floor. Sentinel-2 fusion
  would be required and is out of scope.
- **Validated thresholds.** The three-class spread thresholds are derived from
  physical reasoning, not fitted to labelled data. Validation against the VIIRS
  Nightfire flare catalogue is tracked as roadmap item P6 and is the single
  largest scientific gap remaining.
- **Site-relative baselines.** Anomaly strength is currently computed relative
  to the analysed batch, not to each site's own history. Upgrading this is
  roadmap item P4 and is what the deck's "compares current heat levels with
  past patterns" ultimately requires.

---

## 7. The one rule that keeps deck and prototype aligned

> **No claim enters the pitch deck until its row in
> [`ALIGNMENT.md`](./ALIGNMENT.md) reads ✅ Built.**

Advancement beyond the deck is encouraged — but it is recorded in
[`CHANGELOG.md`](./CHANGELOG.md) and promoted into the deck only once it is
real, tested and in CI. Alignment is a mechanism, not an intention.
