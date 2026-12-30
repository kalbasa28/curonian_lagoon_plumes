"""Part A. The turbidity sensor at Juodkrantė: eight Excel files -> one clean table in UTC.

Three periods of the new station look plausible and are marked "good" (see settings.GOOD_PERIODS).
Nothing is deleted except zeros and texts, which mean "no data". Other problems get a flag:
  quality   good / suspect / missing, with the reason next to it
  artifact  above 1000 FNU, a repeating sensor error
  spike     far from the median of the 3 hours around it

Needs:  the station Excel files (settings.STATION_XLSX, never changed). Each is read once and kept as a copy
        in data/station/raw_*.parquet, so later runs do not need the Excel files.
Makes:  data/station/station_clean.parquet, figures/01_turbidity_timeline.png
"""
from collections import namedtuple

import numpy as np
import pandas as pd

import settings as S

File = namedtuple("File", "name station header_row data_row turbidity wind unit meteo", defaults=[None])
NEW_WIND, OLD_WIND = "WS_ms_Avg", "Vid vėjo greitis, m/s"
_OLD = "Automatinės stoties {} duomenys Juodkrantė {} metai.xlsx"
FILES = [  # the header and first data row differ in every file (counted from 0)
    File(_OLD.format("hidro", 2020), "old", 4, 5, "Drumstumas, NTU", OLD_WIND, "NTU", _OLD.format("meteo", 2020)),
    File(_OLD.format("hidro", 2021), "old", 6, 7, "Drumstumas, NTU", OLD_WIND, "NTU", _OLD.format("meteo", 2021)),
    File("Juodkrantė 2022_Table10min_2022-01-01-2022-02-28_sena_stotis.xlsx", "old", 5, 7, "Turbidity, FBU", None, "FBU"),
    File("Juodkrantė_2022_Table10min_2022-06-30-2022-12-31.xlsx", "new", 1, 2, "Turb_ss_Avg", NEW_WIND, "FNU"),
    File("2023_Juodkrantė.xlsx", "new", 0, 2, "Turb_ss_Avg", NEW_WIND, "FNU"),
    File("Juodkrante_2024-01-01_2025-01-01_Table10min.xlsx", "new", 0, 2, "Turb_ss_Avg_FNU", NEW_WIND, "FNU"),
    File("Juodkrante_2025_Table10min.xlsx", "new", 0, 2, "Turb_ss_Avg, fnu", NEW_WIND, "FNU"),
    File("Juodkrantė_Table10min_2026-01-01_2026-09-14.xlsx", "new", 1, 2, "Turb_ss_Avg, fnu", NEW_WIND, "FNU"),
]


# ---------------------------------------------------------------- read
def read_excel(name, header_row, data_row, columns):
    """Time (first column) and the wanted columns {name in file: our name}. Texts such as 'NAN' become empty."""
    import openpyxl
    book = openpyxl.load_workbook(S.STATION_XLSX / name, read_only=True, data_only=True)
    rows = list(book.worksheets[0].iter_rows(values_only=True))
    book.close()
    header = [str(h).strip() if h is not None else "" for h in rows[header_row]]
    rows = [r for r in rows[data_row:] if r[0] is not None and str(r[0]).strip()]
    table = pd.DataFrame({"ts_raw": pd.to_datetime([r[0] for r in rows])})
    for theirs, ours in columns.items():
        position = header.index(theirs)
        table[ours] = pd.to_numeric(pd.Series([r[position] if position < len(r) else None for r in rows]),
                                    errors="coerce")
    return table


def raw_table(file):
    """One file as written, from the saved copy if there is one."""
    copy = S.STATION_DATA / f"raw_{file.name.removesuffix('.xlsx')}.parquet"
    if copy.exists():
        return pd.read_parquet(copy)
    print("reading", file.name)
    columns = {file.turbidity: "turbidity"}
    if file.wind and not file.meteo:
        columns[file.wind] = "wind_speed"
    table = read_excel(file.name, file.header_row, file.data_row, columns)
    if file.meteo:  # the old station kept its wind in a second file
        wind = read_excel(file.meteo, file.header_row, file.data_row, {file.wind: "wind_speed"})
        table = table.merge(wind.drop_duplicates("ts_raw"), on="ts_raw", how="left")
    table.to_parquet(copy)
    return table


# ---------------------------------------------------------------- clean
def to_utc(times, station):
    """The new station's clock runs on UTC+3 all year (checked in a_station_clock). The old one is in UTC."""
    hours = S.STATION_CLOCK_HOURS if station == "new" else 0
    return (times - pd.Timedelta(hours=hours)).dt.tz_localize("UTC")


