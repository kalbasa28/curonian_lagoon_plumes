"""Part F. Which satellite method agrees best with the station?

Every method gives a turbidity for each clear pass. Each is compared with the station median within an hour:
  - Sen2Cor reflectance     with the Nechad and Dogliotti formulas (also after subtracting the short-wave infrared)
  - ACOLITE, four variants  with both formulas; "unmasked" = also where ACOLITE flags the pixel as doubtful
  - C2RCC, two networks     its own suspended matter (g/m3, read as FNU) and its reflectance with both formulas
Headline numbers use the "common set": days on which every method (C2RCC aside) has a value.

Needs:  the files parts A, B, D and E left in data/station
Makes:  data/station/match_ups.csv     one row per pass, one column per method
        data/station/scores.csv        agreement of every method
        data/station/scores_two_tiles.csv   the 12 dates on which RAdCor works
        figures/20_ac_scatter.png, figures/28_c2rcc_scatter.png
"""
import json

import numpy as np
import pandas as pd

import settings as S
from method_choice import a_station_record as station
from plumes.turbidity import dogliotti, nechad_strict as nechad

ACOLITE = {"dsf": "ACOLITE DSF (tiled)", "dsf_fixed_glint": "ACOLITE DSF fixed + glint",
           "dsf_glint": "ACOLITE DSF + glint", "radcor": "ACOLITE RAdCor"}
C2RCC = {"C2RCC-Nets": "C2RCC", "C2X-COMPLEX-Nets": "C2X-COMPLEX"}


# ---------------------------------------------------------------- agreement
def scores(truth, estimate):
    """How well the estimate agrees with the station. Logarithms, because turbidity spans 1 to 100 FNU."""
    ok = truth.notna() & estimate.notna() & (truth > 0) & (estimate > 0)
    y, x = truth[ok], estimate[ok]
    if len(y) < 5:
        return {"N": len(y)}
    log_y, log_x, log_ratio = np.log10(y), np.log10(x), np.log(x / y)
    slope, intercept = np.polyfit(log_y, log_x, 1)
    return {"N": len(y), "R2_log": np.corrcoef(log_y, log_x)[0, 1] ** 2,
            "spearman": np.corrcoef(x.rank(), y.rank())[0, 1],
            "RMSE": np.sqrt(((x - y) ** 2).mean()), "bias": (x - y).mean(),
            "MdSA_%": 100 * (np.exp(np.median(np.abs(log_ratio))) - 1),  # typical error (Morley et al. 2018)
            "slope_log": slope, "intercept_log": intercept}


# ---------------------------------------------------------------- one column per method
def first_match(table, start, end="_median"):
    """ACOLITE names bands by wavelength, which differs a little between the satellites (rhos_664, 665, 667)."""
    names = [c for c in table if c.startswith(start) and c.endswith(end)]
    return table[names].astype(float).bfill(axis=1).iloc[:, 0] if names else pd.Series(np.nan, index=table.index)


def sen2cor_columns():
    s = pd.read_csv(S.STATION_DATA / "sentinel2_l2a.csv", parse_dates=["time_utc"])
    red, nir, swir = s.B4_median, s.B8A_median, s.B11_median
    return pd.DataFrame({
        "date": s.time_utc.dt.strftime("%Y%m%d"), "time_utc": s.time_utc, "cloud_score": s.cs_cdf_median,
        "blue": s.B2_median,
        # chlorophyll peak at 705 nm relative to red: 0.5 or more looks like an algal bloom
        "bloom_index": (s.B5_median - (red + s.B6_median) / 2) / red,
        "L2A Sen2Cor | Nechad": nechad(red), "L2A Sen2Cor | Dogliotti": dogliotti(red, nir),
        "L2A Sen2Cor − SWIR | Nechad": nechad(red - swir),
        "L2A Sen2Cor − SWIR | Dogliotti": dogliotti(red - swir, nir - swir)})


def acolite_table(file):
    rows = json.loads((S.STATION_DATA / file).read_text())
    table = pd.DataFrame(list(rows.values()))
    table["date"] = [n if n.isdigit() else n.split("_")[2][:8] for n in rows]
    return table


def acolite_columns(variant):
    table, name = acolite_table(f"acolite_{variant}.json"), ACOLITE[variant]
    red, nir = first_match(table, "rhos_66"), first_match(table, "rhos_86")
    return pd.DataFrame({
        "date": table.date,
        f"{name} | Nechad": first_match(table, "TUR_Nechad2016_66"),
        f"{name} | Dogliotti": first_match(table, "TUR_Dogliotti2015"),
        f"{name} unmasked | Nechad": nechad(red), f"{name} unmasked | Dogliotti": dogliotti(red, nir),
        f"flags {variant}": table.l2_flags_median})


