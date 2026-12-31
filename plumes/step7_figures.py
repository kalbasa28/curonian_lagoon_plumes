"""Step 7. The figures of the paper. One function per figure, named after the picture file it makes.

Needs:  the results of steps 1 to 6 (each function reads only what it draws)
Makes:  figures/*.png
"""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio.features
import shapely
from matplotlib.colors import LinearSegmentedColormap, LogNorm
from scipy.stats import spearmanr
from shapely.geometry import shape

import settings as S
from plumes import geography as geo
from plumes import step5_wind_vs_plume as wind

BLUE, ORANGE, PURPLE, MOUTH, INK, PALE = "#257de0", "#f47230", "#6a4ce2", "#f2a600", "#191919", "#e6e6e6"
OUTLINE, LAND, NO_DATA = "#d6007a", "#dbe3dc", "#96a09e"
TURBIDITY_COLOURS = LinearSegmentedColormap.from_list(
    "turbidity", ["#e9f6ab", "#d9ce7a", "#c8a755", "#ad8341", "#8a653b", "#624a34", "#221f1b"])
STYLE = {"font.size": 9, "axes.edgecolor": "#666666", "axes.labelcolor": INK, "xtick.color": "#666666",
         "ytick.color": "#666666", "axes.spines.top": False, "axes.spines.right": False}
EXTENT = np.array([geo.MAP_BOX[0], geo.MAP_BOX[2], geo.MAP_BOX[1], geo.MAP_BOX[3]]) / 1000  # km, for imshow
VIEWS = {"whole": (20.42, 54.88, 21.38, 55.75), "nemunas": (20.95, 55.17, 21.33, 55.65)}  # lon/lat windows


