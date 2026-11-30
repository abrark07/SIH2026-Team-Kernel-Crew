"""Build a blinded visual ground-truth review sheet for GeoSentinel events.

Why this exists
---------------
The classifier is validated against the FIRMS ``type`` field, which is itself a
model output.  Agreement with FIRMS tells us we reproduce NASA's persistence
mask; it does not tell us whether a thermal source is really an industrial
facility.  The only way to establish that is to look.

This script takes pipeline events, fetches high-resolution daytime satellite
imagery centred on each event, and composites a **blinded** contact sheet: the
reviewer cannot tell which chips are "unmapped register candidates" and which
are OSM-attributed controls.  Verdicts are typed into a CSV; a separate key
file is joined afterwards to compute the hit rate.

Blinding matters.  An unblinded reviewer who knows a chip is a register
candidate will find a kiln in a ploughed field.  The control chips (events we
already matched to a mapped OSM facility) give the review a measurable
false-positive floor: if the reviewer scores controls at 90% and candidates at
85%, the candidate rate is credible.  If controls also come out at 50%, the
reviewer -- not the classifier -- is the problem.

Imagery: Esri World Imagery (Esri, Maxar, Earthstar Geographics and the GIS
User Community).  Used here for manual visual verification only; no imagery is
redistributed with the repository or used as model input.

Usage
-----
    python scripts/build_groundtruth_sheet.py \
        --candidates /tmp/register_candidates.csv \
        --controls   /tmp/control_mapped.csv \
        --out-dir    docs/groundtruth \
        --n-candidates 24 --n-controls 12
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests
from PIL import Image, ImageDraw, ImageFont

TILE_URL = (
    "https://services.arcgisonline.com/ArcGIS/rest/services/"
    "World_Imagery/MapServer/tile/{z}/{y}/{x}"
)
ATTRIBUTION = "Imagery: Esri, Maxar, Earthstar Geographics, and the GIS User Community"
TILE_PX = 256
ZOOM = 16            # ~2.4 m/px at 20 deg N -- brick kilns (~120 m) clearly resolved
MOSAIC = 3           # 3x3 tiles -> ~1.7 km across, covers the largest event diameters
CHIP_PX = 320        # downsampled chip edge on the contact sheet
COLS = 6
USER_AGENT = "GeoSentinel-SIH2026/1.0 (manual ground-truth review; contact: team Kernel Crew)"


# --------------------------------------------------------------------------- #
# Web Mercator tile maths
# --------------------------------------------------------------------------- #
def deg_to_tile_frac(lat: float, lon: float, z: int) -> tuple[float, float]:
    """Fractional XYZ tile coordinates for a lat/lon at zoom ``z``."""
    lat = max(min(lat, 85.05112878), -85.05112878)
    n = 2.0 ** z
    x = (lon + 180.0) / 360.0 * n
    lat_rad = math.radians(lat)
    y = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n
    return x, y


def metres_per_pixel(lat: float, z: int) -> float:
    return 156543.03392 * math.cos(math.radians(lat)) / (2.0 ** z)


# --------------------------------------------------------------------------- #
# Tile fetching (disk-cached, so reruns are free and the sheet is resumable)
# --------------------------------------------------------------------------- #
class TileCache:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        self.hits = 0
        self.misses = 0
        self.failures = 0

    def path_for(self, z: int, x: int, y: int) -> Path:
        return self.root / f"{z}_{x}_{y}.jpg"

    def get(self, z: int, x: int, y: int, retries: int = 2) -> Image.Image | None:
        path = self.path_for(z, x, y)
        if path.exists() and path.stat().st_size > 0:
            self.hits += 1
            try:
                return Image.open(path).convert("RGB")
            except Exception:
                path.unlink(missing_ok=True)
        url = TILE_URL.format(z=z, x=x, y=y)
        for attempt in range(retries + 1):
            try:
                resp = self.session.get(url, timeout=12)
                if resp.status_code == 200 and len(resp.content) > 500:
                    path.write_bytes(resp.content)
                    self.misses += 1
                    return Image.open(path).convert("RGB")
            except Exception:
                pass
            if attempt < retries:
                time.sleep(0.4 * (attempt + 1))
        self.failures += 1
        return None


def fetch_chip(cache: TileCache, lat: float, lon: float, z: int = ZOOM,
               mosaic: int = MOSAIC) -> tuple[Image.Image | None, float]:
    """Return an imagery chip centred exactly on (lat, lon), and its m/px."""
    fx, fy = deg_to_tile_frac(lat, lon, z)
    cx, cy = int(fx), int(fy)
    half = mosaic // 2
    canvas = Image.new("RGB", (TILE_PX * mosaic, TILE_PX * mosaic), (24, 26, 32))
    got_any = False
    jobs = [
        (dx, dy)
        for dy in range(-half, half + 1)
        for dx in range(-half, half + 1)
    ]

    def _one(job):
        dx, dy = job
        return job, cache.get(z, cx + dx, cy + dy)

    with ThreadPoolExecutor(max_workers=6) as pool:
        for (dx, dy), tile in pool.map(_one, jobs):
            if tile is None:
                continue
            got_any = True
            canvas.paste(tile, ((dx + half) * TILE_PX, (dy + half) * TILE_PX))

    if not got_any:
        return None, metres_per_pixel(lat, z)

    # Re-centre: the event sits at the fractional offset inside its own tile.
    px = (half + (fx - cx)) * TILE_PX
    py = (half + (fy - cy)) * TILE_PX
    side = TILE_PX * (mosaic - 1)          # keep a full tile of margin
    left = int(px - side / 2)
    top = int(py - side / 2)
    chip = canvas.crop((left, top, left + side, top + side))
    return chip, metres_per_pixel(lat, z)


# --------------------------------------------------------------------------- #
# Chip annotation
# --------------------------------------------------------------------------- #
def _font(size: int) -> ImageFont.ImageFont:
    for name in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def annotate(chip: Image.Image, chip_id: str, mpp: float, size: int = CHIP_PX) -> Image.Image:
    """Downsample a chip and draw the blinded id, crosshair and a scale bar."""
    scale = chip.width / size
    out = chip.resize((size, size), Image.LANCZOS)
    d = ImageDraw.Draw(out, "RGBA")
    c = size // 2

    # crosshair with a gap so the target itself is never occluded
    arm, gap = size // 9, size // 26
    for colour, width in (((0, 0, 0, 160), 3), ((255, 255, 70, 235), 1)):
        d.line([(c - arm, c), (c - gap, c)], fill=colour, width=width)
        d.line([(c + gap, c), (c + arm, c)], fill=colour, width=width)
        d.line([(c, c - arm), (c, c - gap)], fill=colour, width=width)
        d.line([(c, c + gap), (c, c + arm)], fill=colour, width=width)

    # scale bar: nearest round number of metres to a quarter of the chip
    mpp_out = mpp * scale
    target_m = mpp_out * size * 0.28
    nice = min([50, 100, 200, 250, 500, 1000], key=lambda v: abs(v - target_m))
    bar_px = int(nice / mpp_out)
    bx, by = 10, size - 16
    d.rectangle([bx - 4, by - 12, bx + bar_px + 46, by + 7], fill=(0, 0, 0, 150))
    d.line([(bx, by), (bx + bar_px, by)], fill=(255, 255, 255, 240), width=3)
    d.line([(bx, by - 4), (bx, by + 4)], fill=(255, 255, 255, 240), width=3)
    d.line([(bx + bar_px, by - 4), (bx + bar_px, by + 4)], fill=(255, 255, 255, 240), width=3)
    d.text((bx + bar_px + 7, by - 9), f"{nice} m", font=_font(12), fill=(255, 255, 255, 245))

    # blinded id
    f = _font(16)
    d.rectangle([0, 0, 62, 24], fill=(0, 0, 0, 165))
    d.text((7, 3), chip_id, font=f, fill=(255, 255, 255, 250))
    d.rectangle([0, 0, size - 1, size - 1], outline=(90, 96, 110, 255), width=1)
    return out


def build_sheet(chips: list[tuple[str, Image.Image]], page: int, pages: int,
                cols: int = COLS) -> Image.Image:
    pad, header, footer, label_h = 12, 56, 30, 0
    rows = math.ceil(len(chips) / cols)
    w = pad + cols * (CHIP_PX + pad)
    h = header + rows * (CHIP_PX + pad + label_h) + footer
    sheet = Image.new("RGB", (w, h), (18, 20, 25))
    d = ImageDraw.Draw(sheet)
    d.text((pad, 12), "GeoSentinel - blinded visual ground-truth review", font=_font(20),
           fill=(240, 242, 248))
    d.text((pad, 35), f"Page {page} of {pages}   |   zoom {ZOOM}   |   "
                      f"crosshair = VIIRS event centroid   |   {ATTRIBUTION}",
           font=_font(12), fill=(150, 157, 172))
    for i, (chip_id, chip) in enumerate(chips):
        r, c = divmod(i, cols)
        sheet.paste(chip, (pad + c * (CHIP_PX + pad), header + r * (CHIP_PX + pad)))
    d.text((pad, h - 22),
           "For each id record: industrial_visible (y/n/unclear), feature_type, notes. "
           "Do not guess - 'unclear' is a valid and useful verdict.",
           font=_font(12), fill=(150, 157, 172))
    return sheet


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--candidates", required=True, type=Path)
    ap.add_argument("--controls", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--cache-dir", type=Path, default=Path(".tile_cache"))
    ap.add_argument("--n-candidates", type=int, default=24)
    ap.add_argument("--n-controls", type=int, default=12)
    ap.add_argument("--seed", type=int, default=20262026)
    args = ap.parse_args()

    out = args.out_dir
    (out / "chips").mkdir(parents=True, exist_ok=True)

    cand = pd.read_csv(args.candidates).head(args.n_candidates).copy()
    ctrl = pd.read_csv(args.controls).head(args.n_controls).copy()
    cand["_arm"] = "register_candidate"
    ctrl["_arm"] = "osm_control"
    pool = pd.concat([cand, ctrl], ignore_index=True)

    rng = random.Random(args.seed)
    order = list(range(len(pool)))
    rng.shuffle(order)

    cache = TileCache(args.cache_dir)
    key_rows, chips, missing = [], [], []

    print(f"fetching imagery for {len(order)} sites at zoom {ZOOM} "
          f"({MOSAIC}x{MOSAIC} tiles each)...", flush=True)
    for n, idx in enumerate(order, start=1):
        row = pool.iloc[idx]
        chip_id = f"S{n:03d}"
        lat, lon = float(row["centroid_lat"]), float(row["centroid_lon"])
        chip, mpp = fetch_chip(cache, lat, lon)
        if chip is None:
            missing.append(chip_id)
        else:
            img = annotate(chip, chip_id, mpp)
            img.save(out / "chips" / f"{chip_id}.png")
            chips.append((chip_id, img))
        key_rows.append({
            "chip_id": chip_id,
            "arm": row["_arm"],
            "event_id": row.get("event_id", ""),
            "lat": round(lat, 5),
            "lon": round(lon, 5),
            "active_days": row.get("active_days", ""),
            "duration_days": row.get("duration_days", ""),
            "max_frp": row.get("max_frp", ""),
            "mean_bright_ti5": row.get("mean_bright_ti5", ""),
            "spatial_diameter_km": row.get("spatial_diameter_km", ""),
            "subtype": row.get("subtype", ""),
            "priority_score": row.get("priority_score", ""),
            "imagery_ok": chip is not None,
        })
        if n % 6 == 0 or n == len(order):
            print(f"  {n}/{len(order)}  (cache hit {cache.hits}, "
                  f"fetched {cache.misses}, failed {cache.failures})", flush=True)

    # contact sheets
    per_page = COLS * 3
    pages = math.ceil(len(chips) / per_page) or 1
    sheet_paths = []
    for p in range(pages):
        sheet = build_sheet(chips[p * per_page:(p + 1) * per_page], p + 1, pages)
        sp = out / f"review_sheet_p{p + 1}.png"
        sheet.save(sp, optimize=True)
        sheet_paths.append(sp)

    # blinded verdict form -- reviewer fills this, key stays sealed
    form = out / "verdicts_TEMPLATE.csv"
    with form.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["chip_id", "industrial_visible", "feature_type", "confidence", "notes"])
        for r in key_rows:
            if r["imagery_ok"]:
                w.writerow([r["chip_id"], "", "", "", ""])

    key = out / "blinding_key.csv"
    pd.DataFrame(key_rows).to_csv(key, index=False)
    (out / "manifest.json").write_text(json.dumps({
        "zoom": ZOOM, "mosaic": MOSAIC, "chip_px": CHIP_PX,
        "n_candidates": int((pd.DataFrame(key_rows)["arm"] == "register_candidate").sum()),
        "n_controls": int((pd.DataFrame(key_rows)["arm"] == "osm_control").sum()),
        "imagery_failures": missing, "seed": args.seed,
        "attribution": ATTRIBUTION,
        "tile_cache_hits": cache.hits, "tiles_fetched": cache.misses,
        "tile_failures": cache.failures,
    }, indent=2), encoding="utf-8")

    print(f"\n{len(chips)} chips written to {out / 'chips'}")
    for sp in sheet_paths:
        print(f"contact sheet: {sp}")
    print(f"verdict form : {form}")
    print(f"blinding key : {key}  (do not open until verdicts are recorded)")
    if missing:
        print(f"imagery unavailable for: {', '.join(missing)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
