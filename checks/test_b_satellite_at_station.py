import pandas as pd
import pytest

import settings as S
from method_choice import b_satellite_at_station as b


# ---------------------------------------------------------------- known answers (no Earth Engine login needed)
def test_window_is_three_by_three_pixels_around_the_point():
    west, south, east, north = b.window_corners(S.SAMPLE_POINT)
    x, y = b.TO_UTM.transform(*S.SAMPLE_POINT)
    assert (east - west, north - south) == (30, 30)
    assert west + 10 <= x < east - 10 and south + 10 <= y < north - 10


def test_one_row_per_day_and_reflectance_scale():
    t = pd.Timestamp("2024-07-01 09:50", tz="UTC").value // 10 ** 6
    raw = pd.DataFrame({"t": [t, t], "id": ["x_T34UEG", "x_T34UDG"], "B4_median": [600, 500], "cs_cdf_median": [.9, .9]})
    table = b.tidy(raw)
    assert len(table) == 1 and table.tile.iloc[0] == "T34UDG"
    assert table.B4_median.iloc[0] == pytest.approx(0.05) and table.cs_cdf_median.iloc[0] == 0.9


# ---------------------------------------------------------------- the saved result
@pytest.mark.parametrize("product", b.PRODUCTS)
def test_saved_table(product):
    file = S.STATION_DATA / f"sentinel2_{product}.csv"
    if not file.exists():
        pytest.skip("not made yet: run b first (needs an Earth Engine login)")
    table = pd.read_csv(file)
    assert table.date.is_unique and len(table) > 500
    assert table.B4_median.dropna().between(-0.1, 2).all()
