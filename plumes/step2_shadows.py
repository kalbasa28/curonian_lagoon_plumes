"""Step 2. Remove cloud shadows from the turbidity maps.

Why: shadowed water is dark, so it looks like clear river water, and Sen2Cor misses most shadows over water.
A shadow lies on the side of its cloud away from the sun, at  cloud height / tan(sun elevation).

For each scene:
  1. mark the clouds
  2. try cloud heights from 200 to 5000 m: move the cloud mask away from the sun and measure how much darker
     the green band is under it than in the water around it
  3. at the true height there is a clear dark dip. Keep every height with at least half of the deepest dip
     (clouds are not all equally high). No clear dip = no shadows found.
  4. remove everything under the moved clouds plus a 100 m rim, dark or not. Removing only dark pixels would
     eat real clear plumes.

Needs:  data/bands, data/maps_unfiltered, data/water_mask.npy, inputs/overpass_times.json
Makes:  data/maps/T_<date>.tif
        data/shadow_filter.csv   what was removed, and the lagoon's green/red ratio (high = algae rather than sediment)
"""
import json
from multiprocessing import Pool

import numpy as np
import pandas as pd
import rasterio
from scipy import ndimage as ndi

import settings as S
from plumes import geography as geo
from plumes.step1_maps import LAND, load_bands

CLOUD_CLASSES = (8, 9)
HEIGHTS = np.array(S.CLOUD_HEIGHTS)


def sun_position(date, time_utc, lat=55.45, lon=21.15):
    """Sun elevation and azimuth (radians, azimuth clockwise from north), good to about 0.5 degrees."""
    day = pd.Timestamp(date).day_of_year
    declination = np.radians(23.44) * np.sin(2 * np.pi * (284 + day) / 365)
    b = 2 * np.pi * (day - 81) / 364
    equation_of_time = 9.87 * np.sin(2 * b) - 7.53 * np.cos(b) - 1.5 * np.sin(b)  # minutes
    solar_hour = int(time_utc[:2]) + int(time_utc[3:]) / 60 + lon / 15 + equation_of_time / 60
    hour_angle, lat = np.radians(15 * (solar_hour - 12)), np.radians(lat)
    elevation = np.arcsin(np.sin(lat) * np.sin(declination)
                          + np.cos(lat) * np.cos(declination) * np.cos(hour_angle))
    azimuth = np.arctan2(-np.sin(hour_angle) * np.cos(declination),
                         np.cos(lat) * np.sin(declination) - np.sin(lat) * np.cos(declination) * np.cos(hour_angle))
    return elevation, azimuth % (2 * np.pi)


def shadow_of(clouds, height, elevation, azimuth, pixel):
    """The cloud mask moved to where clouds at this height throw their shadow."""
    length = height / np.tan(elevation) / pixel
    down, right = int(round(length * np.cos(azimuth))), int(round(-length * np.sin(azimuth)))
    rows, cols = clouds.shape
    moved = np.zeros_like(clouds)
    moved[max(down, 0):rows + min(down, 0), max(right, 0):cols + min(right, 0)] = \
        clouds[max(-down, 0):rows + min(-down, 0), max(-right, 0):cols + min(-right, 0)]
    return moved


def darkness_by_height(clouds, green, water, elevation, azimuth, pixel):
    """For each cloud height: how much darker the water is under the moved clouds (0.1 = 10 %)."""
    size = 2 * int(3000 / pixel) + 1  # surrounding water: about 6 km across
    water_share = np.maximum(ndi.uniform_filter(water.astype(np.float32), size), 1e-3)
    around = np.maximum(ndi.uniform_filter(np.where(water, green, 0), size) / water_share, 1e-4)
    relative = green / around
    dip = np.zeros(len(HEIGHTS))
    for i, height in enumerate(HEIGHTS):
        shaded = shadow_of(clouds, height, elevation, azimuth, pixel)
        inside, outside = water & shaded, water & ~shaded
        if inside.sum() > 60 and outside.sum() > 1000:
            dip[i] = relative[outside].mean() - relative[inside].mean()
    return dip


def find_shadows(bands, water, elevation, azimuth):
    """Shadow mask, best cloud height, its dip, and all heights used."""
    classes, swir = bands["classes"], bands["swir"]
    clouds = np.isin(classes, CLOUD_CLASSES) | (water & (swir > S.CLOUD_SWIR) & ~np.isin(classes, LAND))
    clouds = ndi.binary_opening(clouds, iterations=2)
    nothing = np.zeros(water.shape, bool)
    if clouds.sum() < 250:  # less than 0.1 km2 of cloud
        return nothing, np.nan, 0.0, []

    # The height search runs on every second pixel, which is enough and four times faster
    half = (slice(None, None, 2),) * 2
    green = bands["green"][half]
    open_water = (water[half] & (green > 0) & (swir[half] < S.MAX_SWIR)
                  & ~ndi.binary_dilation(clouds[half], iterations=3))
    dip = darkness_by_height(clouds[half], green, open_water, elevation, azimuth, 2 * S.PIXEL)
    best = int(dip.argmax())
    if dip[best] < S.MIN_DIP:
        return nothing, np.nan, dip[best], []
    heights = HEIGHTS[dip >= dip[best] / 2]
    shadows = nothing.copy()
    for height in heights:
        shadows |= shadow_of(clouds, height, elevation, azimuth, S.PIXEL)
    if S.SHADOW_RIM:
        shadows = ndi.binary_dilation(shadows, iterations=int(S.SHADOW_RIM / S.PIXEL))
    return shadows & water, HEIGHTS[best], dip[best], list(heights)


def green_red_ratio(bands, water):
    return float(np.median(bands["green"][water] / np.maximum(bands["red"][water], 1e-4))) if water.any() else np.nan


def filter_map(job):
    date, time_utc = job
    elevation, azimuth = sun_position(date, time_utc)
    bands, _ = load_bands(date)
    shadows, height, dip, heights = find_shadows(bands, geo.water_mask(), elevation, azimuth)
    with rasterio.open(S.RAW_MAPS / f"T_{date}.tif") as src:
        values, profile, tags = src.read(1), src.profile, src.tags()
    before = (values > 0).sum()
    values[shadows] = 0
    with rasterio.open(S.MAPS / f"T_{date}.tif", "w", **profile) as dst:
        dst.write(values, 1)
        dst.update_tags(**tags, SHADOW_FILTER=f"cloud height {height} m, dip {dip:.2f}")
    return dict(date=date, sun_elevation=round(np.degrees(elevation), 1), sun_azimuth=round(np.degrees(azimuth), 1),
                cloud_height_m=height, dip=round(float(dip), 3), h_min=min(heights, default=np.nan),
                h_max=max(heights, default=np.nan),
                water_dropped_frac=round(1 - (values > 0).sum() / max(before, 1), 3),
                green_red_ratio=round(green_red_ratio(bands, geo.lagoon_and_sea()[0] & (values > 0)), 3))


def run():
    S.MAPS.mkdir(parents=True, exist_ok=True)
    times = json.loads((S.INPUTS / "overpass_times.json").read_text())  # {yyyymmdd: "HH:MM"} UTC
    with Pool(4) as pool:
        rows = pool.map(filter_map, [(d, times[d]) for d in geo.map_dates(S.RAW_MAPS)], chunksize=2)
    table = pd.DataFrame(rows)
    table.to_csv(S.DATA / "shadow_filter.csv", index=False)
    print(f"{len(table)} scenes, shadows found in {table.cloud_height_m.notna().sum()}")
