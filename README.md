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

Open the dashboard and press **Run live analysis**. Without a completed run the
UI shows clearly-labelled demonstration data; it never presents fabricated
numbers as satellite observations.

### Keys you need

| Key | Where | Free? |
|---|---|---|
| `FIRMS_MAP_KEY` | [firms.modaps.eosdis.nasa.gov](https://firms.modaps.eosdis.nasa.gov/api/map_key/) | yes |
| `VITE_MAPTILER_KEY` | [cloud.maptiler.com](https://cloud.maptiler.com/account/keys/) | yes |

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
| [`docs/CHANGELOG.md`](docs/CHANGELOG.md) | What changed, when, and which alignment rows it moved |

## Tests

```bash
cd backend  && python -m pytest tests/ -q     # ML + API, incl. end-to-end chain
cd frontend && npm test                       # UI rendering against live-shaped data
```

Both suites run in CI on every push — see `.github/workflows/ci.yml`.

## Current limitations

We would rather state these than have them found for us.

- **In-memory storage.** Analysis runs and events do not survive a backend
  restart. PostGIS is the intended replacement and is isolated to
  `backend/app/repositories/`.
- **No population-at-risk weighting.** It needs a gridded population raster
  (WorldPop / GHS-POP). Until then `population_nearby` is `null`, not estimated.
- **Thin OSM coverage.** ~2,000 industrial points for all of India limits
  facility attribution for transient events.
- **Near-real-time feed.** The default FIRMS source has a short retention
  window; multi-month persistence baselines need the science-quality archive.
- **No alerting channel yet.** WhatsApp/SMS dispatch is designed but not built.

## Team

Kernel Crew — Smart India Hackathon 2026.
