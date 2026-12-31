import json

import numpy as np
import pandas as pd
import pytest

import settings as S
from checks.compare import same_table
from plumes import geography as geo, step3_outlines as step3


# ---------------------------------------------------------------- known answers
def test_background_and_factors():
    values = np.linspace(8, 12, 2001).reshape(1, -1)  # median 10, 10 % at 8.4, 90 % at 11.6
    zone = np.ones_like(values, bool)
    background = step3.background_of(values, zone)
    assert background["median"] == pytest.approx(10)
    factors = step3.factors_from([background] * 3)
    assert factors["clear"] == pytest.approx(10 / 8.4) and factors["turbid"] == pytest.approx(1.16)
    values[:, :1200] = np.nan
    assert step3.background_of(values, zone) is None  # more than half hidden by cloud


def test_cutoffs():
    assert step3.cutoffs(10.0, {"clear": 1.25, "turbid": 1.3}) == pytest.approx({"clear": 8.0, "turbid": 13.0})


@pytest.mark.parametrize("sun_zenith, ice_share, lagoon, sea", [
    (60, 0, True, True), (70, 0.009, True, True), (70.1, 0, False, False), (60, 0.01, False, True)])
def test_low_sun_and_ice(sun_zenith, ice_share, lagoon, sea):
    """Low sun rules out every scene, ice only the lagoon."""
    everywhere = np.ones(geo.SHAPE, bool)
    conditions = dict(sun_zenith=sun_zenith, ice_share=ice_share)
    turbidity = np.full(geo.SHAPE, 10.0, np.float32)
    in_sea = dict(water=everywhere, point=S.STRAIT)
    in_lagoon = dict(water=everywhere, point=S.NEMUNAS_POINT, background=everywhere)
    assert step3.is_usable(turbidity, in_lagoon, conditions) == lagoon
    assert step3.is_usable(turbidity, in_sea, conditions) == sea


def test_plume_must_touch_the_source():
    turbidity = np.full((100, 100), 10.0)
    turbidity[40:60, :30] = 4   # touches the source on the left
    turbidity[10:20, 70:90] = 4  # equally clear, but somewhere else
    seed = np.zeros((100, 100), bool)
    seed[45:55, :5] = True
    mask = step3.plume_mask(turbidity, np.ones((100, 100), bool), seed, 7, "clear")
    assert mask.sum() == 20 * 30 and not mask[10:20, 70:90].any()


def test_measurements_of_a_rectangle():
    """2 km x 8 km, standing north-south, centred 5 km west of the reference point."""
    row, col = geo.pixel_of(S.NEMUNAS_POINT)
    mask = np.zeros(geo.SHAPE, bool)
    mask[row - 200:row + 200, col - 300:col - 200] = True
    m = step3.measure(mask, S.NEMUNAS_POINT, [S.NEMUNAS_POINT])
    assert m["area_km2"] == pytest.approx(16)
    assert m["centroid_dx_km"] == pytest.approx(-5, abs=0.03) and m["centroid_dy_km"] == pytest.approx(0, abs=0.03)
    assert m["centroid_bearing_deg"] == pytest.approx(270, abs=0.5)
    assert min(m["axis_deg"], 180 - m["axis_deg"]) == pytest.approx(0, abs=0.5)
    assert m["elongation"] == pytest.approx(4, abs=0.02)
    assert m["max_dist_km"] == pytest.approx(np.hypot(6, 4), abs=0.03)


# ---------------------------------------------------------------- same result
def test_one_scene_from_the_included_example(monkeypatch):
    """8 April 2018, measured now from the map that comes with the project. Needs no downloads."""
    good = pd.read_csv(S.REFERENCE / "plume_metrics.csv")
    good = good[(good.date == "2018-04-08") & good.is_scene_type].iloc[0]
    water = np.load(S.REFERENCE / "water_mask.npz")["water"]
    with monkeypatch.context() as patch:
        patch.setattr(S, "MAPS", S.REFERENCE)
        patch.setattr(geo, "water_mask", lambda: water)
        geo.lagoon_and_sea.cache_clear(), geo.nemunas.cache_clear()
        factors = json.loads((S.REFERENCE / "plume_factors.json").read_text())
        scenes = pd.read_csv(S.REFERENCE / "scenes.csv", dtype={"date": str}).set_index("date")
        conditions = scenes.loc["20180408", ["sun_zenith", "ice_share"]].to_dict()
        background = step3.scene_background(("20180408", conditions))
        _, rows, _ = step3.measure_scene(("20180408", background, factors, conditions))
    geo.lagoon_and_sea.cache_clear(), geo.nemunas.cache_clear()
    row = next(r for r in rows if r["is_scene_type"])
    for name in ("thr_fnu", "area_km2", "centroid_dx_km", "centroid_dy_km", "axis_deg", "elongation", "max_dist_km"):
        assert row[name] == pytest.approx(good[name], abs=0.01), name


def test_factors():
    file = S.DATA / "plume_factors.json"
    if not file.exists():
        pytest.skip("not made yet: run step3 first")
    assert json.loads(file.read_text()) == pytest.approx(json.loads((S.REFERENCE / file.name).read_text()))


def test_all_plumes():
    same_table(S.DATA / "plume_metrics.csv", "plume_metrics.csv", ["date", "thr_label"], tolerance=0.011)


def test_all_scenes():
    same_table(S.DATA / "scene_stats.csv", "scene_stats.csv", ["date"], tolerance=0.011)
