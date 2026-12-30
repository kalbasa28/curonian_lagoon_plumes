import numpy as np
import pandas as pd
import pytest

import settings as S
from checks.compare import same_table
from plumes import step5_wind_vs_plume as step5


# ---------------------------------------------------------------- known answers
def test_sectors():
    assert list(step5.sector([0, 22, 23, 90, 157, 359])) == ["N", "N", "NE", "E", "SE", "N"]


def plumes(**changes):
    row = dict(date="2024-05-02", thr_label="clear", is_scene_type=True, usable=True, area_km2=50.0,
               leaked=False, low_contrast=False, south_of_basin_line_km2=0.0, area_unclipped_km2=50.0,
               background_fnu=10.0, mouth_fnu=4.0)
    return pd.DataFrame([row | changes])


@pytest.mark.parametrize("change, variant, counts", [
    ({}, "main", True), ({"usable": False}, "all", False), ({"leaked": True}, "all", False),
    ({"area_km2": 0.4}, "all", False), ({"low_contrast": True}, "main", False), ({"low_contrast": True}, "all", True),
    ({"south_of_basin_line_km2": 5}, "main", True), ({"south_of_basin_line_km2": 5}, "no_south", False),
    ({}, "strong_contrast", True), ({"mouth_fnu": 6}, "strong_contrast", False)])
def test_which_plumes_count(change, variant, counts):
    assert len(step5.select(plumes(**change), variant)) == counts


def test_perfect_link_is_found():
    n = 20
    table = pd.DataFrame({"plume_type": "clear", "area_km2": np.arange(n)[::-1], "max_dist_km": 1.0 * np.arange(n),
                          "centroid_dx_km": np.arange(n), "centroid_dy_km": np.arange(n)})
    for h in S.WIND_WINDOWS:
        table[f"u_{h}h"], table[f"v_{h}h"] = np.arange(n) - 10.0, 0.1 * np.arange(n)
    r = step5.correlations(table).set_index(["metric", "wind"]).spearman_r
    assert r["centroid_dx_km", "u_24h"] == 1 and r["area_km2", "u_24h"] == -1


# ---------------------------------------------------------------- same result
def test_correlations():
    same_table(S.DATA / "wind_correlations.csv", "wind_correlations.csv",
               ["variant", "plume_type", "window", "metric", "wind"], tolerance=0.01)


def test_headline_numbers():
    same_table(S.DATA / "wind_headline.csv", "wind_headline.csv", ["variant", "plume_type"], tolerance=0.1)
