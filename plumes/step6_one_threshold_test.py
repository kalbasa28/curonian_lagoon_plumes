"""Step 6. Side test: would one fixed turbidity threshold work for all scenes (as in Gangloff et al. 2017)?

Around the river mouths, take the 95th percentile of turbidity in square boxes of growing size. Next to a turbid
river mouth it starts high, falls as the box grows, and settles at the background value. That settled value is
the threshold in the Rhône study. In this lagoon the Nemunas water is usually CLEARER than the lagoon, so the
curve rises instead of falling. This is why step 3 compares each scene with its own background. The same test in front of the
Klaipėda Strait, where turbid lagoon water meets the clear sea, shows that the method itself works as in the Rhône
study. The strait is used for nothing else.

Needs:  data/maps, data/scenes.csv
Makes:  data/threshold_boxes.csv, data/threshold_summary.csv
"""
from multiprocessing import Pool

import numpy as np
import pandas as pd

import settings as S
from plumes import geography as geo
from plumes.step3_outlines import is_usable, scene_conditions

BOX_KM = np.arange(1, 26)  # half-size of the box


def percentile_in_boxes(turbidity, water, distance):
    result = []
    for size in BOX_KM:
        values = turbidity[water & (distance <= size)]
        values = values[np.isfinite(values)]
        result.append(np.percentile(values, 95) if len(values) > 50 else np.nan)
    return np.array(result)


def settled_value(curve, tolerance=0.03, steps=3):
    """First value that changes by less than 3 % over the next three boxes (NaN if never)."""
    for i in range(len(curve) - steps):
        ahead = curve[i:i + steps + 1]
        if np.isfinite(ahead).all() and (abs(ahead - curve[i]) / curve[i]).max() < tolerance:
            return curve[i]
    return np.nan


def one_scene(job):
    date, conditions = job
    turbidity, rows = geo.load_turbidity(date), []
    for name, source in (("nemunas", geo.nemunas()), ("strait", geo.strait())):
        if not is_usable(turbidity, source, conditions):
            continue
        distance = geo.box_distance_km(source["point"])
        curve = percentile_in_boxes(turbidity, source["water"], distance)
        rows += [dict(date=date, source=name, box_km=b, p95=p) for b, p in zip(BOX_KM, curve)]
    return rows


def summarise(boxes):
    rows = []
    for name, table in boxes.groupby("source"):
        curves = table.pivot(index="date", columns="box_km", values="p95")
        settled = pd.Series([settled_value(c) for c in curves.values]).dropna()
        rows.append(dict(source=name, n_scenes=len(curves),
                         share_mouth_clearer_than_surroundings=(curves[2] < curves[25]).mean(),
                         one_threshold_fnu=settled.median(), quarter_of_scenes_below=settled.quantile(.25),
                         quarter_of_scenes_above=settled.quantile(.75)))
    return pd.DataFrame(rows).round(2)


def run():
    conditions = scene_conditions()
    with Pool(4) as pool:
        rows = [r for part in pool.map(one_scene, [(d, conditions[d]) for d in geo.map_dates()]) for r in part]
    boxes = pd.DataFrame(rows).round(3)
    boxes.to_csv(S.DATA / "threshold_boxes.csv", index=False)
    summary = summarise(boxes)
    summary.to_csv(S.DATA / "threshold_summary.csv", index=False)
    print(summary.to_string(index=False))