def in_good_period(times):
    good = pd.Series(False, index=times.index)
    for first, last in S.GOOD_PERIODS:
        good |= (times >= pd.Timestamp(first, tz="UTC")) & (times < pd.Timestamp(last, tz="UTC") + pd.Timedelta(days=1))
    return good


def find_spikes(times, values):
    """Further from the 3 h median than 5 times the usual scatter, and by at least 5 FNU."""
    series = pd.Series(values.to_numpy(), index=times)
    window = dict(window="3h", center=True, min_periods=5)
    distance = (series - series.rolling(**window).median()).abs()
    limit = np.maximum(5 * 1.4826 * distance.rolling(**window).median(), 5)
    return (distance > limit).to_numpy()


def add_flags(table):
    t = table.copy()
    new, value = t.station == "new", t.turbidity
    reason = pd.Series("", index=t.index, dtype=object)
    reason[~new] = "old station, unit unclear"
    reason[new & ~in_good_period(t.time_utc)] = "outside the good periods"
    reason[new & in_good_period(t.time_utc) & (value < S.UNDER_ICE_FNU)] = "probably under ice"
    reason[value.isna()] = "no data"
    t["quality"] = np.where(value.isna(), "missing", np.where(reason == "", "good", "suspect"))
    t["reason"] = reason
    t["artifact"] = value > S.ARTIFACT_FNU
    t["spike"] = False
    normal = t[~t.artifact]
    t.loc[normal.index, "spike"] = find_spikes(normal.time_utc, normal.turbidity)
    return t


def clean_table():
    parts = []
    for file in FILES:
        raw = raw_table(file)
        parts.append(pd.DataFrame(dict(
            time_utc=to_utc(raw.ts_raw, file.station), turbidity=raw.turbidity,
            wind_speed=raw.get("wind_speed", pd.Series(np.nan, index=raw.index)),
            unit=file.unit, station=file.station, file=file.name)))
    table = pd.concat(parts, ignore_index=True)
    table.loc[table.turbidity <= 0, "turbidity"] = np.nan
    table.loc[(table.wind_speed < 0) | (table.wind_speed > S.MAX_STATION_WIND), "wind_speed"] = np.nan
    table = table.sort_values("time_utc").drop_duplicates("time_utc", keep="first").reset_index(drop=True)
    return add_flags(table)


# ---------------------------------------------------------------- use
def trusted(table):
    """Values fit for comparison with satellites, as a series over time."""
    return table[(table.quality == "good") & ~table.artifact & ~table.spike].set_index("time_utc").turbidity


def median_around(times, values, minutes=S.MATCH_MINUTES):
    """Station median around each time (empty if there are fewer than 3 values)."""
    span = pd.Timedelta(minutes=minutes)
    near = [values[t - span:t + span] for t in times]
    return [v.median() if len(v) >= 3 else np.nan for v in near]


def draw_timeline(table):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    t = table[table.turbidity.notna()]
    fig, ax = plt.subplots(figsize=(15, 5.5), constrained_layout=True)
    for first, last in S.GOOD_PERIODS:
        ax.axvspan(pd.Timestamp(first), pd.Timestamp(last) + pd.Timedelta(days=1), color="#2a9d8f", alpha=0.1, lw=0)
    for name, rows, colour in (("suspect", (t.quality == "suspect") & ~t.artifact, "#e76f51"),
                               ("good", (t.quality == "good") & ~t.artifact, "#2a9d8f"),
                               ("artefact above 1000 FNU", t.artifact, "#8d99ae")):
        ax.scatter(t.time_utc[rows], t.turbidity[rows], s=0.3, c=colour, label=f"{name} (n={rows.sum():,})", rasterized=True)
    ax.axvline(pd.Timestamp(S.NEW_STATION_START), color="k", ls="--", lw=1)
    ax.set(yscale="log", ylim=(0.01, 5000), ylabel="turbidity (FNU; old station NTU/FBU)",
           title="Juodkrantė in situ turbidity, 10-min values. Dashed line: new station. Shaded: good periods")
    ax.legend(loc="lower left", markerscale=15, fontsize=8)
    S.FIGURES.mkdir(exist_ok=True)
    fig.savefig(S.FIGURES / "01_turbidity_timeline.png", dpi=150)
    plt.close(fig)


def load():
    return pd.read_parquet(S.STATION_DATA / "station_clean.parquet")


def run():
    table = clean_table()
    table.to_parquet(S.STATION_DATA / "station_clean.parquet")
    draw_timeline(table)
    print(f"{len(table):,} readings, {(table.quality == 'good').sum():,} good")
