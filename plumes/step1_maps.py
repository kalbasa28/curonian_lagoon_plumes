"""Step 1. Satellite images -> turbidity maps.

For each date in inputs/scene_list.csv:
  1. read six Sentinel-2 layers (blue, green, red, two infrared, Sen2Cor's pixel classes) for the lagoon from the
     public Amazon copy, at 20 m. The lagoon lies on four image tiles.
  2. shift the tiles so that they agree. Each tile was corrected for the atmosphere separately, but neighbours overlap
     by about 10 km, so the same water is seen in both and the difference can be measured
  3. drop land, clouds, haze and ice
  4. turn red reflectance into turbidity with the Nechad formula
  5. note how low the sun was and how much of the northern lagoon was ice, so that step 3 can leave out bad scenes

Needs:  inputs/scene_list.csv, internet
Makes:  data/bands/<date>.npz, data/tile_overlap.csv, data/water_mask.npy, data/maps_unfiltered/T_<date>.tif,
        data/true_colour/rgb_<date>.png, data/scenes.csv
"""
import json
import os
import time
import urllib.error
import urllib.request
from multiprocessing import Pool

import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import from_bounds
from scipy.ndimage import binary_erosion

import settings as S
from plumes import geography as geo
from plumes.turbidity import nechad

os.environ.update(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="4", GDAL_HTTP_RETRY_DELAY="2")
SOURCE = "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs"
# our name of each layer and its name in the archive
LAYERS = {"blue": "blue", "green": "green", "red": "red", "infrared": "nir08", "swir": "swir16", "classes": "scl"}
NORTH_TILES = ("34UEG", "34UDG")                    # first one wins where tiles overlap
SOUTH_TILES = ("34UEG", "34UDG", "34UEF", "34UDF")
_WEST, _SOUTH, _EAST, _NORTH = geo.MAP_BOX
OVERLAPS = {  # part of the map: its tile, the tile it must agree with, and where both see the same water (UTM box)
    "north_west": ("34UDG", "34UEG", (499980, 6090240, 509760, _NORTH)),
    "south_east": ("34UEF", "34UEG", (499980, 6090240, _EAST, 6100020)),
    "south_west": ("34UDF", "34UEF", (499980, _SOUTH, 509760, 6100020)),
}
MIN_CLEAN_PIXELS = 2000
LAND, WATER = (4, 5), 6            # Sen2Cor classes
SHADOW_CIRRUS_SNOW = (3, 10, 11)
NOT_CLEAR, SNOW_ICE = (0, 1, 3, 8, 9, 10), 11  # no data, defective, shadow, cloud, cirrus
SEAM_COL = int((499980 - geo.MAP_BOX[0]) / S.PIXEL)   # 21.0 E, where the eastern tiles begin
SEAM_ROW = int((geo.MAP_BOX[3] - 6090240) / S.PIXEL)  # 54.95 N, where the northern tiles end


def scene_list():
    return pd.read_csv(S.INPUTS / "scene_list.csv", dtype=str)


# ---------------------------------------------------------------- 1. read
def find_image(satellite, tile, date):
    """Description of one image tile (newest processing first), or None."""
    for version in "210":
        name = f"{satellite}_{tile}_{date}_{version}_L2A"
        url = f"{SOURCE}/{tile[:2]}/{tile[2]}/{tile[3:]}/{date[:4]}/{int(date[4:6])}/{name}/{name}.json"
        for attempt in range(4):
            try:
                return json.load(urllib.request.urlopen(url, timeout=60))
            except urllib.error.HTTPError as error:
                if error.code in (403, 404):  # there is no such image
                    break
            except OSError:  # bad connection: try again
                pass
            time.sleep(2 ** attempt)
        else:
            raise ConnectionError(f"could not reach {url}")
    return None


def read_layer(url, box, shape, average):
    with rasterio.open(url) as src:
        return src.read(1, window=from_bounds(*box, src.transform), out_shape=shape, boundless=True, fill_value=0,
                        resampling=Resampling.average if average else Resampling.nearest)


def read_bands(date, satellite):
    """All layers of one date on the map grid. Returns {layer: array}, the names of the images used, and the
    angle between the sun and the zenith (90 = sun on the horizon)."""
    bands = {k: np.zeros(geo.SHAPE, np.uint16) for k in LAYERS}
    images, used = {}, []
    for box, tiles in ((geo.NORTH_BOX, NORTH_TILES), (geo.SOUTH_BOX, SOUTH_TILES)):
        part = geo.slices(box)
        for tile in tiles:
            if tile not in images:
                images[tile] = find_image(satellite, tile, date)
            if images[tile] is None:
                continue
            if images[tile]["id"] not in used:
                used.append(images[tile]["id"])
            for layer, name in LAYERS.items():
                target = bands[layer][part]
                new = read_layer(images[tile]["assets"][name]["href"], box, target.shape, average=layer != "classes")
                target[target == 0] = new[target == 0]
    land = np.isin(bands["classes"], LAND)
    for layer in LAYERS:
        if layer != "classes":
            bands[layer][land] = 0
    sun_zenith = 90 - next(i for i in images.values() if i)["properties"]["view:sun_elevation"]
    return bands, used, sun_zenith


