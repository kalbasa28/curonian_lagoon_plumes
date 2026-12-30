import numpy as np
import pandas as pd
import pytest

import settings as S
from checks.compare import same_table
from plumes import step4_wind as step4


# ---------------------------------------------------------------- known answers
@pytest.mark.parametrize("u, v, expected", [(0, -5, 0), (-5, 0, 90), (0, 5, 180), (5, 0, 270), (-5, 5, 135)])
def test_direction_is_where_the_wind_comes_from(u, v, expected):
    assert step4.direction_from(u, v) == pytest.approx(expected)


def test_averages_end_at_the_satellite_pass():
    times = pd.date_range("2024-05-01", "2024-05-02 23:00", freq="h")
    hourly = pd.DataFrame({"u10": 0.0, "v10": 0.0}, index=times)
    hourly.loc["2024-05-02 05:00":"2024-05-02 10:00", "u10"] = 6.0  # the last six hours only
    hourly.loc["2024-05-02 11:00":, "u10"] = 99.0                  # after the pass: must not count
    row = step4.averages(hourly, "20240502")
    assert (row["u_6h"], row["u_12h"], row["u_24h"]) == pytest.approx((6, 3, 1.5))


def test_missing_hours_give_no_average():
    times = pd.date_range("2024-05-02", "2024-05-02 10:00", freq="h")  # 11 hours
    row = step4.averages(pd.DataFrame({"u10": 1.0, "v10": 1.0}, index=times), "20240502")
    assert row["u_6h"] == 1 and np.isnan(row["u_12h"]) and np.isnan(row["u_24h"])


# ---------------------------------------------------------------- same result
def test_wind_of_every_scene():
    same_table(S.DATA / "wind_scenes.csv", "wind_scenes.csv", ["date"])


def test_wind_of_ordinary_days():
    same_table(S.DATA / "wind_all_days.csv", "wind_all_days.csv", ["date"])
