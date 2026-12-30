import json

import numpy as np
import pytest

import settings as S
from method_choice import e_run_c2rcc as e

HEADER = """ENVI
samples = 4
lines = 3
data type = 4
byte order = 1
map info = {UTM,1.0,1.0,500000.0,6150000.0,10.0,10.0,34,North,WGS-84}
"""


# ---------------------------------------------------------------- known answers (SNAP itself is not needed)
def test_reads_the_files_snap_writes(tmp_path):
    values = np.arange(12, dtype=">f4").reshape(3, 4)
    values.tofile(tmp_path / "band.img")
    (tmp_path / "band.hdr").write_text(HEADER)
    read, pixel = e.read_band(tmp_path / "band.img")
    assert (read == values).all()
    assert pixel(500025, 6149985) == (1, 2)  # 25 m east and 15 m south of the corner, 10 m pixels


def test_suspended_matter():
    assert e.suspended_matter(1.0, 0.0) == pytest.approx(1.06)


def test_recipe_is_there():
    assert "c2rcc.msi" in e.RECIPE.read_text()


# ---------------------------------------------------------------- the saved result
@pytest.mark.parametrize("network", e.NETWORKS)
def test_saved_suspended_matter(network):
    file = S.STATION_DATA / f"c2rcc_{network}.json"
    if not file.exists():
        pytest.skip("not made yet: run e first (needs SNAP and the L1C scenes)")
    rows = [r for r in json.loads(file.read_text()).values() if r["conc_tsm"] is not None]
    assert len(rows) >= 50 and all(r["conc_tsm"] >= 0 for r in rows)
