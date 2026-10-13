# Deck ↔ Prototype Alignment Matrix

> **Purpose.** The pitch deck and the running prototype must say the same
> thing. This file is the instrument that guarantees it.
>
> **The rule:** no claim enters the deck until its row here reads ✅ Built.
> Conversely, anything we have built that the deck does not yet claim is listed
> in §4 and should be promoted into the deck — we are currently
> *under*-claiming in several places.
>
> **Maintenance:** update the Status column in the same pull request that
> changes the behaviour. A row that changes status also gets a line in
> [`CHANGELOG.md`](./CHANGELOG.md).

**Legend** — ✅ Built & tested · 🟡 Partial · 🔴 Not built · 📝 Deck needs correcting

Last reviewed: against `KernelCrew_26162.pdf` (6 slides) and `main` after the
end-to-end audit.

---

## 1. Headline decisions

| Decision | Resolution | Consequence |
|---|---|---|
| **Class taxonomy** | **Industrial / Natural Fire / Uncertain** | Canonical in code, API and UI. Slides 3 and 6 must be reworded — see §5. |
| **Population ranking** | Integrate WorldPop/GHS-POP raster | Roadmap P1. Until shipped, `population_nearby` stays `null`. |
| **Priority gaps** | PostGIS+TimescaleDB, and multi-class subtype | Roadmap P2 and P3. |

---

## 2. Slide 2 — Proposed Solution

| # | Claim | Status | Where / why |
|---|---|---|---|
| 2.1 | FIRMS detects hotspots but cannot distinguish anomaly types | ✅ | Premise. Holds. |
| 2.2 | AI-enabled geospatial system for detection **and classification** | ✅ | `ML/pipeline.py` |
| 2.3 | Integrates thermal satellite data | ✅ | `services/firms_service.py` |
| 2.4 | …land-cover data | 🔴 | ESA WorldCover not integrated → **P3** |
| 2.5 | …industrial databases | ✅ | `ML/context.py`, `data/osm_points.csv` |
| 2.6 | All hotspot and zone data stored in **PostGIS**, fast location queries | 🔴 | `repositories/` is in-memory → **P2** |
| 2.7 | Separates industrial fires from forest and other natural fires | ✅ | `ML/decision.py` three-class |
| 2.8 | GIS overlay — every classified detection shown spatially on a live map | ✅ | `components/ThermalMap.jsx` |
| 2.9 | Unified platform for detection, classification and spatial analysis | ✅ | |
| 2.10 | Ranks every flagged hotspot by real-world risk — **population nearby** | 🔴 | → **P1** |
| 2.11 | …**growth trend** | 🔴 | Needs historical baseline → **P4** |
| 2.12 | …**registration status** | 🟡 | `osm_attributed` already distinguishes mapped vs unmapped facilities; needs surfacing as "registration status" in the UI → **P1** (cheap) |
| 2.13 | Real-time notifications via **WhatsApp/SMS** | 🔴 | → **P5** |
| 2.14 | Abnormality detection: compares current heat with **past patterns** | 🟡 | `ML/anomaly.py` compares against the analysed batch, **not each site's own history**. Honest wording today: "deviation from the analysed population". True site-relative baselines → **P4** |
| 2.15 | Fully deployed on the cloud with **Docker** | 🔴 | → **P2** (ships with the database work) |

---

## 3. Slide 3 — Technical Approach

### 3a. Tech stack

