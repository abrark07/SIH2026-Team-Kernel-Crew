"""
Exposure layer: how many people, and what land cover, are at risk.

This is the third axis of the GeoSentinel model. Identity says what a
thermal source is; behaviour says whether it is acting normally; exposure
says what happens if it goes wrong. Two identical wildfires -- one in
uninhabited forest, one two kilometres from a town -- must not rank the
same, and only this layer can tell them apart.

Why a precomputed grid rather than a raster at runtime
------------------------------------------------------
The source population raster needs GDAL/rasterio to read. Carrying that
into the API runtime would mean every deployment needs a geospatial C
toolchain and every event would trigger a windowed raster read. Instead
``scripts/build_population_grid.py`` aggregates the raster once, offline,
into a 2 MB NumPy array. The runtime loads it once and samples it with
pure vector arithmetic: no GDAL, no I/O per event, no network.

Data source
-----------
WorldPop, Global High Resolution Population Denominators, 1 km,
UN-adjusted, India 2020. Licence CC BY 4.0. See docs/DATA_SOURCES.md.

Graceful absence
----------------
If no grid is installed, ``population_nearby`` is ``None`` -- never zero,
never estimated -- and the priority weights are renormalised across the
remaining five components so the ranking stays meaningful.
"""

import logging
from pathlib import Path

import numpy as np
import pandas as pd

from .config import (
    EXPOSURE_RADIUS_KM,
    POPULATION_BANDS,
    POPULATION_SATURATION,
)

logger = logging.getLogger(__name__)

DEFAULT_GRID_PATH = Path(__file__).resolve().parents[2] / "data" / "population_grid.npz"

# Land-cover classes the subtype layer understands. Supplied by an
# optional land-cover grid built the same way as the population grid.
LAND_COVER_CLASSES = {
    10: "forest", 20: "shrubland", 30: "grassland", 40: "cropland",
    50: "built-up", 60: "bare", 70: "snow", 80: "water",
    90: "wetland", 95: "mangrove", 100: "moss",
}

_KM_PER_DEGREE_LAT = 111.32


def population_band(value):
    """Human-readable exposure band for a population count."""
    if value is None:
        return None
    band = POPULATION_BANDS[0][1]
    for threshold, label in POPULATION_BANDS:
        if value >= threshold:
            band = label
    return band


class PopulationGrid:
    """
    A regular lat/lon grid of population counts, sampled by radius.

    The grid is stored south-up (row 0 is the southern edge) so that
    increasing row index means increasing latitude, which keeps the
    index arithmetic obvious.
    """

    def __init__(self, path=None):
        self.path = Path(path) if path else DEFAULT_GRID_PATH
        self.available = False
        self.counts = None
        self.source = None

        if not self.path.exists():
            logger.warning(
                "Population grid not found at %s. Exposure scoring is disabled; "
                "population_nearby will be null. Build it with "
                "scripts/build_population_grid.py --download",
                self.path,
            )
            return

        try:
            data = np.load(self.path, allow_pickle=True)
            self.counts = data["counts"]
            self.lat_origin = float(data["lat_origin"])
            self.lon_origin = float(data["lon_origin"])
            self.cell = float(data["cell_degrees"])
            self.source = str(data["source"]) if "source" in data else "unknown"
            self.available = True
            logger.info(
                "Population grid loaded: %d x %d cells at %.5f deg, %.0fM people (%s)",
                self.counts.shape[0], self.counts.shape[1], self.cell,
                self.counts.sum() / 1e6, self.source,
            )
        except Exception as exc:  # noqa: BLE001 - degrade, never crash ingest
            logger.error("Population grid at %s could not be read: %s", self.path, exc)

    def population_within(self, latitude, longitude, radius_km=EXPOSURE_RADIUS_KM):
        """
        Sum population within *radius_km* of a point.

        Uses a latitude-corrected bounding box in grid space. At India's
        latitudes a box rather than a true circle over-counts by roughly
        27% at the corners; that bias is uniform across events, so it
        does not distort the *ranking*, and it keeps the lookup to a
        single array slice. Documented rather than hidden.
        """
        if not self.available or latitude is None or longitude is None:
            return None
        if np.isnan(latitude) or np.isnan(longitude):
            return None

        delta_lat = radius_km / _KM_PER_DEGREE_LAT
        cos_lat = max(np.cos(np.radians(latitude)), 0.1)
        delta_lon = radius_km / (_KM_PER_DEGREE_LAT * cos_lat)

        row_start = int((latitude - delta_lat - self.lat_origin) / self.cell)
        row_end = int((latitude + delta_lat - self.lat_origin) / self.cell) + 1
        col_start = int((longitude - delta_lon - self.lon_origin) / self.cell)
        col_end = int((longitude + delta_lon - self.lon_origin) / self.cell) + 1

        rows, cols = self.counts.shape
        row_start, row_end = max(row_start, 0), min(row_end, rows)
        col_start, col_end = max(col_start, 0), min(col_end, cols)

        if row_start >= row_end or col_start >= col_end:
            return None      # outside grid coverage: unknown, not zero

        return int(self.counts[row_start:row_end, col_start:col_end].sum())


