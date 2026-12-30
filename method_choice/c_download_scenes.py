"""Part C. Download the uncorrected Sentinel-2 scenes (L1C) that ACOLITE and C2RCC start from.

Which: every clear pass (Cloud Score+ at least 0.6) with a trusted station value within an hour. About 60 GB from the
public Google bucket, no login. Files that are already complete are skipped, so it can be stopped and restarted.
Twelve dates spread over the record also get the neighbouring tile T34UEG, for the two-tile check of RAdCor.

Needs:  data/station/sentinel2_l1c.csv, data/station/station_clean.parquet, internet
Makes:  data/l1c/<tile>/<scene>.SAFE
"""
import json
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import settings as S
from method_choice import a_station_record as station

BUCKET = "https://storage.googleapis.com/storage/v1/b/gcp-public-data-sentinel-2/o"
SCENES = S.DATA / "l1c"
NOT_NEEDED = ("/HTML/", "_PVI.jp2", "_TCI.jp2", "$folder$", "/rep_info/")
TWO_TILE_DATES = 12


def list_files(prefix, folders=False):
    """Everything in the bucket that starts with the prefix (or only the folder names)."""
    found, token = [], None
    while True:
        query = {"prefix": prefix, "maxResults": 1000}
        if folders:
            query["delimiter"] = "/"
        if token:
            query["pageToken"] = token
        with urllib.request.urlopen(f"{BUCKET}?{urllib.parse.urlencode(query)}", timeout=60) as reply:
            page = json.load(reply)
        found += page.get("prefixes" if folders else "items", [])
        token = page.get("nextPageToken")
        if not token:
            return found


def download_file(item):
    target = SCENES / item["name"].split("/", 3)[3]  # keeps <tile>/<scene>.SAFE/...
    if target.exists() and target.stat().st_size == int(item["size"]):
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(target.suffix + ".part")
    for attempt in range(4):
        try:
            urllib.request.urlretrieve(item["mediaLink"], part)
            part.rename(target)
            return
        except Exception:
            if attempt == 3:
                raise


def download_scene(prefix):
    for item in list_files(prefix):
        if not item["name"].endswith("/") and not any(s in item["name"] for s in NOT_NEEDED):
            download_file(item)
    _, _, _, tile, scene = prefix.strip("/").split("/")
    for empty in ("AUX_DATA", "DATASTRIP", "rep_info"):  # some readers expect these folders
        (SCENES / tile / scene / empty).mkdir(parents=True, exist_ok=True)
    return scene


def clear_match_ups():
    """Passes with a clear view and a trusted station value."""
    passes = pd.read_csv(S.STATION_DATA / "sentinel2_l1c.csv", parse_dates=["time_utc"])
    passes["station"] = station.median_around(passes.time_utc, station.trusted(station.load()))
    return passes[(passes.cs_cdf_median >= S.CLEAR_SCORE) & passes.station.notna()]


def neighbour_scene(date, tile="EG"):
    """The scene of another tile on the same date (newest processing), or None."""
    found = [p for satellite in ("S2A", "S2B", "S2C")
             for p in list_files(f"tiles/34/U/{tile}/{satellite}_MSIL1C_{date}", folders=True) if p.endswith(".SAFE/")]
    return sorted(found)[-1] if found else None


def spread_dates(dates, count=TWO_TILE_DATES):
    dates = sorted(dates)
    return [dates[round(i)] for i in np.linspace(0, len(dates) - 1, count)]


def run():
    passes = clear_match_ups()
    scenes = [f"tiles/34/U/{tile[-2:]}/{name}.SAFE/" for name, tile in zip(passes.product_id, passes.tile)]
    neighbours = [neighbour_scene(d) for d in spread_dates(passes.time_utc.dt.strftime("%Y%m%d"))]
    with ThreadPoolExecutor(6) as pool:
        for name in pool.map(download_scene, scenes + [n for n in neighbours if n]):
            print(name, flush=True)
