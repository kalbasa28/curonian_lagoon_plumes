import numpy as np
import pandas as pd
import pytest

import settings as S
from method_choice import a_station_clock as clock


# ---------------------------------------------------------------- known answer
def test_planted_offset_is_found():
    """A station whose clock is 3 h ahead of a made-up daily temperature curve."""
    utc = pd.date_range("2024-06-01", "2024-06-30 23:00", freq="h", tz="UTC")
    wave = lambda t: 15 + 5 * np.sin(2 * np.pi * (t.hour + t.minute / 60) / 24)
    era5 = pd.Series(wave(utc), index=utc)
    true_time = pd.date_range("2024-06-01", "2024-06-30 23:50", freq="10min")
    station = pd.Series(wave(true_time), index=true_time + pd.Timedelta(hours=3))
    assert clock.best_shift(clock.correlation_by_shift(station, era5)) == pytest.approx(3, abs=0.2)


# ---------------------------------------------------------------- same result
def test_real_station():
    file = S.STATION_DATA / "clock_check.csv"
    if not file.exists():
        pytest.skip("not made yet: run a2 first (needs the station data)")
    table = pd.read_csv(file)
    offset = clock.best_shift(table[table.station == "new"]) - clock.best_shift(table[table.station == "old"])
    assert offset == pytest.approx(10 / 3, abs=0.01)  # 3 h 20 min; the nearest whole hour is UTC+3
