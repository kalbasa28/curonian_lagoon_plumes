"""The map grid, the places on it and the turbidity formulas."""
import numpy as np
import pytest

import settings as S
from plumes import geography as geo
from plumes.turbidity import dogliotti, nechad, nechad_strict


def test_grid_size():
    assert geo.SHAPE == (5560, 3183)


def test_place_to_pixel_and_back():
    for place in [*S.MOUTHS.values(), S.STRAIT, S.GILIJA]:
        row, col = geo.pixel_of(place)
        x, y = geo.pixel_xy()
        assert np.allclose(geo.TO_LONLAT.transform(x[row, col], y[row, col]), place, atol=3e-4)


def test_distance():
    row, col = geo.pixel_of(S.STRAIT)
    assert geo.distance_km([S.STRAIT])[row, col] < 0.02
    assert geo.distance_km([S.STRAIT])[row + 500, col] == pytest.approx(10, abs=0.02)  # 500 pixels of 20 m


def test_nechad_by_hand():
    # 366.14 * 0.05 / (1 - 0.05 / 0.19563) = 24.59 FNU
    assert nechad(np.array(0.05)) == pytest.approx(24.59, abs=0.01)
    assert nechad_strict(0.05) == pytest.approx(24.59, abs=0.01)
    assert np.isnan(nechad_strict(0.12))


def test_dogliotti_changes_from_red_to_infrared():
    red_only = 228.1 * 0.02 / (1 - 0.02 / 0.1641)
    assert dogliotti(0.02, 0.9) == pytest.approx(red_only)
    infrared_only = 3078.9 * 0.05 / (1 - 0.05 / 0.2112)
    assert dogliotti(0.08, 0.05) == pytest.approx(infrared_only)


@pytest.fixture
def places():
    if not (S.DATA / "water_mask.npy").exists():
        pytest.skip("no water mask yet: run step1 first")
    return geo.nemunas(), geo.strait()


def test_lagoon_and_sea_are_separate(places):
    lagoon, sea = geo.lagoon_and_sea()
    assert not (lagoon & sea).any()
    assert 1100 < geo.area_km2(lagoon) < 1600  # the lagoon is about 1580 km2, minus the shore strip


def test_sources_make_sense(places):
    nemunas, strait = places
    assert nemunas["seed"].any() and not (nemunas["seed"] & nemunas["background"]).any()
    assert (nemunas["seed"] <= nemunas["water"]).all()
    assert strait["water"].any() and not (strait["water"] & nemunas["whole_water"]).any()
