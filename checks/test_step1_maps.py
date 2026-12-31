import numpy as np
import pytest

import settings as S
from checks.compare import same_table
from plumes import geography as geo, step1_maps as step1


# ---------------------------------------------------------------- known answers
def test_tiles_are_shifted_to_agree():
    """Four tiles that are too bright or too dark by a known amount must come out equal, with and without overlaps."""
    good, water = np.full(geo.SHAPE, 0.050, np.float32), np.ones(geo.SHAPE, bool)
    r, c = step1.SEAM_ROW, step1.SEAM_COL
    good[:r, :c] -= 0.010
    good[r:, c:] += 0.004
    good[r:, :c] += 0.020
    # what the overlaps would show: each tile against its neighbour, before any shift
    for measured in ({}, dict(north_west=0.010, south_east=-0.004, south_west=-0.016)):
        band = good.copy()
        shifts = step1.match_tiles(band, water, measured)
        assert shifts == pytest.approx(dict(north_west=0.010, south_east=-0.004, south_west=-0.020), abs=1e-5)
        assert np.allclose(band, 0.050, atol=1e-5)


def test_difference_between_overlapping_tiles():
    shape = (60, 60)
    good = dict(blue=np.full(shape, 300), green=np.full(shape, 400), red=np.full(shape, 350), swir=np.full(shape, 50),
                classes=np.full(shape, step1.WATER))
    tile = good | {"red": good["red"] - 20}
    tile["classes"] = good["classes"].copy()
    tile["classes"][:10], tile["red"][:10] = 9, 2000  # a cloud in one tile must not count
    result = step1.tile_difference(tile, good)
    assert result["clean_pixels"] == 50 * 60
    assert result["red"] == pytest.approx(0.0020, abs=1e-6) and result["blue"] == 0
    tile["classes"][:40] = 9
    assert "red" not in step1.tile_difference(tile, good)  # too cloudy


def test_only_clear_water_gets_a_value():
    bands = {k: np.full(geo.SHAPE, v, np.float32) for k, v in dict(blue=.03, green=.04, red=.05, swir=.005).items()}
    bands["classes"] = np.full(geo.SHAPE, step1.WATER, np.uint8)
    bands["swir"][0, 0], bands["blue"][0, 1], bands["classes"][0, 2], bands["red"][0, 3] = 0.03, 0.09, 3, 0
    water = np.ones(geo.SHAPE, bool)
    water[0, 4] = False
    values, _, _ = step1.turbidity_map(bands, water)
    assert (values[0, :5] == 0).all()  # cloud, haze, shadow, no image, land
    assert values[0, 5] == 246         # red 0.05 = 24.6 FNU, stored times ten


def test_ice_is_white_or_called_ice():
    shape = (10, 10)
    bands = dict(blue=np.full(shape, .05), green=np.full(shape, .06), infrared=np.full(shape, .03),
                 swir=np.full(shape, .01), classes=np.full(shape, step1.WATER))
    water = np.ones(shape, bool)
    assert step1.ice_share(bands, water) == 0
    bands["classes"][0] = step1.SNOW_ICE                                     # 10 pixels that Sen2Cor calls ice
    bands["blue"][1], bands["green"][1], bands["infrared"][1] = .3, .3, .25  # 10 white pixels that it missed
    bands["green"][2] = .12                                                  # a green bloom is not ice
    bands["classes"][9] = 9                                                  # 10 cloudy pixels do not count
    assert step1.ice_share(bands, water) == pytest.approx(20 / 90)


# ---------------------------------------------------------------- same result
def test_tile_overlaps():
    same_table(S.DATA / "tile_overlap.csv", "tile_overlap.csv", ["date", "part"], tolerance=0.00001)


def test_tile_shifts():
    same_table(S.DATA / "scenes.csv", "scenes.csv", ["date"], tolerance=0.0002)


def test_water_mask():
    if not (S.DATA / "water_mask.npy").exists():
        pytest.skip("no water mask yet: run step1 first")
    good = np.load(S.REFERENCE / "water_mask.npz")["water"]
    assert (np.load(S.DATA / "water_mask.npy") != good).sum() == 0


def test_a_map_for_every_scene():
    if not S.RAW_MAPS.exists():
        pytest.skip("no maps yet: run step1 first")
    assert geo.map_dates(S.RAW_MAPS) == sorted(step1.scene_list().date)
