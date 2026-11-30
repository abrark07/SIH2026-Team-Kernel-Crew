# GeoSentinel

**AI-based detection and classification of industrial fires and persistent
thermal sources using NASA FIRMS, OpenStreetMap and satellite data.**

Smart India Hackathon 2026 &middot; Problem Statement **26162** &middot;
Disaster Management &middot; Team **Kernel Crew** (ID 141733)

---

## The problem

NASA FIRMS tells you *something* is hot. It does not tell you *what* it is.
A steel plant, a gas flare, a brick kiln, a forest fire and a stubble burn all
arrive as identical thermal pixels. Disaster-management and industrial-safety
teams are left triaging an undifferentiated feed.

GeoSentinel separates them, scores how far each source is deviating from its own
normal behaviour, and ranks what deserves attention first — with the reasoning
attached to every call.

## What it does

| | |
|---|---|
| **Classifies** | Industrial / Natural Fire / Uncertain, from thermal persistence, spatial dynamics and OSM infrastructure context |
| **Detects anomalies** | Isolation Forest over behavioural features; Normal / Elevated / Abnormal |
| **Prioritises** | Transparent 0–10 composite with a per-component breakdown |
| **Explains** | Every classification and every anomaly flag carries a human-readable evidence chain |
| **Maps** | Interactive GIS overlay with filtering and a density heatmap |

## Quick start

Two terminals.

```bash
# 1. Backend
cd backend
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                              # add your FIRMS_MAP_KEY
uvicorn app.main:app --reload                     # -> http://localhost:8000/docs
```

```bash
# 2. Frontend
cd frontend
npm install
cp .env.example .env                              # add your VITE_MAPTILER_KEY
npm run dev                                       # -> http://localhost:5173
```

Open the dashboard, press **Run analysis**, and run it on the bundled dataset.

### No API keys are required

The repository ships **13,609 real NASA FIRMS VIIRS detections** (India,
January 2024) — the same data the classifier was validated against. The
entire system, including alerts and PDF reports, runs offline against it, and
a demo run reproduces the published accuracy figures exactly.

Keys are optional enhancements:

| Key | Adds | Without it |
|---|---|---|
| `VITE_MAPTILER_KEY` | Satellite imagery and terrain | Schematic basemap; all detections, filters and analysis still live |
| `FIRMS_MAP_KEY` | Live queries for any date range | The bundled dataset is used |

See [`docs/DEMO_WALKTHROUGH.md`](docs/DEMO_WALKTHROUGH.md) for the full run,
screen by screen.

## How it works

```
NASA FIRMS (VIIRS nighttime)
        |
        v
  preprocessing          night filter, cross-sensor column normalisation
        |
  event formation        daily complete-linkage + 3-day temporal union-find
        |
  feature engineering    11 frozen behaviour features + spread dynamics
        |
  OSM + burst context    nearest industrial entity; co-located siblings
        |
  behaviour model        FROZEN RobustScaler + KMeans(k=2)
        |
        +--> anomaly strength      Isolation Forest -> Normal/Elevated/Abnormal
        +--> domain decision       Industrial / Natural Fire / Uncertain
        +--> priority scoring      transparent weighted composite, 0-10
        |
        v
  FastAPI  ->  GeoJSON  ->  React + MapLibre dashboard
```

The modelling decisions, and which parts are frozen versus extensions, are
documented in **[`backend/app/ML/README.md`](backend/app/ML/README.md)**.

## Repository layout

```
backend/     FastAPI service + the ML pipeline   (see backend/README.md)
frontend/    React + Vite + MapLibre dashboard   (see frontend/README.md)
docs/        Ideation, deck alignment, roadmap, changelog
```

## Project documentation

| Document | What it is for |
|---|---|
| [`docs/IDEATION.md`](docs/IDEATION.md) | What GeoSentinel is and why it is shaped this way — the three-axis model, users, design principles, demo narrative |
| [`docs/ALIGNMENT.md`](docs/ALIGNMENT.md) | Three-way traceability: problem statement ↔ pitch deck ↔ code. **No claim enters the deck until its row here reads ✅.** |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Dependency-ordered phases P0–P6, with acceptance criteria and the progress flow |
| [`docs/TECHNICAL_DESIGN.md`](docs/TECHNICAL_DESIGN.md) | Architecture, algorithms, data layer, API, deployment, limitations |
| [`docs/VALIDATION.md`](docs/VALIDATION.md) | **Empirical validation against NASA FIRMS' own `type` label** — measured accuracy, calibration sweeps, and the hypotheses the data refuted |
| [`docs/DECISION_LOG.md`](docs/DECISION_LOG.md) | Architecture Decision Records, including decisions reversed by evidence |
| [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md) | Provenance, licensing and attribution for every dataset |
| [`docs/CHANGELOG.md`](docs/CHANGELOG.md) | What changed, when, and which alignment rows it moved |
| [`docs/DEMO_WALKTHROUGH.md`](docs/DEMO_WALKTHROUGH.md) | The running prototype, screen by screen, captured from a real browser session |
| [`docs/pdf/`](docs/pdf) | The above, rendered as print-quality PDFs |

## Tests

```bash
cd backend  && python -m pytest tests/ -q     # ML + API, incl. end-to-end chain
cd frontend && npm test                       # UI rendering against live-shaped data
```

Both suites run in CI on every push — see `.github/workflows/ci.yml`.

## Measured performance

Validated against NASA FIRMS' own `type` field over 13,609 real VIIRS
detections (India, January 2024). Full method and caveats in
[`docs/VALIDATION.md`](docs/VALIDATION.md).

| Metric | Inherited rule | Current | Δ |
|---|---|---|---|
| Industrial precision | 48.57% | **72.73%** | +24.2 pts |
| Industrial recall | 11.38% | **19.12%** | +7.7 pts |
| F1 | 18.44% | **30.28%** | +11.8 pts |
| False positives | 126 | **67** | −47% |

Throughput: 13,609 detections → 4,893 classified events in **13.6 s**.
`POST /analysis/run` accepts in **37 ms**; `/health` answers in **1 ms**
during pipeline execution.

## Current limitations

We would rather state these than have them found for us.

- **Recall is intentionally low (19.1%).** Conservative by design for an
  alerting product; everything not confidently industrial routes to
  `Uncertain` rather than being guessed.
- **Sub-pixel flare detection does not work on the 375 m I-band product.**
  We tested the TI4−TI5 contrast hypothesis and it was refuted — vegetation
  fires show *higher* contrast. Retained as a diagnostic only. Real
  sub-pixel retrieval needs the 750 m M-band VNF product.
- **Subtype accuracy is unmeasured.** No labelled subtype ground truth exists
  for India; every subtype ships an explicit confidence.
- **Thin OSM coverage.** 1,981 industrial points for all of India bounds
  facility attribution. The single highest-leverage data improvement.
- **Single-month validation.** January captures rabi stubble burning but not
  the summer forest-fire peak, so seasonal thresholds are provisional.
- **Reference label is partly circular.** FIRMS derives `type 2` from its own
  persistence mask; we quantify and disclose what this validation can and
  cannot establish.
- **Global coverage is not claimed.** Thresholds and OSM vocabulary are
  India-specific.

## Team

Kernel Crew — Smart India Hackathon 2026.
