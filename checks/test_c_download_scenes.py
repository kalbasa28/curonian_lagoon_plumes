import pytest

import settings as S
from method_choice import c_download_scenes as c


# ---------------------------------------------------------------- known answer
def test_dates_are_spread_evenly():
    assert c.spread_dates([f"{i:02d}" for i in range(21)], 5) == ["00", "05", "10", "15", "20"]


# ---------------------------------------------------------------- the saved result
def test_scenes_are_complete():
    scenes = list((S.DATA / "l1c").glob("*/*.SAFE"))
    if not scenes:
        pytest.skip("not downloaded: run c first (about 60 GB)")
    for scene in scenes:
        assert (scene / "MTD_MSIL1C.xml").exists(), scene.name
        assert len(list(scene.glob("GRANULE/*/IMG_DATA/*_B*.jp2"))) == 13, scene.name
