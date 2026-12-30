"""Part G. Can the Nechad formula be tuned to the station, or can a machine-learning model beat it?

Tested only on days the model has not seen:
  by period     fit on two of the three station periods, test on the third (the honest "new year" test)
  within 2026   fit on the first half, test on the second, and the reverse

Uses clear passes where ACOLITE (DSF + glint) does not flag the station.

Needs:  data/station/match_ups.csv (part F), data/station/acolite_dsf_glint.json (part D)
Makes:  data/station/recalibration.csv, figures/26_calibration_models.png, figures/27_calibration_2026.png
"""
import json
import re

import numpy as np
import pandas as pd
from scipy.optimize import curve_fit
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression, RidgeCV
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

import settings as S
from method_choice.f_compare import load as load_match_ups, scores
from plumes.turbidity import formula, nechad_strict

BANDS = ["B1", "B2", "B3", "B4", "B5", "B6", "B7", "B8", "B8A", "B11", "B12"]  # in order of wavelength
USED = BANDS[:9]
SEED = 42


# ---------------------------------------------------------------- data
def period(date):
    if date < "20230201":
        return "2022"
    return "2023" if date < "20240101" else "2025-26"


def band_values(row):
    """ACOLITE names bands by wavelength, which differs between satellites, so they are matched by their order."""
    wavelengths = sorted(int(m.group(1)) for name in row if (m := re.fullmatch(r"rhos_(\d+)_median", name)))
    return {band: row[f"rhos_{w}_median"] for band, w in zip(BANDS, wavelengths)}


def load():
    rows = json.loads((S.STATION_DATA / "acolite_dsf_glint.json").read_text())
    bands = pd.DataFrame([dict(date=name.split("_")[2][:8], **band_values(row)) for name, row in rows.items()])
    bands = bands.drop_duplicates("date")
    table = load_match_ups()
    table = table[table.clear & (table["flags dsf_glint"] == 0) & (table.station > 0)]
    table = table[["date", "station", "L2A Sen2Cor | Nechad"]].merge(bands, on="date")
    table = table.dropna(subset=USED).reset_index(drop=True)
    table["period"] = table.date.map(period)
    table["nechad"] = nechad_strict(table.B4)
    return table


def inputs(t):
    """What the machine-learning models see: all bands (log) and four band ratios that react to sediment."""
    x = pd.DataFrame({b: np.log10(t[b].clip(lower=1e-4)) for b in USED})
    return x.assign(red_green=t.B4 / t.B3, edge_red=t.B5 / t.B4, nir_red=t.B8 / t.B4.clip(lower=1e-4), red_blue=t.B4 / t.B2)


# ---------------------------------------------------------------- models: (days to fit, days to predict) -> FNU
def published(fit, new):
    return new.nechad.to_numpy()


def log_line(column):
    """log10(station) = a + b * log10(satellite)"""
    def model(fit, new):
        fit = fit[fit[column] > 0]
        line = LinearRegression().fit(np.log10(fit[[column]]), np.log10(fit.station))
        return 10 ** line.predict(np.log10(new[[column]].clip(lower=1e-3)))
    return model


def refit_nechad(fit, new):
    """The same formula with its own A and C."""
    curve = lambda rho, a, c: np.log10(np.clip(formula(rho, a, c), 1e-3, None))
    (a, c), _ = curve_fit(curve, fit.B4.to_numpy(), np.log10(fit.station.to_numpy()), p0=(S.NECHAD_A, S.NECHAD_C),
                          bounds=([1, 0.08], [5000, 2.0]), maxfev=20000)
    return np.where(new.B4 < 0.9 * c, formula(new.B4, a, c), np.nan)


def learned(make):
    def model(fit, new):
        return 10 ** make().fit(inputs(fit), np.log10(fit.station)).predict(inputs(new))
    return model