# ---------------------------------------------------------------- small helpers
def save(fig, name):
    S.FIGURES.mkdir(exist_ok=True)
    fig.savefig(S.FIGURES / f"{name}.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def km(place):
    return np.array(geo.TO_UTM.transform(*place)) / 1000


def set_view(ax, view):
    west, south, east, north = VIEWS[view]
    (x0, y0), (x1, y1) = km((west, south)), km((east, north))
    ax.set(xlim=(x0, x1), ylim=(y0, y1), xticks=[], yticks=[], aspect="equal")
    for side in ax.spines.values():
        side.set_visible(True)


def mark(ax, places, names=False):
    for name, place in places.items():
        x, y = km(place)
        ax.plot(x, y, "o", ms=5, mfc=MOUTH, mec=INK, mew=0.6, zorder=5)
        if names:
            ax.annotate(name, (x, y), (6, -3), textcoords="offset points", fontsize=8, zorder=6,
                        bbox=dict(fc="white", ec="none", alpha=0.75, pad=1))


def true_colour(date):
    return plt.imread(S.COLOUR / f"rgb_{date}.png")[..., :3]


def draw_turbidity(ax, values):
    ground = np.where(geo.water_mask(), 1, 0)
    ax.imshow(ground, extent=EXTENT, cmap=matplotlib.colors.ListedColormap([LAND, NO_DATA]), interpolation="nearest")
    return ax.imshow(np.ma.masked_invalid(values), extent=EXTENT, cmap=TURBIDITY_COLOURS, norm=LogNorm(1, 60),
                     interpolation="nearest")


def load_outlines():
    """{(date, type): outline in UTM metres}"""
    features = json.loads((S.DATA / "plume_outlines.geojson").read_text())["features"]
    to_utm = lambda xy: np.column_stack(geo.TO_UTM.transform(xy[:, 0], xy[:, 1]))
    return {(p["date"], p["threshold"]): shapely.transform(shape(f["geometry"]), to_utm)
            for f in features for p in [f["properties"]]}


def draw_outline(ax, outline, colour=OUTLINE):
    for piece in getattr(outline, "geoms", [outline]):
        for ring in (piece.exterior, *piece.interiors):
            x, y = np.array(ring.coords).T / 1000
            ax.plot(x, y, color="white", lw=2.4)
            ax.plot(x, y, color=colour, lw=1.2)


def plume_row(date):
    p = pd.read_csv(S.DATA / "plume_metrics.csv")
    return p[(p.date == date) & p.is_scene_type].iloc[0]


def clear_plumes():
    table = wind.load("main")
    return table[table.plume_type == "clear"]


# ---------------------------------------------------------------- method
def study_area(date="20180408"):
    """Where everything is, on a true-colour image."""
    fig, ax = plt.subplots(figsize=(4.6, 7.6))
    picture = np.clip(true_colour(date), 0, 1)
    picture[picture.sum(2) == 0] = matplotlib.colors.to_rgb(LAND)
    ax.imshow(picture, extent=EXTENT)
    mark(ax, {**S.MOUTHS, "Gilija": S.GILIJA, "Klaipėda Strait": S.STRAIT}, names=True)
    for text, place in {"Baltic Sea": (20.93, 55.45), "Curonian\nLagoon": (21.02, 55.12)}.items():
        ax.text(*km(place), text, ha="center", style="italic", bbox=dict(fc="white", ec="none", alpha=0.6, pad=1))
    set_view(ax, "whole")
    save(fig, "study_area")


def method_steps(date="2026-09-23"):
    """One scene through the method: image, turbidity, shadows removed, outline."""
    day = date.replace("-", "")
    before, after = geo.load_turbidity(day, S.RAW_MAPS), geo.load_turbidity(day)
    plume = plume_row(date)
    fig, axes = plt.subplots(1, 4, figsize=(15, 6.6), constrained_layout=True)
    axes[0].imshow(true_colour(day), extent=EXTENT)
    for ax, values in zip(axes[1:], (before, after, after)):
        picture = draw_turbidity(ax, values)
    removed = np.isfinite(before) & ~np.isfinite(after)
    axes[2].contour(removed, [0.5], colors=OUTLINE, linewidths=0.8, extent=EXTENT, origin="upper")
    draw_outline(axes[3], load_outlines()[date, plume.thr_label])
    relation = "≤" if plume.thr_label == "clear" else "≥"
    titles = (f"1. Satellite image, {date}", "2. Turbidity, clouds removed (grey)", "3. Cloud shadows removed (pink)",
              f"4. Plume: water {relation} {plume.thr_fnu:.1f} FNU touching a mouth\n"
              f"(background {plume.background_fnu:.1f} FNU), {plume.area_km2:.0f} km²")
    for ax, title in zip(axes, titles):
        ax.set_title(title, loc="left", fontsize=10)
        mark(ax, S.MOUTHS, names=ax in (axes[0], axes[3]))
        set_view(ax, "nemunas")
    fig.colorbar(picture, ax=axes[3], shrink=0.6, label="Turbidity (FNU, approximate)", format="%g")
    save(fig, "S1_method_steps")


def metrics_schematic(date="2018-04-08"):
    """What area, centroid, main axis and largest distance mean, on one plume."""
    plume = plume_row(date)
    outline = load_outlines()[date, plume.thr_label]
    fig, ax = plt.subplots(figsize=(3.6, 5.2), constrained_layout=True)
    draw_turbidity(ax, geo.load_turbidity(date.replace("-", ""))).set_alpha(0.5)
    for piece in getattr(outline, "geoms", [outline]):
        ax.fill(*np.array(piece.exterior.coords).T / 1000, color=BLUE, alpha=0.35, lw=0)
    centre = km((plume.centroid_lon, plume.centroid_lat))
    along = np.array([np.sin(np.radians(plume.axis_deg)), np.cos(np.radians(plume.axis_deg))]) * 8
    ax.plot(*np.array([centre - along, centre + along]).T, color=INK, ls="--", label="main axis")
    corners = shapely.get_coordinates(outline) / 1000
    mouths = np.array([km(m) for m in S.MOUTHS.values()])
    distance = np.hypot(*(corners[:, None] - mouths[None]).transpose(2, 0, 1))
    far = distance.min(axis=1).argmax()
    ax.plot(*np.array([mouths[distance[far].argmin()], corners[far]]).T, color=PURPLE, lw=2,
            label=f"largest distance = {plume.max_dist_km:.0f} km")
    ax.plot(*centre, "o", ms=8, mfc=ORANGE, mec="white", mew=1.5, label="centroid")
    mark(ax, S.MOUTHS)
    set_view(ax, "nemunas")
    ax.legend(loc="upper left", fontsize=7)
    ax.set_title(f"{date}: area {plume.area_km2:.0f} km²", fontsize=9)
    save(fig, "F0_metrics_schematic")


def one_threshold_test():
    """95th percentile in growing boxes: the curve that would give one threshold for all scenes."""
    boxes = pd.read_csv(S.DATA / "threshold_boxes.csv", dtype={"date": str})
    summary = pd.read_csv(S.DATA / "threshold_summary.csv").set_index("source")
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 3.8), constrained_layout=True)
    for ax, (source, title) in zip(axes, {"nemunas": "Nemunas", "strait": "Klaipėda Strait"}.items()):
        curves = boxes[boxes.source == source].pivot(index="box_km", columns="date", values="p95")
        ax.plot(curves, color="0.8", lw=0.5)
        ax.plot(curves.median(axis=1), color=INK, lw=2, label="median of scenes")
        level = summary.one_threshold_fnu[source]
        ax.axhline(level, color=ORANGE, ls="--", label=f"one threshold: {level:.1f} FNU")
        ax.set(yscale="log", xlabel="box half-size around the source, km", ylabel="95th percentile, FNU",
               title=f"{title} ({curves.shape[1]} scenes)")
        ax.legend(fontsize=8)
    save(fig, "T1_box_p95")