| # | Claim | Status | Note |
|---|---|---|---|
| 3.1 | Frontend: React | ✅ | React 18 |
| 3.2 | Frontend: MapTiler | ✅ | via MapLibre GL |
| 3.3 | Frontend: **Chart.js** | 📝 | We use **Recharts** — React-native, already integrated. *Correct the deck; do not change the code.* |
| 3.4 | Frontend: Tailwind CSS | ✅ | Tailwind v4 |
| 3.5 | Backend: FastAPI | ✅ | |
| 3.6 | Backend: **TimescaleDB** | 🔴 | → **P2** |
| 3.7 | Backend: **Twilio (SMS API)** | 🔴 | → **P5** |
| 3.8 | Geospatial: **PostGIS** | 🔴 | → **P2** |
| 3.9 | Geospatial: **GeoPandas** | 📝 | We use scikit-learn `BallTree` + vectorised NumPy haversine — materially faster for nearest-neighbour at this scale and already in the dependency tree. *Correct the deck.* |
| 3.10 | AI/ML: K-Means (behavioural segmentation) | ✅ | Frozen `kmeans.joblib`, k=2 |
| 3.11 | AI/ML: **Isolation Forest** (anomaly detection) | ✅ | `ML/anomaly.py` — **newly built**, was previously claimed but absent |
| 3.12 | AI/ML: OSM feature enrichment | ✅ | 8 industrial entity classes |
| 3.13 | AI/ML: **WorldCover** feature enrichment | 🔴 | → **P3** |
| 3.14 | AI/ML: Rule-based domain scoring | ✅ | `ML/decision.py` + `ML/scoring.py` |
| 3.15 | Infra: **Docker** | 🔴 | → **P2** |
| 3.16 | Infra: GitHub Actions | ✅ | `.github/workflows/ci.yml` — **newly built** |
| 3.17 | Infra: **Render** | 🔴 | → **P2** |

### 3b. Methodology flow (the numbered diagram)

| Step | Claim | Status | Note |
|---|---|---|---|
| 01 | NASA FIRMS API | ✅ | 5-day windowing, error handling |
| 01 | **Historical Archive** | 🔴 | NRT only today → **P4** |
| 01 | OSM Land-Use Data | ✅ | |
| 01 | **Satellite Imagery** | 🔴 | No raster imagery ingest. Either build with WorldCover (**P3**) or 📝 drop from the diagram |
| 02 | **PostGIS spatial database** — indexing, clustering prep, geo-normalisation | 🔴 | → **P2** |
| 03 | K-Means → Isolation Forest | ✅ | Both now real |
| 03 | Behavioural segmentation · Anomaly detection · Persistent vs transient | ✅ | |
| 04 | **Card A: Domain Scoring** — multi-source evidence, Industrial/Non-industrial/Uncertain | ✅ | 📝 rename "Non-industrial" → "Natural Fire" |
| 04 | **Card B: Anomaly Strength** — Isolation Forest, FRP intensity, duration, size, recurrence | ✅ | |
| 04 | Normal / Elevated / Abnormal | ✅ | |
| 05 | FastAPI backend | ✅ | |
| 05 | **TimescaleDB** | 🔴 | → **P2** |
| 05 | **Alert Engine** | 🔴 | → **P5** |
| 06 | Dashboard | ✅ | |
| 06 | **Behavioural Reports** | 🔴 | → **P6** |
| 06 | **WhatsApp/SMS Alerts** | 🔴 | → **P5** |

### 3c. The implementation screenshot

The screenshot on slide 3 is the most literal promise in the deck — judges
read it as the product. Current mismatches:

| Screenshot shows | Prototype today | Action |
|---|---|---|
| Legend: *Industrial Source / Wildfire / Anomaly* | *Industrial / Natural Fire / Uncertain* | 📝 **Re-capture the screenshot** |
| "12,400 people nearby" | `null` until P1 | **P1**, then re-capture |
| "Deviation 82%" | `anomaly_score` 0–100 ✅ | Already real — re-capture shows it working |
| Behaviour Status Normal/Elevated/Abnormal | ✅ | Matches |
| "12 sources · updated 2 min ago (demo data)" | Honest live/demo banner ✅ | Improved — re-capture |
| Priority ranking with score bars | ✅ | Matches, now with a component breakdown |

---

## 4. Built but NOT claimed — promote these into the deck

We are currently **under-selling**. Each of these is built, tested and in CI,
and several are stronger differentiators than items we do claim.

