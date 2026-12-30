"""Step 5. Does the wind change the plume?

Joins each scene's plume (step 3) with the wind before the image (step 4) and asks:
  1. is the plume centroid pushed downwind?         dx with u, dy with v
  2. does plume size or reach depend on the wind?   area and largest distance with speed, u and v
  3. are plumes larger with E/SE wind than with other winds?
All correlations are Spearman's rank correlation.

Which scenes count ("variants"):
  main             usable, not leaked, at least 0.5 km2, no low-contrast scenes: the headline result
  all              low-contrast scenes included
  no_south         main without plumes that would reach south of 55.20 N
  unclipped        main, with the area that also counts water south of 55.20 N
  strong_contrast  main, only where river water and background differ at least twofold (exploratory)

Needs:  data/plume_metrics.csv, data/wind_scenes.csv
Makes:  data/wind_correlations.csv, data/wind_headline.csv
"""
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

import settings as S

SECTORS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
VARIANTS = ("main", "all", "no_south", "unclipped", "strong_contrast")


def sector(direction_from):
    """Compass sector (45 degrees wide) of a wind direction."""
    return np.array(SECTORS)[((np.asarray(direction_from) + 22.5) // 45 % 8).astype(int)]


def select(plumes, variant="main"):
    """The plumes that count in a variant."""
    p = plumes[plumes.is_scene_type & plumes.usable & (plumes.area_km2 >= S.MIN_PLUME_KM2) & (plumes.leaked == False)]
    keep = pd.Series(True, index=p.index)
    if variant != "all":
        keep &= p.low_contrast != True
    if variant == "no_south":
        keep &= ~(p.south_of_basin_line_km2 > 0)
    if variant == "strong_contrast":
        ratio = p.background_fnu / p.mouth_fnu
        keep &= ratio.where(p.thr_label == "clear", 1 / ratio) >= 2
    p = p[keep]
    if variant == "unclipped":
        p = p.assign(area_km2=p.area_unclipped_km2)
    return p


def load(variant="main"):
    """Selected plumes with their wind, one row per plume."""
    plumes = select(pd.read_csv(S.DATA / "plume_metrics.csv"), variant)
    table = plumes.merge(pd.read_csv(S.DATA / "wind_scenes.csv"), on="date").rename(columns={"thr_label": "plume_type"})
    table["sector"] = sector(table.dir_from_24h)
    table["month"] = pd.to_datetime(table.date).dt.month
    return table


def correlations(table):
    rows = []
    for kind, t in table.groupby("plume_type"):
        if len(t) < 5:
            continue
        for hours in S.WIND_WINDOWS:
            u, v = t[f"u_{hours}h"], t[f"v_{hours}h"]
            wind = {f"u_{hours}h": u, f"v_{hours}h": v, f"speed_{hours}h": np.hypot(u, v)}
            for metric, name in (("centroid_dx_km", "u"), ("centroid_dy_km", "v"), ("area_km2", "speed"),
                                 ("max_dist_km", "speed"), ("area_km2", "u"), ("area_km2", "v")):
                name = f"{name}_{hours}h"
                r, p = spearmanr(t[metric], wind[name], nan_policy="omit")
                rows.append(dict(plume_type=kind, window=f"{hours}h", metric=metric, wind=name,
                                 n=int((t[metric].notna() & wind[name].notna()).sum()),
                                 spearman_r=round(r, 2), p=round(p, 4)))
    return pd.DataFrame(rows)


def headline(table):
    """Median plume area with E/SE wind and with all other winds."""
    rows = []
    for kind, t in table.groupby("plume_type"):
        east = t.dir_from_24h.between(*S.EAST_WIND)
        rows.append(dict(plume_type=kind, n=len(t), median_area=t.area_km2.median(), n_E_SE=int(east.sum()),
                         median_area_E_SE=t.area_km2[east].median(), median_area_other=t.area_km2[~east].median()))
    return pd.DataFrame(rows).round(1)


def run():
    tables = {v: load(v) for v in VARIANTS}
    pd.concat(correlations(t).assign(variant=v) for v, t in tables.items()).to_csv(
        S.DATA / "wind_correlations.csv", index=False)
    summary = pd.concat(headline(t).assign(variant=v) for v, t in tables.items())
    summary.to_csv(S.DATA / "wind_headline.csv", index=False)
    print(summary.to_string(index=False))
