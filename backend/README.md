# GeoSentinel Backend

FastAPI service that fetches NASA FIRMS thermal detections, classifies them
with the ML pipeline in `app/ML/`, and serves the results as GeoJSON.

## Quick start

```bash
cd backend
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                              # then add your FIRMS_MAP_KEY
uvicorn app.main:app --reload
```

Interactive API docs: <http://localhost:8000/docs>

## Request flow

```
POST /api/v1/analysis/run          -> 202 + run_id   (returns immediately)
       |
       +-- background task: FIRMS fetch -> ML pipeline -> EventRepository
       |
GET  /api/v1/analysis/runs/{id}    -> queued | fetching | running | completed | failed
GET  /api/v1/events                -> GeoJSON FeatureCollection of classified events
GET  /api/v1/events/{event_id}     -> full detail + evidence chains
GET  /api/v1/dashboard/summary     -> aggregate statistics
GET  /api/v1/health                -> service + dependency readiness
```

The pipeline is CPU-bound pandas/scikit-learn work, so it is dispatched with
`asyncio.to_thread`. Running it inline would freeze every other request for the
duration of the analysis.

## Architecture

```
app/
  main.py               app factory, CORS, lifespan readiness checks
  core/
    config.py           settings from .env (FIRMS_MAP_KEY never logged)
    dependencies.py     process-wide singletons -- see note below
  api/routes/           thin HTTP layer, no business logic
  services/             orchestration: FIRMS, analysis, events, dashboard
  repositories/         data access (in-memory; swap for PostGIS here)
  schemas/              Pydantic request/response contracts
  ML/                   the frozen pipeline -- see app/ML/README.md
  data/osm_points.csv   OSM industrial context
tests/                  pytest suite
```

**On `core/dependencies.py`:** every router used to construct its own
repository instance, so the analysis router wrote results into one
`EventRepository` while the events router read from a different, permanently
empty one. `GET /events` could therefore never return anything. All wiring now
goes through the singleton factories in that module. `tests/test_api.py`
contains a regression test for exactly this.

## Configuration

| Variable | Required | Notes |
|---|---|---|
| `FIRMS_MAP_KEY` | **yes** | `/analysis/run` returns 503 without it. [Get one here](https://firms.modaps.eosdis.nasa.gov/api/map_key/) |
| `FIRMS_SOURCE` | no | Default `VIIRS_NOAA21_NRT`. MODIS sources are auto-normalised but coarser. |
| `FIRMS_TIMEOUT_SECONDS` | no | Default 30 |
| `MAX_ANALYSIS_DAYS` | no | Default 90. Guards against an accidental multi-year India-wide request. |
| `CORS_ORIGINS` | no | Comma-separated |

## OSM context dataset

`data/osm_points.csv` supplies the industrial infrastructure used to attribute
events to facilities. Required columns: `latitude`, `longitude`, `industrial`,
`landuse`, `power`, `man_made`.

If the file is missing the service logs a startup warning and the pipeline
degrades gracefully to thermal/temporal reasoning only — transient events then
fall through to `Uncertain` rather than being elevated to `Industrial`.

The committed file holds ~2,000 points for all of India, which is thin.
Expanding it is the single highest-leverage data improvement available.

## Tests

```bash
cd backend
python -m pytest tests/ -q
```

`tests/test_ml_pipeline.py` covers the model contract, including a proof that
the event-formation scalability optimisation is lossless rather than
approximate. `tests/test_api.py` walks the full
`POST /analysis/run -> GET /events -> GET /dashboard/summary` chain.

## Known limitations

- **Storage is in-memory.** Runs and events do not survive a restart. PostGIS
  is the intended replacement; only `repositories/` changes.
- **NRT vs archive.** The default FIRMS source is near-real-time with a short
  retention window, while the persistence model reasons over multi-week
  behaviour. Long-baseline analysis needs the science-quality archive endpoint.
- **No population weighting.** See `app/ML/scoring.py` — `population_nearby` is
  emitted as `null` rather than estimated, pending a gridded population raster.