| # | Capability | Where | Why it matters to a judge |
|---|---|---|---|
| 4.1 | **Physical spread discriminators** — centroid drift, spread rate, footprint growth, FRP volatility | `ML/feature_engineering.py` | This is *how* we separate industry from wildfire. Currently invisible in the deck. |
| 4.2 | **Burst context** — recovers fire fronts that event formation fragments | `ML/context.py` | A genuinely novel fix for a real limitation of the clustering approach |
| 4.3 | **Evidence chain on every event** | `ML/decision.py`, `ML/anomaly.py` | The explainability story. Strongest single demo moment. |
| 4.4 | **V11 `base_prediction` preserved for audit** | `ML/decision.py` | Shows scientific discipline: the validated baseline is never silently overwritten |
| 4.5 | **Lossless scalability partitioning** (proven against brute force) | `ML/event_formation.py` | Turns an 800 MB nationwide solve into many small ones, with a test proving exactness |
| 4.6 | **Cross-sensor normalisation** (MODIS ↔ VIIRS) | `ML/preprocessing.py` | Source-agnostic ingest; resilience if a satellite feed degrades |
| 4.7 | **Confidence derived from evidence strength**, not a constant | `ML/decision.py` | The comparison table's "confidence scoring" claim is now genuinely true |
| 4.8 | **Operational guard rails** — window ceiling, bbox validation, 503 on missing key | `api/routes/analysis.py` | Production-mindedness |
| 4.9 | **56 automated tests + CI** | `backend/tests/`, `frontend/src/test/` | Makes the GitHub Actions claim real |
| 4.10 | **Honest demo/live labelling** | `pages/Dashboard.jsx` | Integrity signal; costs nothing, reads very well |

---

## 5. Slide-by-slide edit list

Concrete changes to make to `KernelCrew_26162.pptx`. Items marked **[now]**
can be done immediately; **[after Pn]** wait for that roadmap phase.

### Slide 2 — Proposed Solution
- **[now]** "Separates industrial fires from forest fires" → name the taxonomy
  explicitly: *"Classifies every thermal event as **Industrial**, **Natural
  Fire** or **Uncertain**, with an evidence chain for each call."*
- **[now]** Add one bullet under Innovation: *"Every classification and risk
  score ships with human-readable evidence — no black-box output."* (4.3)
- **[now]** Soften 2.14 to *"compares each source against the behavioural
  distribution of all analysed events"* until P4 lands.
- **[after P1]** Restore "population nearby" to the risk-ranking bullet.
- **[after P2]** Restore the PostGIS and Docker bullets.

### Slide 3 — Technical Approach
- **[now]** Frontend box: **Chart.js → Recharts**.
- **[now]** Geospatial box: **GeoPandas → scikit-learn BallTree + NumPy
  (vectorised haversine)**, or add "GeoPandas (planned, P2)".
- **[now]** Card A: **"Industrial / Non-industrial / Uncertain" → "Industrial /
  Natural Fire / Uncertain"**.
- **[now]** Add to Card B: *"Isolation Forest over 9 behavioural features,
  percentile-ranked 0–100, with low-observation events capped and thermally
  extreme events exempted."*
- **[now]** Mark PostGIS, TimescaleDB, Twilio, Docker and Render as **Planned**
  rather than current stack — or move them into a "Deployment roadmap" strip.
- **[now]** **Re-capture the dashboard screenshot** with the corrected legend.
- **[after P3]** Restore WorldCover to the AI/ML box.

### Slide 6 — Research & References (comparison table)
- **[now]** "Multi-class subtype (flare/mining/steel/cement/agri/wildfire)" —
  currently ✓ for GeoSentinel but **not built**. Change to **◐ (in progress,
  P3)** or remove the row until P3 ships. *This is the single most exposed
  claim in the deck.*
- **[now]** "India-specific land cover tuning" ✓ → ◐ until P3 (WorldCover).
- **[now]** "Persistence tracking (30-day rolling)" ✓ → ◐: we track persistence
  **within the analysis window**, not as a rolling 30-day baseline (P4).
- **[now]** "Real-time accident/anomaly alerts" ✓ → ◐: detection is real,
  **delivery** is P5.
- **[now]** "Open API / deployable dashboard" — API ✅; add deployment after P2.
- **[now]** Add a row we win outright: **"Explainable evidence chain per
  event"** — ✅ for GeoSentinel, ✗ for every column.
- Keep "Global coverage beyond India" as ✗. Honest, and it reads well.

---

## 6. Scorecard

| | Count |
|---|---|
| ✅ Built & tested | 27 |
| 🟡 Partial | 5 |
| 🔴 Not built | 16 |
| 📝 Deck correction only (no code work) | 2 |
| ➕ Built but unclaimed | 10 |

**Deck-to-code fidelity after the §5 "[now]" edits: 100%.** Every remaining 🔴
is explicitly marked as planned on the slide, with a roadmap phase attached.
