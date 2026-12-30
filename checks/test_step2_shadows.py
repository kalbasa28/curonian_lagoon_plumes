import numpy as np
import pandas as pd
import pytest

import settings as S
from checks.compare import map_summary, same_table
from plumes import step2_shadows as step2


# ---------------------------------------------------------------- known answers
def test_sun_at_midsummer_noon():
    # At noon on 21 June the sun stands 90 - 55.45 + 23.44 = 58 degrees high, in the south
    elevation, azimuth = step2.sun_position("20230621", "10:37")
    assert np.degrees(elevation) == pytest.approx(58.0, abs=0.3)
    assert np.degrees(azimuth) == pytest.approx(180, abs=3)


def test_shadow_falls_away_from_the_sun():
    clouds = np.zeros((101, 101), bool)
    clouds[50, 50] = True
    # sun in the south, 45 degrees high: a cloud at 200 m throws its shadow 200 m north = 10 pixels up
    shadow = step2.shadow_of(clouds, 200, np.radians(45), np.radians(180), 20)
    assert np.argwhere(shadow).tolist() == [[40, 50]]


def test_planted_shadow_is_found():
    """A cloud with a dark patch where a cloud at 1000 m would throw it."""
    n, elevation, azimuth = 700, np.radians(40), np.radians(160)
    clouds = np.zeros((n, n), bool)
    clouds[400:440, 330:370] = True
    shadow = step2.shadow_of(clouds, 1000, elevation, azimuth, S.PIXEL)
    green = np.random.default_rng(0).normal(0.05, 0.001, (n, n)).astype(np.float32)
    green[shadow] *= 0.7
    bands = dict(classes=np.where(clouds, 9, 6), green=green, swir=np.where(clouds, 0.2, 0.005))
    found, height, dip, _ = step2.find_shadows(bands, np.ones((n, n), bool), elevation, azimuth)
    assert abs(height - 1000) <= 100
    assert found[shadow].mean() > 0.99
    assert found.sum() < 4 * shadow.sum()  # does not wipe out the clear water around it


def test_no_clouds_no_shadow():
    n = 200
    bands = dict(classes=np.full((n, n), 6), green=np.full((n, n), 0.05), swir=np.full((n, n), 0.005))
    found, *_ = step2.find_shadows(bands, np.ones((n, n), bool), 0.7, 3.0)
    assert not found.any()


# ---------------------------------------------------------------- same result
def test_cloud_heights():
    same_table(S.DATA / "shadow_filter.csv", "shadow_filter.csv", ["date"])


def test_every_map():
    if not S.MAPS.exists():
        pytest.skip("no maps yet: run step2 first")
    good = pd.read_csv(S.REFERENCE / "map_summary.csv", dtype={"date": str})
    pd.testing.assert_frame_equal(map_summary(S.MAPS), good)