def download(job):
    date, satellite = job
    file = S.BANDS_DIR / f"{date}.npz"
    if not file.exists():
        try:
            bands, used, sun_zenith = read_bands(date, satellite)
        except Exception as error:
            print("could not read", date, error, flush=True)
            return None
        np.savez_compressed(file, used=json.dumps(used), sun_zenith=sun_zenith, **bands)
    return date


def load_bands(date):
    """Reflectance (0-1) of each layer; 'classes' stays as Sen2Cor's class numbers."""
    with np.load(S.BANDS_DIR / f"{date}.npz") as f:
        bands = {k: f[k].astype(np.float32) / 1e4 for k in LAYERS if k != "classes"}
        bands["classes"] = f["classes"]
        return bands, json.loads(str(f["used"]))


# ---------------------------------------------------------------- 2. match the tiles
def tile_difference(tile, good):
    """What to add to each colour of `tile` so that it agrees with `good` on water that is clean in both.
    Both are {layer: raw values of the overlap}. Empty if too little clean water is visible."""
    clean = np.ones(tile["red"].shape, bool)
    for t in (tile, good):
        clean &= ((t["classes"] == WATER) & (t["red"] > 0) & (t["swir"] > 0) & (t["swir"] < S.MAX_SWIR * 1e4)
                  & (t["blue"] < S.MAX_BLUE * 1e4))
    result = dict(clean_pixels=int(clean.sum()))
    if result["clean_pixels"] >= MIN_CLEAN_PIXELS:
        for colour in ("blue", "green", "red"):
            a, b = (t[colour][clean].astype(np.float32) / 1e4 for t in (good, tile))
            result[colour] = float(np.median(a - b))
    return result


def measure_overlaps(job):
    """One row per overlap of one date."""
    date, satellite = job
    images = {t: find_image(satellite, t, date) for t in SOUTH_TILES}
    rows = []
    for part, (tile, good, box) in OVERLAPS.items():
        row = dict(date=date, part=part, clean_pixels=0)
        if images[tile] and images[good]:
            shape = round((box[3] - box[1]) / S.PIXEL), round((box[2] - box[0]) / S.PIXEL)
            row |= tile_difference(*({layer: read_layer(images[t]["assets"][name]["href"], box, shape, layer != "classes")
                                      for layer, name in LAYERS.items()} for t in (tile, good)))
        rows.append(row)
    return rows


def overlap_table(scenes):
    """The differences for all dates. Kept in a file, because reading the overlaps takes a while."""
    file = S.DATA / "tile_overlap.csv"
    if not file.exists():
        with Pool(6) as pool:
            rows = [r for part in pool.imap(measure_overlaps, zip(scenes.date, scenes.satellite)) for r in part]
        pd.DataFrame(rows, columns=["date", "part", "clean_pixels", "blue", "green", "red"]).to_csv(file, index=False)
    return pd.read_csv(file, dtype={"date": str})


def step_between(good, other, water_good, water_other):
    """How much must be added to `other` so that its median equals `good` (two 1 km strips along a seam)."""
    ok = water_good & water_other & (good > 0) & (other > 0)
    return float(np.median(good[ok]) - np.median(other[ok])) if ok.sum() >= MIN_CLEAN_PIXELS else 0.0


def match_tiles(band, water, measured, strip=50):
    """Shift three of the four tiles to the north-eastern one. Changes `band`; returns the three shifts.
    `measured` = {part: difference in the overlap}. A part that is missing there (clouds) is matched by comparing two
    1 km strips on either side of the seam instead."""
    r, c, w = SEAM_ROW, SEAM_COL, strip
    above, below, left, right = slice(None, r), slice(r, None), slice(c - w, c), slice(c, c + w)

    def shift(name, corner, reference, neighbour, already=0.0):
        value = (measured[name] + already if name in measured else
                 step_between(band[reference], band[neighbour], water[reference], water[neighbour]))
        part = band[corner]
        part[part > 0] += value
        return value

    north_west = shift("north_west", (above, slice(None, c)), (above, right), (above, left))
    south_east = shift("south_east", (below, slice(c, None)),
                       (slice(r - w, r), slice(c, None)), (slice(r, r + w), slice(c, None)))
    # the overlap compares this tile with its eastern neighbour as it was before that one was shifted
    south_west = shift("south_west", (below, slice(None, c)), (below, right), (below, left), already=south_east)
    return dict(north_west=north_west, south_east=south_east, south_west=south_west)