# ---------------------------------------------------------------- results
def plume_examples(dates=("2018-04-08", "2023-04-02")):
    """Example plumes: true colour above, turbidity below."""
    outlines = load_outlines()
    fig, axes = plt.subplots(2, len(dates), figsize=(4.2 * len(dates), 10), constrained_layout=True)
    for (above, below), date in zip(axes.T, dates):
        day, plume = date.replace("-", ""), plume_row(date)
        above.imshow(true_colour(day), extent=EXTENT)
        picture = draw_turbidity(below, geo.load_turbidity(day))
        above.set_title(f"{plume.thr_label.capitalize()} Nemunas plume\n{date}")
        for ax in (above, below):
            draw_outline(ax, outlines[date, plume.thr_label])
            mark(ax, S.MOUTHS)
            set_view(ax, "nemunas")
    fig.colorbar(picture, ax=axes[1], shrink=0.7, label="Turbidity (FNU, approximate)", format="%g")
    save(fig, "P1_plume_examples")


def plume_frequency():
    """How often each piece of water is covered by a clear plume."""
    clear = clear_plumes()
    outlines = load_outlines()
    lagoon, sea = geo.lagoon_and_sea()

    def share(plumes):
        shapes = [outlines[d, "clear"] for d in plumes.date]
        total = sum(rasterio.features.rasterize([(s, 1)], out_shape=geo.SHAPE, transform=geo.TRANSFORM, dtype="uint8")
                    .astype(np.uint16) for s in shapes)
        return np.where(lagoon | sea, total / len(shapes) * 100, np.nan), len(shapes)

    panels = [(clear, "All winds"),
              (clear[clear.sector.isin(["E", "SE"])], "E/SE wind"),
              (clear[clear.sector.isin(["SW", "W", "NW"])], "SW/W/NW wind")]
    fig, axes = plt.subplots(1, 3, figsize=(8, 5.2), constrained_layout=True)
    for ax, (plumes, title) in zip(axes, panels):
        values, count = share(plumes)
        ax.set_facecolor(PALE)
        picture = ax.imshow(values, extent=EXTENT, cmap="Blues", vmin=0, vmax=80, interpolation="nearest")
        mark(ax, S.MOUTHS)
        ax.set_title(f"{title} (n = {count})", fontsize=9)
        set_view(ax, "nemunas")
    fig.colorbar(picture, ax=axes, shrink=0.7, label="share of scenes with a clear plume, %")
    save(fig, "F1_plume_frequency")


def boxes_with_points(ax, groups, colours):
    drawn = ax.boxplot(groups, widths=0.55, patch_artist=True, showfliers=False, medianprops=dict(color=INK, lw=1.5))
    for box, colour in zip(drawn["boxes"], colours):
        box.set(facecolor=colour, edgecolor="#666666")
    for i, values in enumerate(groups):
        jitter = np.random.default_rng(i).normal(i + 1, 0.06, len(values))
        ax.scatter(jitter, values, s=8, color=INK, alpha=0.45, lw=0, zorder=3)
    ax.grid(axis="y", color=PALE, lw=0.6)
    ax.set_axisbelow(True)


def area_by_wind():
    """Clear plume area for each wind direction."""
    clear = clear_plumes()
    groups = [clear.area_km2[clear.sector == s].values for s in wind.SECTORS]
    fig, ax = plt.subplots(figsize=(6.3, 2.9), constrained_layout=True)
    boxes_with_points(ax, groups, [BLUE if s in ("E", "SE") else "#c9ddf5" for s in wind.SECTORS])
    ax.set_xticks(range(1, 9), [f"{s}\nn={len(g)}" for s, g in zip(wind.SECTORS, groups)])
    ax.set(xlabel="24 h mean wind direction (from)", ylabel="clear plume area, km²")
    save(fig, "F2_area_by_wind")