MODELS = {
    "Nechad, published": published,
    "Nechad, log-linear recalibration": log_line("nechad"),
    "Nechad, own A and C": refit_nechad,
    "Sen2Cor Nechad, log-linear recalibration": log_line("L2A Sen2Cor | Nechad"),
    "Ridge regression": learned(lambda: make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 3, 30)))),
    "Random forest": learned(lambda: RandomForestRegressor(500, min_samples_leaf=3, max_features=0.5, random_state=SEED)),
    "Gradient boosting": learned(lambda: HistGradientBoostingRegressor(
        max_depth=3, learning_rate=0.05, max_iter=200, min_samples_leaf=5, random_state=SEED)),
    "Small neural network": learned(lambda: make_pipeline(StandardScaler(), MLPRegressor(
        hidden_layer_sizes=(8,), alpha=1.0, max_iter=5000, random_state=SEED))),
}


# ---------------------------------------------------------------- tests
def predict_unseen(table, groups):
    """Each group is predicted by models fitted on all other groups."""
    result = pd.DataFrame(index=table.index, columns=list(MODELS), dtype=float)
    for group in groups.unique():
        hidden = groups == group
        for name, model in MODELS.items():
            result.loc[hidden, name] = model(table[~hidden], table[hidden])
    return result


def run_tests(table):
    this_year = table[table.period == "2025-26"].sort_values("date").reset_index(drop=True)
    half = pd.Series(np.where(this_year.index < len(this_year) // 2, "first half", "second half"))
    tests = {"by period": (table, table.period), "within 2026": (this_year, half)}
    predictions = {name: (t, g, predict_unseen(t, g)) for name, (t, g) in tests.items()}
    result = pd.DataFrame([{"test": name, "model": m, **scores(t.station, p[m])}
                           for name, (t, _, p) in predictions.items() for m in MODELS])
    return result, predictions


def draw(result, table, groups, predictions, models, file, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, len(models), figsize=(4.3 * len(models), 4.5), sharey=True, constrained_layout=True)
    for ax, model in zip(axes, models):
        for group in sorted(groups.unique()):
            ax.scatter(table.station[groups == group], predictions.loc[groups == group, model], s=20, label=group)
        s = result.set_index("model").loc[model]
        ax.plot((1, 100), (1, 100), "k--", lw=0.8)
        ax.set(xscale="log", yscale="log", xlim=(1, 100), ylim=(1, 100), xlabel="station, FNU")
        ax.set_title(f"{model}\nMdSA {s['MdSA_%']:.0f} %, R²(log) {s.R2_log:.2f}, slope {s.slope_log:.2f}", fontsize=9)
    axes[0].set_ylabel("satellite estimate on unseen days, FNU")
    axes[0].legend(title="tested on", fontsize=7)
    fig.suptitle(f"{title}, N = {len(table)}")
    S.FIGURES.mkdir(exist_ok=True)
    fig.savefig(S.FIGURES / file, dpi=120)
    plt.close(fig)


def recalibration_line(table):
    """The recommended recalibration, fitted on all 2026 days: log10(T) = a + b * log10(Nechad)."""
    t = table[(table.period == "2025-26") & (table.nechad > 0)]
    b, a = np.polyfit(np.log10(t.nechad), np.log10(t.station), 1)
    return a, b


def run():
    table = load()
    result, predictions = run_tests(table)
    result.round(4).to_csv(S.STATION_DATA / "recalibration.csv", index=False)
    names = list(MODELS)
    for test, models, file in (("by period", [names[i] for i in (0, 1, 4, 5)], "26_calibration_models.png"),
                               ("within 2026", names[:2], "27_calibration_2026.png")):
        draw(result[result.test == test], *predictions[test], models, file, f"Test {test}")
    print(result.pivot(index="model", columns="test", values="MdSA_%").round(0).loc[names].to_string())
    a, b = recalibration_line(table)
    print(f"recalibration on 2026: log10(T) = {a:.3f} + {b:.3f} * log10(Nechad)")
