"""Step 3. Turbidity maps -> plume outlines and measurements.

A plume is water that clearly differs from the ordinary water of that day and is connected to a river mouth.

  1. background: median turbidity of lagoon water far from the mouths (zones are defined in geography.nemunas)
  2. type: water at the mouths clearer than the background = clear plume, more turbid = turbid plume
  3. cutoff, from the data: how far do the clearest and the most turbid 10 % of background water usually lie from
     the background median? The median over all scenes gives one factor for clear and one for turbid plumes.
  4. outline: smoothed water beyond the cutoff that touches a mouth. The plume is only measured north of
     55.20 N, like its background.
  5. measurements: area, centroid, main direction, elongation, largest distance

Scenes that are left out: the sun was too low, ice on the northern lagoon, or clouds over the mouths or over more than
half of the background zone.

Two warning flags: `leaked` = the "plume" covers more than half of all water. `low_contrast` = even the water at
the mouth does not pass the cutoff, so there is no distinct plume.

Needs:  data/maps, data/water_mask.npy, data/scenes.csv
Makes:  data/plume_metrics.csv, data/scene_stats.csv, data/plume_factors.json, data/plume_outlines.geojson
"""
import json
from multiprocessing import Pool

import numpy as np
import pandas as pd
import rasterio.features
import shapely
from scipy import ndimage as ndi
from shapely.geometry import MultiPolygon, Polygon, mapping, shape
from shapely.ops import unary_union

import settings as S
from plumes import geography as geo


# ---------------------------------------------------------------- background and cutoff
def seen_share(turbidity, zone):
    return np.isfinite(turbidity[zone]).mean()


def background_of(turbidity, zone):
    """Median of the zone, and its 10th and 90th percentile relative to the median. None if too little is visible."""
    values = turbidity[zone]
    values = values[np.isfinite(values)]
    if len(values) <= 1000 or len(values) < S.MIN_BACKGROUND_VALID * zone.sum():
        return None
    median = np.median(values)
    low, high = (np.percentile(values, q) / median for q in (10, 90))
    return dict(median=median, low=low, high=high)


def factors_from(backgrounds):
    """Cutoff factors: how far the outer 10 % of background water lies from the median, typical over all scenes."""
    return dict(clear=float(np.median([1 / b["low"] for b in backgrounds])),
                turbid=float(np.median([b["high"] for b in backgrounds])), n_scenes=len(backgrounds))


def cutoffs(background, factors):
    """{plume type: cutoff in FNU}"""
    return {"turbid": factors["turbid"] * background, "clear": background / factors["clear"]}


# ---------------------------------------------------------------- outline
def smooth(turbidity):
    """Median filter that keeps no-data pixels empty."""
    empty = ~np.isfinite(turbidity)
    if empty.all():
        return turbidity
    filled = np.where(empty, np.nanmedian(turbidity), turbidity)
    result = ndi.median_filter(filled, S.SMOOTH)
    result[empty] = np.nan
    return result


def connected_to(seed, candidate):
    """The parts of `candidate` that touch the seed area (diagonal contact counts)."""
    pieces, _ = ndi.label(candidate, structure=np.ones((3, 3)))
    touching = np.unique(pieces[seed & candidate])
    touching = touching[touching > 0]
    return np.isin(pieces, touching) if len(touching) else np.zeros_like(candidate)


def plume_mask(turbidity, water, seed, cutoff, kind):
    beyond = turbidity <= cutoff if kind == "clear" else turbidity >= cutoff
    return connected_to(seed, water & beyond)


def outline_feature(mask, **properties):
    """The outline for drawing, as a GeoJSON feature in lon/lat: specks and holes under 0.05 km2 are dropped and
    the line is simplified to 40 m. Measurements always use the full mask."""
    shapes = rasterio.features.shapes(mask.astype(np.uint8), mask=mask, transform=geo.TRANSFORM)
    merged = unary_union([shape(s) for s, _ in shapes])
    pieces = getattr(merged, "geoms", [merged])
    big = lambda ring: Polygon(ring).area >= 0.05e6
    kept = [Polygon(p.exterior, [h for h in p.interiors if big(h)]) for p in pieces if p.area >= 0.05e6]
    if not kept:
        return None
    line = MultiPolygon(kept).simplify(40)
    line = shapely.transform(line, lambda xy: np.column_stack(geo.TO_LONLAT.transform(xy[:, 0], xy[:, 1])))
    return {"type": "Feature", "properties": properties, "geometry": mapping(line)}


# ---------------------------------------------------------------- measurements
def measure(mask, point, mouths):
    """Area, centroid (as offset from `point`), direction and shape, largest distance from the nearest mouth."""
    result = dict(area_km2=geo.area_km2(mask))
    if mask.sum() < 25:  # under 0.01 km2: nothing to measure
        return result
    all_x, all_y = geo.pixel_xy()
    x, y = all_x[mask], all_y[mask]
    cx, cy = x.mean(), y.mean()
    px, py = geo.TO_UTM.transform(*point)
    dx, dy = (cx - px) / 1000, (cy - py) / 1000
    lon, lat = geo.TO_LONLAT.transform(cx, cy)
    # main axis = direction in which the pixels are spread most
    spread, directions = np.linalg.eigh(np.cov(np.vstack([x - cx, y - cy])))
    main = directions[:, 1]
    farthest = np.min([np.hypot(x - mx, y - my) for mx, my in (geo.TO_UTM.transform(*m) for m in mouths)], axis=0)
    result.update(centroid_lon=lon, centroid_lat=lat, centroid_dx_km=dx, centroid_dy_km=dy,
                  centroid_bearing_deg=np.degrees(np.arctan2(dx, dy)) % 360, centroid_dist_km=np.hypot(dx, dy),
                  axis_deg=np.degrees(np.arctan2(main[0], main[1])) % 180,
                  elongation=np.sqrt(spread[1] / max(spread[0], 1e-9)), max_dist_km=farthest.max() / 1000)
    return result


