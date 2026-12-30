"""The map grid and the places on it: lagoon, sea, river mouths, background zones.

Every other module gets its geography from here, so all maps and masks line up.
"""
from functools import lru_cache

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.transform import from_origin
from scipy import ndimage as ndi

import settings as S

TO_UTM = Transformer.from_crs(4326, 32634, always_xy=True)
TO_LONLAT = Transformer.from_crs(32634, 4326, always_xy=True)


def box_to_utm(west, south, east, north):
    """Corners of a lon/lat box in UTM metres, rounded to whole pixels."""
    corners = (*TO_UTM.transform(west, south), *TO_UTM.transform(east, north))
    return [round(v / S.PIXEL) * S.PIXEL for v in corners]


# The two rounded boxes share their east and north edge
_west, _south, _, _ = box_to_utm(*S.MAP_AREA)
NORTH_BOX = box_to_utm(*S.NORTH_AREA)
MAP_BOX = [_west, _south, NORTH_BOX[2], NORTH_BOX[3]]
SOUTH_BOX = [_west, _south, NORTH_BOX[2], NORTH_BOX[1]]
SHAPE = ((MAP_BOX[3] - MAP_BOX[1]) // S.PIXEL, (MAP_BOX[2] - MAP_BOX[0]) // S.PIXEL)  # rows, columns
TRANSFORM = from_origin(MAP_BOX[0], MAP_BOX[3], S.PIXEL, S.PIXEL)


def slices(box):
    """Rows and columns of the map covered by a UTM box."""
    x0, y0, x1, y1 = box
    top, left = (MAP_BOX[3] - y1) // S.PIXEL, (x0 - MAP_BOX[0]) // S.PIXEL
    return slice(top, top + (y1 - y0) // S.PIXEL), slice(left, left + (x1 - x0) // S.PIXEL)


def pixel_of(lonlat):
    """Row and column of a place."""
    col, row = ~TRANSFORM @ TO_UTM.transform(*lonlat)
    return int(row), int(col)


@lru_cache(1)
def pixel_xy():
    """UTM x and y of every pixel centre (two arrays)."""
    cols, rows = np.meshgrid(np.arange(SHAPE[1]), np.arange(SHAPE[0]))
    return TRANSFORM.c + (cols + 0.5) * S.PIXEL, TRANSFORM.f - (rows + 0.5) * S.PIXEL


def distance_km(places):
    """Distance from every pixel to the nearest of the places."""
    x, y = pixel_xy()
    nearest = np.full(SHAPE, np.inf)
    for place in places:
        px, py = TO_UTM.transform(*place)
        nearest = np.minimum(nearest, np.hypot(x - px, y - py))
    return nearest / 1000


def box_distance_km(place):
    """Half-size of the square box around the place in which each pixel first falls."""
    x, y = pixel_xy()
    px, py = TO_UTM.transform(*place)
    return np.maximum(abs(x - px), abs(y - py)) / 1000


def area_km2(mask):
    return mask.sum() * S.PIXEL ** 2 / 1e6


def water_mask():
    """Always-water pixels (made in step 1)."""
    return np.load(S.DATA / "water_mask.npy")


@lru_cache(1)
def lagoon_and_sea():
    """Split the water into lagoon and sea by blocking the strait and taking the two largest pieces."""
    water = water_mask().copy()
    (r1, c1), (r2, c2) = pixel_of(S.STRAIT_CUT[:2]), pixel_of(S.STRAIT_CUT[2:])
    water[min(r1, r2):max(r1, r2), min(c1, c2):max(c1, c2)] = False
    pieces, count = ndi.label(water)
    sizes = ndi.sum(water, pieces, range(1, count + 1))
    largest = np.argsort(sizes)[::-1][:2] + 1
    x, _ = pixel_xy()
    sea, lagoon = sorted(largest, key=lambda k: x[pieces == k].mean())  # the sea lies further west
    return pieces == lagoon, pieces == sea


@lru_cache(1)
def nemunas():
    """Where the Nemunas plume starts and where it is measured:
    water       only north of BASIN_LAT: the cutoff comes from northern water and is not valid in the south,
                which has its own turbidity and the Gilija's water
    whole_water the same without that limit, only to see how much the limit removes
    seed        water right at the mouths: a plume must touch it
    background  ordinary water that the plume is compared with
    point       reference point for the centroid;  mouths: points for the largest distance
    """
    lagoon, _ = lagoon_and_sea()
    _, y = pixel_xy()
    mouths = list(S.MOUTHS.values())
    northern = lagoon & (y >= TO_UTM.transform(21.1, S.BASIN_LAT)[1])
    from_nemunas = distance_km(mouths)
    from_any_river = np.minimum(from_nemunas, distance_km([S.GILIJA]))
    return dict(water=northern, whole_water=lagoon, seed=northern & (from_nemunas <= S.SEED_KM),
                background=northern & (from_any_river >= S.BACKGROUND_KM), point=S.NEMUNAS_POINT, mouths=mouths)


@lru_cache(1)
def strait():
    """The sea in front of the Klaipėda Strait. Only used in step 6, as a place where the fixed threshold works."""
    _, sea = lagoon_and_sea()
    x, y = pixel_xy()
    x0, y0 = TO_UTM.transform(*S.NORTH_AREA[:2])
    return dict(water=sea & (x >= x0) & (y >= y0), point=S.STRAIT)


def map_dates(folder=None):
    """Dates (yyyymmdd) that have a turbidity map."""
    return sorted(f.stem[2:] for f in (folder or S.MAPS).glob("T_*.tif"))


def load_turbidity(date, folder=None):
    """One turbidity map in FNU, NaN = no data. (Files hold FNU x 10 as whole numbers, 0 = no data.)"""
    with rasterio.open((folder or S.MAPS) / f"T_{date}.tif") as src:
        values = src.read(1).astype(np.float32)
    values[values == 0] = np.nan
    return values / 10
