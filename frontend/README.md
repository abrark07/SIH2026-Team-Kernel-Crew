# GeoSentinel Frontend

React + Vite dashboard for the GeoSentinel thermal-intelligence API.

## Quick start

```bash
npm install
cp .env.example .env     # add your VITE_MAPTILER_KEY
npm run dev              # -> http://localhost:5173
```

The backend must be running at `VITE_API_BASE_URL` (default
`http://localhost:8000`). Without a completed analysis run the dashboard falls
back to demonstration data and labels it as such on every view.

## Environment

| Variable | Required | Notes |
|---|---|---|
| `VITE_API_BASE_URL` | no | Defaults to `http://localhost:8000` |
| `VITE_MAPTILER_KEY` | for the map | Free key at [cloud.maptiler.com](https://cloud.maptiler.com/account/keys/). Without it the map panel explains what is missing instead of rendering blank. |
| `VITE_API_KEY` | no | Only if the API is put behind auth |

## Structure

```
src/
  api/
    client.js         axios instance + resolved base URL
    hotspots.js       API client; adaptFeature() is the ONLY place the
                      backend contract is translated for the UI
  hooks/
    useGeoSentinel.js shared data layer: events, summary, run + poll
  components/
    ThermalMap.jsx    MapLibre overlay, filters, heatmap, popups
    PriorityWatchlist.jsx
  pages/
    Dashboard.jsx     map + watchlist + run control
    ListView.jsx      ranked, filterable table
    FacilityDetail.jsx evidence chains + priority breakdown
  data/
    classificationStyle.js  source type: Industrial / Natural Fire / Uncertain
    behaviorStyle.js        behaviour: Normal / Elevated / Abnormal
    format.js               null-safe formatters
    demoHotspots.js         fallback data, same shape as the live adapter
  test/                     Vitest + Testing Library
```

### Two separate axes

Earlier versions used "Anomaly" for both a *source type* and a *deviation
level*, which conflated two independent things. They are now distinct:

- **Classification** — what the source is: Industrial, Natural Fire, Uncertain.
- **Behaviour status** — how it is behaving: Normal, Elevated, Abnormal.

A refinery is Industrial whether it is behaving Normally or Abnormally.

### Null safety is not optional

Live API responses legitimately contain nulls — `population_nearby` has no data
source yet, and some events carry no brightness or FRP. Every display path goes
through `src/data/format.js`, which renders an em dash for a missing value
rather than throwing. An unguarded `population.toLocaleString()` is what used to
white-screen the dashboard the moment real backend data arrived;
`src/test/ui.test.jsx` guards against that regression.

## Scripts

| Command | Does |
|---|---|
| `npm run dev` | Dev server with HMR |
| `npm run build` | Production build |
| `npm run preview` | Serve the production build |
| `npm run lint` | ESLint |
| `npm test` | Vitest UI tests |
