import numpy as np
import pytest

import settings as S
from checks.compare import same_table
from plumes import step6_one_threshold_test as step6


# ---------------------------------------------------------------- known answers
def test_settles_at_the_background():
    curve = 10 + 40 * np.exp(-np.arange(25) / 2)  # falls from 50 to 10
    assert step6.settled_value(curve) == pytest.approx(10, rel=0.05)


def test_never_settles():
    assert np.isnan(step6.settled_value(np.arange(1, 26) ** 2.0))


def test_percentile_in_boxes():
    values = np.tile(np.arange(100.0), (100, 1))
    distance = np.tile(np.arange(100) / 10, (100, 1))  # 0 to 9.9 km
    curve = step6.percentile_in_boxes(values, np.ones_like(values, bool), distance)
    assert curve[0] == pytest.approx(10, abs=0.6)   # box of 1 km holds the values 0 to 10
    assert curve[-1] == pytest.approx(94, abs=0.6)  # the largest box holds everything


# ---------------------------------------------------------------- same result
def test_summary():
    same_table(S.DATA / "threshold_summary.csv", "threshold_summary.csv", ["source"], tolerance=0.02)
