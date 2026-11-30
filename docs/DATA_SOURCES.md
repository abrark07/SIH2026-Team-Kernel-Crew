# Data Sources & Attribution

All data used by GeoSentinel is open and redistributable. Attribution
requirements are met here, in the application footer, and in generated
reports.

| Source | Use | Licence | Attribution |
|---|---|---|---|
| **NASA FIRMS** (VIIRS 375 m, MODIS) | Thermal anomaly detections | Public domain (NASA open data) | "We acknowledge the use of data from NASA's Fire Information for Resource Management System (FIRMS), part of NASA's Earth Science Data and Information System (ESDIS)." |
| **OpenStreetMap** | Industrial infrastructure context | ODbL 1.0 | "© OpenStreetMap contributors" |
| **WorldPop** (1 km UN-adjusted, India 2020) | Population exposure | CC BY 4.0 | "WorldPop (www.worldpop.org), University of Southampton. DOI 10.5258/SOTON/WP00660" |
| **MapTiler / MapLibre** | Basemap and terrain tiles | MapTiler terms; MapLibre BSD-3 | "© MapTiler © OpenStreetMap contributors" |
| **ESA WorldCover** (optional) | Land cover for agri/wildfire split | CC BY 4.0 | "© ESA WorldCover project" |

## Files in this repository

| Path | Contents | Size |
|---|---|---|
| `backend/data/viirs_jan2024_night.csv` | 13,609 VIIRS nighttime detections, India, Jan 2024. Used for validation. | 1.0 MB |
| `backend/data/osm_points.csv` | 1,981 OSM industrial points for India | 170 KB |
| `backend/data/population_grid.npz` | WorldPop aggregated to ~1.85 km, 1,725 × 1,754 cells, 1.38 B people | 2.1 MB |
| `backend/data/landcover_grid.npz` | *Not installed.* Optional ESA WorldCover grid. | — |

## Rebuilding the derived grids

```bash
cd backend
pip install rasterio                       # preprocessing only, not needed at runtime
python scripts/build_population_grid.py --download
```

The script downloads the source raster, clips it to India, block-sums to the
target resolution and writes a compressed NumPy archive with provenance
metadata. It is deterministic: the same input yields the same grid.

## Verification

The population grid is validated against externally known figures before use:

| Location | Grid (25 km radius) | Expected |
|---|---|---|
| Mumbai | 19.47 M | ~20 M metro |
| Delhi | 27.17 M | ~26 M metro |
| Chennai | 10.19 M | ~11 M metro |
| Thar desert | 0.10 M | near-empty |
| National total | 1,380 M | 1.38 B (2020) |

`test_population_grid_matches_known_cities` enforces these bounds in CI.

## A note on the VIIRS sample

`viirs_jan2024_night.csv` is a **filtered extract**, not a complete FIRMS
month: low-confidence detections are absent and nightly counts (217–825,
median 428) are lower than a full national month. Relative comparisons
between classes — which is all the validation uses it for — remain valid;
absolute rates should not be read as national totals. See the Validation &
Findings Report, §1.1.
