"""Step 4. Wind before each image, from the ERA5 weather reanalysis (hourly, 10 m wind, about 25 km cells).

Two sources, neither needs a login:
  - the NCAR copy on Amazon (final ERA5, the normal source)
  - the Google ARCO copy, only for the newest hours that NCAR does not have yet

u = wind towards the east, v = wind towards the north (m/s). Averages cover the 6, 12 and 24 hours that end at
10:00 UTC, about the time of the satellite pass. "dir_from" is the direction the wind blows FROM.

Needs:  inputs/scene_list.csv, internet
Makes:  data/wind_hourly.csv   48 hours before every scene, over the northern lagoon
        data/wind_scenes.csv   averages per scene
        data/wind_all_days.csv averages for every March-November day, to test if image days are typical
"""
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from multiprocessing import get_context

import numpy as np
import pandas as pd

import settings as S
from plumes.step1_maps import scene_list

NCAR = "nsf-ncar-era5/e5.oper.an.sfc"
NCAR_NAMES = {"u10": ("128_165_10u", "VAR_10U"), "v10": ("128_166_10v", "VAR_10V")}  # file code, variable
ARCO = "gs://gcp-public-data-arco-era5/ar/full_37-1h-0p25deg-chunk-1.zarr-v3"
ALL_DAYS_FROM, MONTHS = "2017-03-01", range(3, 12)
ERA5_LAT, ERA5_LON = np.arange(90, -90.01, -0.25), np.arange(0, 360, 0.25)
CELL = int(abs(ERA5_LAT - S.WIND_POINT[1]).argmin()), int(abs(ERA5_LON - S.WIND_POINT[0]).argmin())  # row, column


# ---------------------------------------------------------------- averages
def direction_from(u, v):
    """Compass direction the wind blows from: 0 = north, 90 = east."""
    return np.degrees(np.arctan2(-u, -v)) % 360


def averages(hourly, day):
    """Mean wind over the hours before the pass. `hourly` has time as its index."""
    end = pd.Timestamp(day) + pd.Timedelta(hours=S.WIND_END_HOUR)
    row = dict(date=pd.Timestamp(day).strftime("%Y-%m-%d"))
    for hours in S.WIND_WINDOWS:
        part = hourly.reindex(pd.date_range(end - pd.Timedelta(hours=hours - 1), end, freq="h"))
        complete = part.u10.notna().all()
        row[f"u_{hours}h"] = part.u10.mean() if complete else np.nan
        row[f"v_{hours}h"] = part.v10.mean() if complete else np.nan
    row["speed_24h"] = np.hypot(row["u_24h"], row["v_24h"])
    row["dir_from_24h"] = direction_from(row["u_24h"], row["v_24h"])
    return row


# ---------------------------------------------------------------- download
def ncar_month(job):
    """One month of one wind component."""
    import h5py
    import s3fs
    month, component = job
    code, variable = NCAR_NAMES[component]
    files = s3fs.S3FileSystem(anon=True, skip_instance_cache=True)
    path = next(p for p in files.ls(f"{NCAR}/{month:%Y%m}/") if code in p)
    with files.open(path, block_size=2 ** 20, cache_type="none") as raw, h5py.File(raw, "r") as f:
        values = f[variable][:, CELL[0], CELL[1]]
        times = pd.Timestamp("1900-01-01") + pd.to_timedelta(f["time"][:], unit="h")
    return pd.DataFrame({"time": times, component: values})


def ncar_last_month():
    import s3fs
    return pd.Timestamp(sorted(s3fs.S3FileSystem(anon=True).ls(NCAR))[-1][-6:] + "01")


def arco_hours(times):
    """Both components for single hours."""
    import xarray as xr
    data = xr.open_zarr(ARCO, chunks=None, storage_options=dict(token="anon"))

    def one(time):
        now = data.sel(time=time)
        return dict(time=time, u10=float(now["10m_u_component_of_wind"].values[CELL]),
                    v10=float(now["10m_v_component_of_wind"].values[CELL]))

    with ThreadPoolExecutor(8) as pool:
        return pd.DataFrame(list(pool.map(one, times)))


def download(months):
    """Hourly wind for whole months from NCAR."""
    with ProcessPoolExecutor(6, mp_context=get_context("spawn")) as pool:
        u = pd.concat(pool.map(ncar_month, [(m, "u10") for m in months]))
        v = pd.concat(pool.map(ncar_month, [(m, "v10") for m in months]))
    return u.merge(v, on="time")


def run():
    days = pd.to_datetime(scene_list().date)
    last = ncar_last_month()
    needed_hours = pd.DatetimeIndex(sorted({d + pd.Timedelta(hours=h) for d in days for h in range(-37, 11)}))
    months = {t.to_period("M").to_timestamp() for t in needed_hours}
    months |= {t for t in pd.date_range(ALL_DAYS_FROM, last, freq="MS") if t.month in MONTHS}
    hourly = download(sorted(m for m in months if m <= last))
    missing = needed_hours[~needed_hours.isin(hourly.time)]
    if len(missing):
        hourly = pd.concat([hourly, arco_hours(missing)])
    hourly = hourly.drop_duplicates("time").sort_values("time")
    hourly["source"] = np.where(hourly.time.isin(missing), "ARCO-ERA5T", "NCAR-ERA5")
    hourly[hourly.time.isin(needed_hours)].round({"u10": 3, "v10": 3}).to_csv(S.DATA / "wind_hourly.csv", index=False)

    hourly = hourly.set_index("time")
    pd.DataFrame([averages(hourly, d) for d in days]).round(3).to_csv(S.DATA / "wind_scenes.csv", index=False)

    # every March-November day, from the final ERA5 only
    final = hourly[hourly.source == "NCAR-ERA5"]
    every_day = pd.date_range(ALL_DAYS_FROM, last + pd.offsets.MonthEnd(0), freq="D")
    every_day = every_day[every_day.month.isin(MONTHS)]
    pd.DataFrame([averages(final, d) for d in every_day]).round(3).to_csv(S.DATA / "wind_all_days.csv", index=False)
    print(f"wind for {len(days)} scenes and {len(every_day)} ordinary days; {len(missing)} hours from ARCO")
