"""Part B. Sentinel-2 reflectance off Juodkrantė harbour for every satellite pass, from Google Earth Engine.

For each pass since June 2022: median of the 3 x 3 pixels (30 m) at the open-water sampling point (see settings), for
the top-of-atmosphere product (L1C) and the Sen2Cor-corrected product (L2A), with the Cloud Score+ clearness.

Needs:  an Earth Engine login:
        gcloud auth application-default login \\
          --scopes=https://www.googleapis.com/auth/earthengine,https://www.googleapis.com/auth/cloud-platform
        and the package `earthengine-api` (uv sync --extra earthengine)
Makes:  data/station/sentinel2_l1c.csv, data/station/sentinel2_l2a.csv
"""
import numpy as np
import pandas as pd

import settings as S
from plumes.geography import TO_UTM

PRODUCTS = {"l2a": "COPERNICUS/S2_SR_HARMONIZED", "l1c": "COPERNICUS/S2_HARMONIZED"}
CLOUD_SCORE = "GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED"
BANDS = ["B1", "B2", "B3", "B4", "B5", "B6", "B7", "B8", "B8A", "B11", "B12"]
LAST_DAY = "2026-09-15"
PROPERTIES = {"id": "system:index", "t": "system:time_start", "product_id": "PRODUCT_ID",
              "sza": "MEAN_SOLAR_ZENITH_ANGLE", "saa": "MEAN_SOLAR_AZIMUTH_ANGLE",
              "vza": "MEAN_INCIDENCE_ZENITH_ANGLE_B4", "vaa": "MEAN_INCIDENCE_AZIMUTH_ANGLE_B4",
              "baseline": "PROCESSING_BASELINE", "spacecraft": "SPACECRAFT_NAME"}


def window_corners(place):
    """The 3 x 3 pixels (10 m) around the pixel that holds the place: west, south, east, north in UTM metres."""
    x, y = (np.floor(v / 10) * 10 for v in TO_UTM.transform(*place))
    return [x - 10, y - 10, x + 20, y + 20]


def read_passes(product):
    import ee
    utm = ee.Projection(S.CRS)
    window, window_alt = (ee.Geometry.Rectangle(window_corners(p), utm, False)
                          for p in (S.SAMPLE_POINT, S.SAMPLE_POINT_ALT))
    surroundings = ee.Geometry.Point(*S.SAMPLE_POINT).buffer(1500)
    images = (ee.ImageCollection(PRODUCTS[product]).filterBounds(window).filterDate(S.NEW_STATION_START, LAST_DAY)
              .linkCollection(ee.ImageCollection(CLOUD_SCORE), ["cs_cdf"]))
    statistics = ee.Reducer.median().combine(ee.Reducer.stdDev(), sharedInputs=True)

    def values(image):
        at_point = image.select(BANDS + ["cs_cdf"]).reduceRegion(statistics, window, 10, S.CRS)
        at_alt = image.select(["B4", "B5", "B8"]).reduceRegion(ee.Reducer.median(), window_alt, 10, S.CRS)
        at_alt = at_alt.rename(at_alt.keys(), at_alt.keys().map(lambda k: ee.String(k).cat("_alt")))
        clearness = image.select("cs_cdf").reduceRegion(ee.Reducer.mean(), surroundings, 60).get("cs_cdf")
        clearness = ee.Algorithms.If(ee.Algorithms.IsEqual(clearness, None), -1, clearness)
        return ee.Feature(None, at_point.combine(at_alt)).set(
            {"cs_ctx": clearness, **{ours: image.get(theirs) for ours, theirs in PROPERTIES.items()}})

    rows = ee.FeatureCollection(images.map(values)).getInfo()["features"]
    return tidy(pd.DataFrame([r["properties"] for r in rows]))


def tidy(table):
    """Reflectance as 0-1, and one row per day (neighbouring tiles show the same pass twice)."""
    table = table.assign(time_utc=pd.to_datetime(table.t, unit="ms", utc=True), tile=table.id.str[-6:])
    for column in table.columns:
        if column.split("_")[0] in BANDS:
            table[column] = table[column] / 10000
    table["date"] = table.time_utc.dt.date
    return table.sort_values(["date", "id"]).drop_duplicates("date").drop(columns="t")


def run():
    import ee
    ee.Initialize(project=S.EARTH_ENGINE_PROJECT)
    for product in PRODUCTS:
        table = read_passes(product)
        table.to_csv(S.STATION_DATA / f"sentinel2_{product}.csv", index=False)
        print(product, len(table), "passes")
