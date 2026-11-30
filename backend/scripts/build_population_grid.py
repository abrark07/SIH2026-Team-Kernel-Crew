#!/usr/bin/env python3
"""
Build the compact population grid used by the exposure layer.

Why a preprocessing step at all
-------------------------------
The source raster is a 18 MB GeoTIFF that needs GDAL/rasterio to read.
Carrying that dependency into the API runtime would mean every deployment
needs a geospatial C toolchain, and every event lookup would hit a
windowed raster read. Instead we aggregate once, offline, into a plain
NumPy array that the runtime memory-maps and samples with pure vector
arithmetic. The API has no GDAL dependency and no I/O per event.

Source
------
WorldPop, Global High Resolution Population Denominators, 1 km,
UN-adjusted, India, 2020.  https://www.worldpop.org
Licence: CC BY 4.0.  Attribution is required and is carried in
docs/DATA_SOURCES.md and in the dashboard footer.

Usage
-----
    python scripts/build_population_grid.py --download
    python scripts/build_population_grid.py --input ind_ppp_2020_1km.tif
    python scripts/build_population_grid.py --download --cell-degrees 0.025

Output
------
    backend/data/population_grid.npz
        lat_origin, lon_origin : south-west corner of cell (0, 0)
        cell_degrees           : grid resolution
        counts                 : uint32 [n_lat, n_lon] people per cell
        source, licence, built  : provenance metadata
"""

import argparse
import sys
from pathlib import Path

import numpy as np

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DEFAULT_OUTPUT = DATA_DIR / "population_grid.npz"

WORLDPOP_URL = (
    "https://data.worldpop.org/GIS/Population/Global_2000_2020_1km_UNadj/"
    "2020/IND/ind_ppp_2020_1km_Aggregated_UNadj.tif"
)
SOURCE_NAME = "WorldPop 1km UN-adjusted, India, 2020 (CC BY 4.0)"

# India bounding box, matching the frontend's default analysis extent.
INDIA_BBOX = (68.0, 6.0, 97.5, 37.5)   # west, south, east, north


def download(destination: Path) -> Path:
    """Fetch the source raster if it is not already present."""
    if destination.exists():
        print(f"Using cached raster: {destination} "
              f"({destination.stat().st_size / 1e6:.1f} MB)")
        return destination

    import urllib.request
    destination.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {WORLDPOP_URL}")
    urllib.request.urlretrieve(WORLDPOP_URL, destination)
    print(f"Saved {destination} ({destination.stat().st_size / 1e6:.1f} MB)")
    return destination


def build(raster_path: Path, cell_degrees: float, output: Path) -> None:
    try:
        import rasterio
        from rasterio.windows import from_bounds
    except ImportError:
        sys.exit(
            "rasterio is required for this preprocessing step:\n"
            "    pip install rasterio\n"
            "It is NOT needed to run the API -- only to rebuild the grid."
        )

    west, south, east, north = INDIA_BBOX

    with rasterio.open(raster_path) as src:
        print(f"Source CRS {src.crs}, resolution {src.res}, shape {src.shape}")
        print(f"Source bounds {[round(b, 3) for b in src.bounds]}")
        if src.crs and src.crs.to_epsg() != 4326:
            sys.exit(f"Expected EPSG:4326, got {src.crs}. Reproject first.")

        # CRITICAL: clamp the requested bbox to the raster's own extent
        # before building the window. A window that extends beyond the
        # raster is silently clipped by read(), but window_transform()
        # still describes the *requested* origin -- so the array and its
        # georeferencing disagree. For WorldPop India that is a ~2 degree
        # northward shift, which would place every population lookup in
        # the wrong district.
        west = max(west, src.bounds.left)
        south = max(south, src.bounds.bottom)
        east = min(east, src.bounds.right)
        north = min(north, src.bounds.top)
        print(f"Clamped request to {[round(v, 3) for v in (west, south, east, north)]}")

        window = from_bounds(west, south, east, north, src.transform)
        data = src.read(1, window=window, masked=True)
        transform = src.window_transform(window)
        source_cell = abs(transform.a)

    # WorldPop uses a large negative nodata for ocean / no-data.
    values = np.asarray(data.filled(0.0), dtype=np.float64)
    values[values < 0] = 0.0
    print(f"Clipped to India: {values.shape}, total population "
          f"{values.sum() / 1e6:.1f} million")

    factor = int(round(cell_degrees / source_cell))
    if factor < 1:
        sys.exit(f"cell-degrees {cell_degrees} is finer than the source "
                 f"resolution {source_cell:.6f}")
    effective_cell = source_cell * factor
    print(f"Aggregating {factor}x{factor} source cells -> "
          f"{effective_cell:.6f} deg (~{effective_cell * 111:.2f} km)")

    # Trim to a whole number of blocks, then block-sum. Population is an
    # extensive quantity, so summation -- not averaging -- is correct.
    rows = (values.shape[0] // factor) * factor
    cols = (values.shape[1] // factor) * factor
    trimmed = values[:rows, :cols]
    blocked = trimmed.reshape(rows // factor, factor, cols // factor, factor)
    aggregated = blocked.sum(axis=(1, 3))

    # Raster row 0 is the NORTH edge; flip so row 0 is the SOUTH edge and
    # the array indexes naturally by increasing latitude.
    aggregated = np.flipud(aggregated)

    # transform.f is the NORTH edge of the window; the array was flipped
    # so row 0 is now the south edge of the trimmed region.
    lon_origin = transform.c
    lat_origin = transform.f - rows * source_cell

    counts = np.rint(aggregated).astype(np.uint32)

    output.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        output,
        counts=counts,
        lat_origin=np.float64(lat_origin),
        lon_origin=np.float64(lon_origin),
        cell_degrees=np.float64(effective_cell),
        source=SOURCE_NAME,
        licence="CC BY 4.0",
        built=np.datetime64("now").astype(str),
    )

    print(f"\nWrote {output}")
    print(f"  grid        {counts.shape[0]} x {counts.shape[1]} cells")
    print(f"  origin      lat {lat_origin:.5f}, lon {lon_origin:.5f}")
    print(f"  cell        {effective_cell:.6f} deg")
    print(f"  extent      lat {lat_origin:.3f} to "
          f"{lat_origin + counts.shape[0] * effective_cell:.3f}, "
          f"lon {lon_origin:.3f} to "
          f"{lon_origin + counts.shape[1] * effective_cell:.3f}")
    print(f"  population  {counts.sum() / 1e6:.1f} million")
    print(f"  file size   {output.stat().st_size / 1e6:.2f} MB")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--download", action="store_true",
                        help="fetch the WorldPop raster automatically")
    source.add_argument("--input", type=Path, help="path to a local GeoTIFF")
    parser.add_argument("--cell-degrees", type=float, default=0.0166667,
                        help="output grid resolution (default ~1.85 km)")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--cache", type=Path,
                        default=Path("/tmp/worldpop_ind_1km.tif"),
                        help="where to cache the downloaded raster")
    args = parser.parse_args()

    raster = download(args.cache) if args.download else args.input
    if not Path(raster).exists():
        sys.exit(f"Raster not found: {raster}")
    build(Path(raster), args.cell_degrees, args.output)


if __name__ == "__main__":
    main()
