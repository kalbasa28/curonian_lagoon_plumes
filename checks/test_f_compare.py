import numpy as np
import pandas as pd
import pytest

import settings as S
from checks.compare import same_table
from method_choice import f_compare as f


# ---------------------------------------------------------------- known answers
def test_perfect_method():
    truth = pd.Series([1.0, 3, 10, 30, 100])
    s = f.scores(truth, truth)
    assert s["R2_log"] == pytest.approx(1) and s["bias"] == 0 and s["MdSA_%"] == pytest.approx(0)


def test_method_that_always_doubles():
    truth = pd.Series([1.0, 3, 10, 30, 100])
    s = f.scores(truth, 2 * truth)
    assert s["MdSA_%"] == pytest.approx(100) and s["spearman"] == pytest.approx(1) and s["slope_log"] == pytest.approx(1)


def test_band_names_that_differ_between_satellites():
    table = pd.DataFrame({"rhos_664_median": [0.1, np.nan], "rhos_665_median": [np.nan, 0.2]})
    assert f.first_match(table, "rhos_66").tolist() == [0.1, 0.2]


# ---------------------------------------------------------------- same result
def test_scores():
    same_table(S.STATION_DATA / "scores.csv", "station/scores.csv", ["set", "method"])


def test_two_tile_scores():
    same_table(S.STATION_DATA / "scores_two_tiles.csv", "station/scores_two_tiles.csv", ["set", "method"])