# ---------------------------------------------------------------- one scene, all scenes
def scene_conditions():
    """{date: sun angle and ice share}, measured in step 1"""
    table = pd.read_csv(S.DATA / "scenes.csv", dtype={"date": str}).set_index("date")
    return table[["sun_zenith", "ice_share"]].to_dict("index")


def sun_is_high_enough(conditions):
    return conditions["sun_zenith"] <= S.MAX_SUN_ZENITH


def is_free_of_ice(conditions):
    return conditions["ice_share"] < S.MAX_ICE_SHARE


def scene_background(job):
    date, conditions = job
    if not (sun_is_high_enough(conditions) and is_free_of_ice(conditions)):
        return None
    return background_of(geo.load_turbidity(date), geo.nemunas()["background"])


def is_usable(turbidity, area, conditions):
    """Was the sun high enough and is enough water near the source visible? For the lagoon also: is there no ice, and is
    enough of the background zone visible?"""
    if not sun_is_high_enough(conditions):
        return False
    near = area["water"] & (geo.box_distance_km(area["point"]) <= S.NEAR_KM)
    return bool(seen_share(turbidity, near) >= S.MIN_NEAR_VALID and (
        "background" not in area or (
            is_free_of_ice(conditions) and seen_share(turbidity, area["background"]) >= S.MIN_BACKGROUND_VALID)))


def measure_scene(job):
    """Returns the scene summary, one row per plume type (clear, turbid), and the outlines."""
    date, background, factors, conditions = job
    background = (background or {}).get("median", np.nan)
    area = geo.nemunas()
    lagoon = area["whole_water"]
    turbidity = geo.load_turbidity(date)
    smoothed = smooth(turbidity)
    day = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    seen = turbidity[lagoon]
    seen = seen[np.isfinite(seen)]
    usable = is_usable(turbidity, area, conditions)
    at_mouth = smoothed[area["seed"]]
    mouth = np.nanmedian(at_mouth) if np.isfinite(at_mouth).any() else np.nan
    kind_today = "turbid" if mouth >= background else "clear"
    scene = dict(date=day, valid_frac=round(len(seen) / lagoon.sum(), 3),
                 lagoon_median_fnu=np.median(seen) if len(seen) else np.nan,
                 lagoon_p90_fnu=np.percentile(seen, 90) if len(seen) else np.nan,
                 usable=usable, background_fnu=background, mouth_fnu=mouth,
                 plume_type=kind_today if usable and np.isfinite(background) else "")
    rows, outlines = [], []
    for kind, cutoff in cutoffs(background, factors).items():
        row = dict(date=day, thr_label=kind, thr_fnu=round(cutoff, 2), usable=usable,
                   is_scene_type=kind == kind_today, background_fnu=background, mouth_fnu=mouth)
        if usable and np.isfinite(cutoff):
            mask = plume_mask(smoothed, area["water"], area["seed"], cutoff, kind)
            row["low_contrast"] = bool(mouth > cutoff if kind == "clear" else mouth < cutoff)
            row.update(measure(mask, area["point"], area["mouths"]))
            row["domain_frac"] = mask.sum() / max(np.isfinite(turbidity[lagoon]).sum(), 1)
            # for comparison only: the plume without the limit at BASIN_LAT
            whole = plume_mask(smoothed, lagoon, area["seed"], cutoff, kind)
            row["area_unclipped_km2"] = geo.area_km2(whole)
            row["south_of_basin_line_km2"] = geo.area_km2(whole & ~area["water"])
            row["leaked"] = row["domain_frac"] > S.MAX_DOMAIN_SHARE
            outline = outline_feature(mask, date=day, threshold=kind)
            if outline:
                outlines.append(outline)
        rows.append(row)
    return scene, rows, outlines


def run():
    dates, conditions = geo.map_dates(), scene_conditions()
    with Pool(4) as pool:
        backgrounds = dict(zip(dates, pool.map(scene_background, [(d, conditions[d]) for d in dates])))
    factors = factors_from([b for b in backgrounds.values() if b])
    with Pool(4) as pool:
        results = pool.map(measure_scene, [(d, backgrounds[d], factors, conditions[d]) for d in dates])
    (S.DATA / "plume_factors.json").write_text(json.dumps(factors, indent=1))
    pd.DataFrame([scene for scene, _, _ in results]).round(3).to_csv(S.DATA / "scene_stats.csv", index=False)
    pd.DataFrame([r for _, rows, _ in results for r in rows]).round(3).to_csv(S.DATA / "plume_metrics.csv", index=False)
    features = [o for _, _, outlines in results for o in outlines]
    (S.DATA / "plume_outlines.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": features}))
    print(f"{len(dates)} scenes; cutoff factors: clear {factors['clear']:.2f}, turbid {factors['turbid']:.2f}")