class LandCoverGrid:
    """
    Optional land-cover grid, built exactly like the population grid.

    Used by the subtype layer to separate agricultural burning (cropland)
    from wildfire (forest/shrubland). Absent by default; the subtype layer
    already handles ``land_cover is None``.
    """

    def __init__(self, path=None):
        self.path = Path(path) if path else (
            Path(__file__).resolve().parents[2] / "data" / "landcover_grid.npz"
        )
        self.available = False

        if not self.path.exists():
            logger.info(
                "Land-cover grid not installed (%s); agricultural-vs-wildfire "
                "separation will rely on seasonality and burst pattern alone.",
                self.path.name,
            )
            return
        try:
            data = np.load(self.path, allow_pickle=True)
            self.classes = data["classes"]
            self.lat_origin = float(data["lat_origin"])
            self.lon_origin = float(data["lon_origin"])
            self.cell = float(data["cell_degrees"])
            self.available = True
            logger.info("Land-cover grid loaded: %s", self.classes.shape)
        except Exception as exc:  # noqa: BLE001
            logger.error("Land-cover grid could not be read: %s", exc)

    def land_cover_at(self, latitude, longitude):
        if not self.available or latitude is None or longitude is None:
            return None
        row = int((latitude - self.lat_origin) / self.cell)
        col = int((longitude - self.lon_origin) / self.cell)
        if not (0 <= row < self.classes.shape[0] and 0 <= col < self.classes.shape[1]):
            return None
        return LAND_COVER_CLASSES.get(int(self.classes[row, col]))


# Module-level singletons: the grids are read-only and loading them per
# request would dominate the runtime.
_population_grid = None
_land_cover_grid = None


def get_population_grid():
    global _population_grid
    if _population_grid is None:
        _population_grid = PopulationGrid()
    return _population_grid


def get_land_cover_grid():
    global _land_cover_grid
    if _land_cover_grid is None:
        _land_cover_grid = LandCoverGrid()
    return _land_cover_grid


def population_component(values):
    """
    Normalise population counts to a 0-1 priority component.

    Log scaling, because exposure is heavy-tailed: a refinery beside
    Mumbai and one beside a district town differ by three orders of
    magnitude, and a linear component would make every non-metro event
    indistinguishable from zero.
    """
    counts = pd.Series(values).astype(float).fillna(0.0).clip(lower=0).to_numpy()
    scaled = np.log1p(counts) / np.log1p(POPULATION_SATURATION)
    return np.clip(scaled, 0.0, 1.0)


def apply_exposure(events_df, radius_km=EXPOSURE_RADIUS_KM):
    """
    Attach population_nearby, population_band, exposure_radius_km and
    land_cover to every event.
    """
    df = events_df.copy()
    if len(df) == 0:
        return df

    grid = get_population_grid()
    land_cover = get_land_cover_grid()

    latitudes = df["centroid_lat"].to_numpy()
    longitudes = df["centroid_lon"].to_numpy()

    df["population_nearby"] = [
        grid.population_within(lat, lon, radius_km)
        for lat, lon in zip(latitudes, longitudes)
    ]
    df["population_band"] = [population_band(v) for v in df["population_nearby"]]
    df["exposure_radius_km"] = radius_km
    df["population_source"] = grid.source if grid.available else None
    df["land_cover"] = [
        land_cover.land_cover_at(lat, lon)
        for lat, lon in zip(latitudes, longitudes)
    ]

    if grid.available:
        known = df["population_nearby"].notna()
        logger.info(
            "Exposure: %d of %d events located in the population grid, "
            "max %s people within %.0f km",
            int(known.sum()), len(df),
            f"{int(df['population_nearby'].max()):,}" if known.any() else "n/a",
            radius_km,
        )
    return df
