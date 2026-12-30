import numpy as np
import pandas as pd
import pytest

import settings as S
from checks.compare import same_table
from method_choice import g_recalibrate as g


# ---------------------------------------------------------------- known answers
def made_up_days(n=60):
    """Days on which the station always follows 10 ** (-0.4 + 1.4 log10 Nechad)."""
    nechad = np.logspace(0.3, 1.8, n)
    return pd.DataFrame({"nechad": nechad, "station": 10 ** (-0.4 + 1.4 * np.log10(nechad)), "period": "2025-26"})


def test_line_is_recovered():
    assert g.recalibration_line(made_up_days()) == pytest.approx((-0.4, 1.4))
    days = made_up_days()
    assert g.log_line("nechad")(days[::2], days[1::2]) == pytest.approx(days.station[1::2].to_numpy())


def test_models_never_see_the_days_they_are_tested_on(monkeypatch):
    seen = []

    def spy(fit, new):
        seen.append(set(fit.index) & set(new.index))
        return np.ones(len(new))
    monkeypatch.setattr(g, "MODELS", {"spy": spy})
    days = made_up_days()
    result = g.predict_unseen(days, pd.Series(np.arange(len(days)) % 3))
    assert seen == [set()] * 3 and result.spy.notna().all()


# ---------------------------------------------------------------- same result
def test_scores_on_unseen_days():
    # the random forest and the neural network change a little between library versions
    loose = {"MdSA_%": 1.0, "RMSE": 0.3, "bias": 0.3, "R2_log": 0.01, "spearman": 0.02, "slope_log": 0.02,
             "intercept_log": 0.02}
    same_table(S.STATION_DATA / "recalibration.csv", "station/recalibration.csv", ["test", "model"], loose=loose)