def seasonality():
    """Clear plume area by month."""
    clear = clear_plumes()
    months, letters = list(range(3, 12)), list("MAMJJASON")
    groups = [clear.area_km2[clear.month == m].values for m in months]
    fig, ax = plt.subplots(figsize=(6.3, 2.9), constrained_layout=True)
    boxes_with_points(ax, groups, ["#c9ddf5"] * 9)
    ax.set_xticks(range(1, 10), [f"{m}\nn={len(g)}" for m, g in zip(letters, groups)])
    ax.set(xlabel="month (March to November)", ylabel="clear plume area, km²")
    save(fig, "F3_seasonality")


def centroids_by_wind():
    """Where the centroid of each clear plume lies relative to the mouths, coloured by wind direction."""
    clear = clear_plumes()
    fig, ax = plt.subplots(figsize=(7, 6.5), constrained_layout=True)
    colours = plt.get_cmap("twilight")
    for i, name in enumerate(wind.SECTORS):
        t = clear[clear.sector == name]
        ax.scatter(t.centroid_dx_km, t.centroid_dy_km, s=12 + t.area_km2 ** 0.7, color=colours(i / 8),
                   edgecolor="k", lw=0.3, label=f"wind from {name} (n={len(t)})")
    ax.quiver(clear.centroid_dx_km, clear.centroid_dy_km, clear.u_24h, clear.v_24h, angles="xy", scale=60,
              width=0.003, alpha=0.4)
    ax.plot(0, 0, "r*", ms=14)
    ax.set(title=f"Clear Nemunas plumes (n={len(clear)}), arrow = 24 h wind", xlabel="east of the mouths, km",
           ylabel="north of the mouths, km", aspect="equal")
    ax.legend(fontsize=7, loc="upper left", bbox_to_anchor=(1.01, 1))
    save(fig, "W1_centroids_by_wind")


def metrics_vs_wind():
    """Centroid offset and area of the clear plumes against wind components and speed."""
    clear = clear_plumes()
    pairs = (("u_24h", "centroid_dx_km", "wind to the east, m/s", "centroid east of the mouths, km"),
             ("v_24h", "centroid_dy_km", "wind to the north, m/s", "centroid north of the mouths, km"),
             ("speed_24h", "area_km2", "wind speed, m/s", "plume area, km²"))
    fig, axes = plt.subplots(1, 3, figsize=(13, 3.8), constrained_layout=True)
    for ax, (x, y, x_name, y_name) in zip(axes, pairs):
        ax.scatter(clear[x], clear[y], s=14, c=clear.month, cmap="viridis", vmin=3, vmax=11)
        r, p = spearmanr(clear[x], clear[y], nan_policy="omit")
        ax.set(xlabel=x_name, ylabel=y_name, yscale="log" if y == "area_km2" else "linear",
               title=f"r = {r:.2f}, p = {p:.3f}, n = {len(clear)}")
    save(fig, "W2_metrics_vs_wind")


def image_days_vs_all_days():
    """Are the days with a usable image typical in their wind?"""
    every_day = pd.read_csv(S.DATA / "wind_all_days.csv").dropna(subset=["dir_from_24h"])
    scenes = pd.read_csv(S.DATA / "scene_stats.csv")
    image_days = pd.read_csv(S.DATA / "wind_scenes.csv")
    image_days = image_days[image_days.date.isin(scenes.date[scenes.usable])]
    fig, (left, right) = plt.subplots(1, 2, figsize=(10, 4.2), constrained_layout=True)
    for table, shift, name, colour in ((every_day, -0.2, "all March–November days", "#9c9c9c"),
                                       (image_days, 0.2, "usable image days", BLUE)):
        share = pd.Series(wind.sector(table.dir_from_24h)).value_counts(normalize=True).reindex(wind.SECTORS, fill_value=0)
        left.bar(np.arange(8) + shift, share * 100, 0.4, color=colour, label=f"{name} (n={len(table)})")
        right.hist(table.speed_24h, np.arange(14), density=True, alpha=0.6, color=colour, label=name)
    left.set_xticks(range(8), wind.SECTORS)
    left.set(ylabel="% of days", title="24 h wind direction (from)")
    right.set(xlabel="24 h mean wind speed, m/s", title="Wind speed")
    left.legend(fontsize=8)
    save(fig, "W3_image_days_vs_all_days")


ALL = (study_area, method_steps, metrics_schematic, one_threshold_test, plume_examples, plume_frequency,
       area_by_wind, seasonality, centroids_by_wind, metrics_vs_wind, image_days_vs_all_days)


def run():
    with plt.rc_context(STYLE):
        for figure in ALL:
            figure()
    print(f"{len(ALL)} figures in {S.FIGURES}")
