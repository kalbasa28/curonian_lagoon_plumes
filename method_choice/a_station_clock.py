"""Part A2. Which time zone does the station's clock use? (Answer: UTC+3 all year.)

The daily rise and fall of air temperature at the station is compared with the ERA5 weather reanalysis, shifting
the station clock in 10-minute steps. The shift with the best correlation is the clock's offset. The old station
is known to be in UTC, so what the method finds there is its own error, and is subtracted.

Needs:  data/station/station_air_wind_{old,new}.parquet, data/station/era5_station.parquet
        (saved copies: station air temperature and wind from the Excel files, ERA5 from Google Earth Engine)
Makes:  data/station/clock_check.csv
"""
import pandas as pd

import settings as S

SHIFTS_MIN = range(-120, 361, 10)


def daily_swing(series):
    """The series without its 24 h mean, so that only the day-night rhythm is left."""
    return series - series.rolling("24h", center=True, min_periods=12).mean()


def correlation_by_shift(station, era5):
    """Monthly correlation of the day-night rhythm for every clock shift. Both are series over time."""
    station = station[~station.index.duplicated()].sort_index().rolling("60min", center=True, min_periods=2).mean()
    reference = daily_swing(era5)
    rows = []
    for shift in SHIFTS_MIN:
        moved = station.copy()
        moved.index = (moved.index - pd.Timedelta(minutes=shift)).tz_localize("UTC")
        moved = daily_swing(moved.reindex(era5.index, method="nearest", tolerance=pd.Timedelta("6min")))
        both = pd.DataFrame({"station": moved, "era5": reference}).dropna()
        for month, part in both.groupby(both.index.strftime("%Y-%m")):
            if len(part) >= 200:
                rows.append(dict(shift_hours=shift / 60, month=month, r=part.station.corr(part.era5)))
    return pd.DataFrame(rows)


def best_shift(table):
    return table.groupby("shift_hours").r.median().idxmax()


def run():
    era5 = pd.read_parquet(S.STATION_DATA / "era5_station.parquet").set_index("time_utc").t2m
    results = {}
    for name in ("old", "new"):
        air = pd.read_parquet(S.STATION_DATA / f"station_air_wind_{name}.parquet").set_index("ts_raw").air_t
        results[name] = correlation_by_shift(air, era5)
    pd.concat(t.assign(station=name) for name, t in results.items()).round(4).to_csv(
        S.STATION_DATA / "clock_check.csv", index=False)
    offset = best_shift(results["new"]) - best_shift(results["old"])
    print(f"station clock = UTC{offset:+.1f} h (settings use UTC+{S.STATION_CLOCK_HOURS})")
