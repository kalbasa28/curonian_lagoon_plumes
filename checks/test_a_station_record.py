import hashlib

import numpy as np
import pandas as pd
import pytest

import settings as S
from checks.compare import read
from method_choice import a_station_record as a


# ---------------------------------------------------------------- known answers
def test_new_station_clock_is_three_hours_ahead():
    times = pd.Series(pd.to_datetime(["2024-07-01 12:00"]))
    assert a.to_utc(times, "new")[0] == pd.Timestamp("2024-07-01 09:00", tz="UTC")
    assert a.to_utc(times, "old")[0] == pd.Timestamp("2024-07-01 12:00", tz="UTC")


def test_flags():
    times = pd.date_range("2022-08-01", periods=100, freq="10min", tz="UTC")
    table = pd.DataFrame(dict(time_utc=times, turbidity=10 + np.sin(np.arange(100.0)), station="new"))
    table.loc[50, "turbidity"], table.loc[20, "turbidity"], table.loc[70, "turbidity"] = 80, 5000, 0.2
    flagged = a.add_flags(table)
    assert flagged.index[flagged.artifact].tolist() == [20]
    assert flagged.spike[50] and flagged.spike.sum() <= 2
    assert flagged.reason[70] == "probably under ice"
    assert len(a.trusted(flagged)) == 97


def test_station_median_around_a_pass():
    times = pd.date_range("2024-07-01 08:00", "2024-07-01 11:00", freq="10min", tz="UTC")
    values = pd.Series(np.where(times < pd.Timestamp("2024-07-01 09:00", tz="UTC"), 100.0, 10.0), index=times)
    noon, night = pd.Timestamp("2024-07-01 10:00", tz="UTC"), pd.Timestamp("2024-07-01 23:00", tz="UTC")
    result = a.median_around([noon, night], values)
    assert result[0] == 10 and np.isnan(result[1])


# ---------------------------------------------------------------- same result
def summary(table):
    """Counts and a fingerprint per file, because the measurements themselves must not be in the reference folder."""
    fingerprint = lambda v: hashlib.sha256(np.round(v.to_numpy(float), 3).tobytes()).hexdigest()[:12]
    return table.groupby(["file", "quality"]).agg(
        readings=("turbidity", "size"), artifacts=("artifact", "sum"), spikes=("spike", "sum"),
        fingerprint=("turbidity", fingerprint)).reset_index()


def test_whole_record():
    if not (S.STATION_DATA / "station_clean.parquet").exists():
        pytest.skip("not made yet: run a first (needs the station's Excel files)")
    pd.testing.assert_frame_equal(summary(a.load()), read(S.REFERENCE / "station" / "station_summary.csv"), check_dtype=False)
