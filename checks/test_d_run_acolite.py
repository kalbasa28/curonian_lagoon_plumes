import json

import numpy as np
import pytest

import settings as S
from method_choice import d_run_acolite as d


# ---------------------------------------------------------------- known answers (ACOLITE itself is not needed)
def test_window_is_centred_on_the_station():
    lon, lat = np.meshgrid(np.linspace(21.0, 21.2, 201), np.linspace(55.6, 55.5, 101))
    values = np.arange(lon.size).reshape(lon.shape)
    centre = d.window(values, lat, lon, (21.13, 55.55))[1, 1]
    row, col = np.unravel_index(centre, lon.shape)
    assert (lon[row, col], lat[row, col]) == pytest.approx((21.13, 55.55), abs=1e-6)


def test_summary_ignores_missing_pixels():
    s = d.summary("red", np.array([[1, 2, 3], [np.nan] * 3, [np.nan] * 3]), np.full((3, 3), np.nan))
    assert s["red_median"] == 2 and s["red_nvalid"] == 3 and s["red_alt"] is None


# ---------------------------------------------------------------- the saved result
@pytest.mark.parametrize("variant", d.VARIANTS)
def test_saved_values(variant):
    file = S.STATION_DATA / f"acolite_{variant}.json"
    if not file.exists():
        pytest.skip("not made yet: run d first (needs ACOLITE and the L1C scenes)")
    rows = json.loads(file.read_text())
    assert len(rows) >= 50
    assert all(any(k.startswith("rhos_") for k in r) for r in rows.values())