# ---------------------------------------------------------------- 3 and 4. masks and turbidity
def make_water_mask(dates):
    dates = [d for d in dates if d[4:6] not in S.WINTER]
    count = np.zeros(geo.SHAPE, np.uint16)
    for date in dates:
        with np.load(S.BANDS_DIR / f"{date}.npz") as f:
            count += f["classes"] == WATER
    return binary_erosion(count >= S.WATER_SHARE * len(dates), iterations=S.SHORE_PIXELS)


def turbidity_map(bands, water, measured=None):
    """Turbidity in FNU x 10 (0 = no data), the clear-water mask and the tile shifts of the red band."""
    b, classes = bands, bands["classes"]
    seen = b["red"] > 0
    clean = water & (classes == WATER) & (b["swir"] > 0) & (b["swir"] < S.MAX_SWIR) & (b["blue"] < S.MAX_BLUE)
    shifts = {k: match_tiles(b[k], clean, (measured or {}).get(k, {})) for k in ("blue", "green", "red")}["red"]
    clear = (water & seen & (b["swir"] < S.MAX_SWIR) & (b["blue"] < S.MAX_BLUE)
             & ~np.isin(classes, SHADOW_CIRRUS_SNOW))
    values = np.clip(np.round(nechad(b["red"]) * 10), 1, 65535)
    return np.where(clear, values, 0).astype(np.uint16), clear, shifts


def ice_share(bands, water):
    """Share of the clear water that is ice."""
    b = bands
    clear = water & ~np.isin(b["classes"], NOT_CLEAR)
    ndsi = (b["green"] - b["swir"]) / np.maximum(b["green"] + b["swir"], 1e-4)
    white = np.all([b[k] > S.ICE_BRIGHTNESS for k in ("blue", "green", "infrared")], axis=0) & (ndsi > S.ICE_NDSI)
    return (clear & ((b["classes"] == SNOW_ICE) | white)).sum() / max(clear.sum(), 1)


def save_map(file, values, **tags):
    with rasterio.open(file, "w", driver="GTiff", height=geo.SHAPE[0], width=geo.SHAPE[1], count=1, dtype="uint16",
                       crs=S.CRS, transform=geo.TRANSFORM, nodata=0, compress="deflate", predictor=2, tiled=True) as dst:
        dst.write(values, 1)
        dst.update_tags(UNITS="FNU x 10", **tags)


def save_true_colour(file, bands):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rgb = np.dstack([bands["red"], bands["green"], bands["blue"]])[::2, ::2]
    plt.imsave(file, (np.clip(rgb / 0.12, 0, 1) ** 0.8 * 255).astype(np.uint8))


def make_map(job):
    date, water, overlaps = job
    measured = {k: overlaps[k].dropna().to_dict() for k in ("blue", "green", "red")}
    bands, used = load_bands(date)
    with np.load(S.BANDS_DIR / f"{date}.npz") as f:
        sun_zenith = float(f["sun_zenith"])
    ice = ice_share(bands, geo.nemunas()["water"])  # before the tiles are shifted
    values, clear, shifts = turbidity_map(bands, water, measured)
    save_map(S.RAW_MAPS / f"T_{date}.tif", values, DATE=date, IMAGES=";".join(used))
    save_true_colour(S.COLOUR / f"rgb_{date}.png", bands)
    return dict(date=date, images=";".join(used), valid_water_share=round(clear.sum() / water.sum(), 3),
                sun_zenith=round(sun_zenith, 2), ice_share=round(ice, 4), **{f"red_shift_{k}": round(v, 4) for k, v in shifts.items()})


def run():
    for folder in (S.BANDS_DIR, S.RAW_MAPS, S.COLOUR):
        folder.mkdir(parents=True, exist_ok=True)
    scenes = scene_list()
    with Pool(6) as pool:
        dates = sorted(d for d in pool.imap_unordered(download, zip(scenes.date, scenes.satellite)) if d)
    print(f"{len(dates)} of {len(scenes)} scenes read")
    water = make_water_mask(dates)
    np.save(S.DATA / "water_mask.npy", water)
    overlaps = dict(list(overlap_table(scenes).set_index("part").groupby("date")))
    with Pool(4) as pool:
        rows = pool.map(make_map, [(d, water, overlaps[d]) for d in dates])
    pd.DataFrame(rows).to_csv(S.DATA / "scenes.csv", index=False)