def c2rcc_columns(network):
    table = pd.DataFrame(json.loads((S.STATION_DATA / f"c2rcc_{network}.json").read_text()).values())
    name = C2RCC[network]
    return pd.DataFrame({"date": table.date, f"{name} | TSM": table.conc_tsm, f"{name} | Nechad": nechad(table.rhow_B4),
                         f"{name} | Dogliotti": dogliotti(table.rhow_B4, table.rhow_B8A)})


def match_ups(minutes=S.MATCH_MINUTES):
    """One row per pass: station value, all methods, and two marks: `clear` and `common`."""
    table = sen2cor_columns()
    table["station"] = station.median_around(table.time_utc, station.trusted(station.load()), minutes)
    for variant in ACOLITE:
        table = table.merge(acolite_columns(variant), on="date", how="left")
    table["clear"] = (table.cloud_score >= S.CLEAR_SCORE) & (table.blue < S.MAX_BLUE) & table.station.notna()
    # methods that work on at least 80 % of the clear passes decide the common set
    share = table.loc[table.clear, methods(table)].notna().mean()
    table["common"] = table.clear & table[share.index[share >= 0.8]].notna().all(axis=1)
    for network in C2RCC:
        table = table.merge(c2rcc_columns(network), on="date", how="left")
    return table


def methods(table):
    return [c for c in table if " | " in c]


def score_table(table, days, label):
    return pd.DataFrame([{"set": label, "method": m, **scores(table.station[days], table.loc[days, m])}
                         for m in methods(table)])


def two_tile_scores(table):
    """RAdCor against the chosen variant, both on two joined tiles."""
    for variant in ("radcor", "dsf_glint"):
        rows = acolite_table(f"acolite_{variant}_two_tiles.json")
        extra = pd.DataFrame({"date": rows.date, f"{ACOLITE[variant]} (2 tiles) | Nechad": nechad(first_match(rows, "rhos_66"))})
        table = table.merge(extra, on="date", how="left")
    both = table[[f"{ACOLITE[v]} (2 tiles) | Nechad" for v in ("radcor", "dsf_glint")]].notna().all(axis=1)
    return score_table(table, both, "two-tile dates").query("N >= 5")


# ---------------------------------------------------------------- figure
def draw_scatter(table, columns, file, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    days, limits = table[table.common], (0.5, 300)
    n_rows = int(np.ceil(len(columns) / 4))
    fig, axes = plt.subplots(n_rows, 4, figsize=(17, 4.2 * n_rows), squeeze=False, constrained_layout=True)
    for ax, method in zip(axes.flat, columns):
        points = ax.scatter(days.station, days[method].clip(lower=0.3), c=days.bloom_index, cmap="viridis", s=24,
                            edgecolor="k", lw=0.3, vmin=-0.2, vmax=1)
        ax.plot(limits, limits, "k--", lw=0.8)
        ax.set(xscale="log", yscale="log", xlim=limits, ylim=limits, xlabel="station, FNU", ylabel="satellite, FNU")
        ax.set_title(method, fontsize=9)
        s = scores(days.station, days[method])
        ax.text(0.03, 0.97, f"N={s['N']}  R²(log)={s['R2_log']:.2f}  ρ={s['spearman']:.2f}\nMdSA={s['MdSA_%']:.0f} %  "
                f"bias={s['bias']:+.1f} FNU", transform=ax.transAxes, va="top", fontsize=8)
    for ax in axes.flat[len(columns):]:
        ax.axis("off")
    fig.colorbar(points, ax=axes, shrink=0.5, label="bloom index (0.5 or more: bloom-like)")
    fig.suptitle(f"{title}: the same {len(days)} passes for every method")
    S.FIGURES.mkdir(exist_ok=True)
    fig.savefig(S.FIGURES / file, dpi=120)
    plt.close(fig)


def load():
    return pd.read_csv(S.STATION_DATA / "match_ups.csv", dtype={"date": str}, parse_dates=["time_utc"])


def run():
    table = match_ups()
    table.to_csv(S.STATION_DATA / "match_ups.csv", index=False)
    result = pd.concat([score_table(table, table.clear, "all clear"), score_table(table, table.common, "common set")])
    result.round(4).to_csv(S.STATION_DATA / "scores.csv", index=False)
    two_tile_scores(table).round(4).to_csv(S.STATION_DATA / "scores_two_tiles.csv", index=False)
    c2rcc = [m for m in methods(table) if m.startswith("C2")]
    working = [m for m in methods(table) if m not in c2rcc and table.loc[table.clear, m].notna().mean() >= 0.8]
    draw_scatter(table, working, "20_ac_scatter.png", "Satellite and station turbidity")
    draw_scatter(table, ["L2A Sen2Cor | Nechad", "ACOLITE DSF + glint | Nechad"] + c2rcc, "28_c2rcc_scatter.png",
                 "C2RCC against Sen2Cor and ACOLITE")
    show = result[(result["set"] == "common set") & result.method.str.contains("Nechad|TSM") & (result.N > 5)]
    print(show[["method", "N", "R2_log", "spearman", "MdSA_%", "bias"]].round(2).to_string(index=False))
