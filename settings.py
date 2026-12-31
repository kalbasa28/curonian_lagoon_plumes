"""Every path, place and number the project uses, in one file."""
import os
from pathlib import Path

# ---------------------------------------------------------------- folders
PROJECT = Path(__file__).resolve().parent
INPUTS = PROJECT / "inputs"          # the image dates and their overpass times
DATA = Path(os.environ.get("CURONIAN_DATA", PROJECT / "data"))  # everything the steps make (created when they run)
BANDS_DIR = Path(os.environ.get("CURONIAN_BANDS", DATA / "bands"))  # downloaded bands (large, can be deleted)
RAW_MAPS = DATA / "maps_unfiltered"  # step 1: turbidity maps, cloud shadows still in
MAPS = DATA / "maps"                 # step 2: turbidity maps without cloud shadows
COLOUR = DATA / "true_colour"        # step 1: small true-colour pictures
FIGURES = PROJECT / "figures"
REFERENCE = PROJECT / "reference"    # known-good results that the checks compare against

# ---------------------------------------------------------------- map grid
CRS = "EPSG:32634"  # UTM zone 34N, metres
PIXEL = 20          # m
MAP_AREA = (20.40, 54.80, 21.40, 55.80)    # whole lagoon: west, south, east, north (degrees)
NORTH_AREA = (20.85, 55.20, 21.40, 55.80)  # Lithuanian part. North of 55.20 only this part is read.

# ---------------------------------------------------------------- places (lon, lat), read off Sentinel-2 images
MOUTHS = {"Atmata": (21.240, 55.335), "Pakalnė": (21.278, 55.312), "Skirvytė": (21.272, 55.262)}
NEMUNAS_POINT = (21.255, 55.305)  # middle of the three mouths: centroid offsets start here
GILIJA = (21.210, 55.009)         # Nemunas branch in the Russian part. Only used to keep river water out of the background
STRAIT = (21.085, 55.727)         # outer breakwaters of the Klaipėda Strait, only used in step 6
STRAIT_CUT = (21.08, 55.69, 21.16, 55.74)  # blocked box, so that lagoon and sea become two separate waters
BASIN_LAT = 55.20                 # where the turbid southern basin gives way to the clearer northern one

# ---------------------------------------------------------------- step 1: turbidity maps
NECHAD_A, NECHAD_C = 366.14, 0.19563  # Nechad 2016, Sentinel-2 red band (B4)
MAX_SWIR = 0.025   # brighter in short-wave infrared (B11) = cloud or haze
MAX_BLUE = 0.08    # brighter in blue (B2) = thick haze or ice
WATER_SHARE = 0.5  # a pixel is water if Sen2Cor calls it water in at least half of the scenes
SHORE_PIXELS = 3   # strip removed along the shore (3 pixels = 60 m)
WINTER = ("12", "01", "02")  # these months are left out when the water mask is made, because ice hides the water
ICE_BRIGHTNESS = 0.10  # a pixel is ice if Sen2Cor says so, or if it is white: blue, green and infrared above this ...
ICE_NDSI = 0.4         # ... and green much brighter than B11: (green - B11) / (green + B11) above this

# ---------------------------------------------------------------- step 2: cloud shadows
CLOUD_HEIGHTS = range(200, 5001, 100)  # m, heights that are tried
MIN_DIP = 0.06        # water must be this much darker under the shifted cloud to count as a shadow
SHADOW_RIM = 100      # m, extra strip removed around each shadow
CLOUD_SWIR = 0.06     # water this bright in B11 is treated as cloud

# ---------------------------------------------------------------- step 3: plume outlines
SMOOTH = 5              # median filter, pixels (5 = 100 m)
SEED_KM = 3             # a plume must touch water this close to a mouth
BACKGROUND_KM = 15      # background: at least this far from every mouth, north of BASIN_LAT
NEAR_KM, MIN_NEAR_VALID = 5, 0.6   # scene is usable if 60 % of the water within 5 km of the mouths is visible
MIN_BACKGROUND_VALID = 0.5         # ... and half of the background zone
MAX_SUN_ZENITH = 70     # degrees. With a lower sun, ESA advises against using Sen2Cor's reflectance for analysis
MAX_ICE_SHARE = 0.01    # a scene is left out if ice covers this share of the clear northern lagoon, or more
MAX_DOMAIN_SHARE = 0.5             # "plume" over more than half of all water = leaked, not a plume

# ---------------------------------------------------------------- steps 4 and 5: wind
WIND_POINT = (21.20, 55.45)  # in the northern lagoon. The ERA5 cell nearest to it is used (55.50 N, 21.25 E)
WIND_END_HOUR = 10      # UTC, about the time of the satellite pass
WIND_WINDOWS = (6, 12, 24)  # hours averaged before the pass
MIN_PLUME_KM2 = 0.5     # smaller ones are not analysed
EAST_WIND = (67.5, 157.5)   # E and SE sectors, degrees the wind blows from

# ---------------------------------------------------------------- side study: station and method comparison
STATION_DATA = DATA / "station"  # station measurements: lent for this work, not part of the shared project
STATION_XLSX = Path(os.environ.get("CURONIAN_STATION", STATION_DATA / "excel")).expanduser()  # the original files
# The sensor's exact position is unknown: no station file contains one. Satellite values are read at an open-water
# point chosen on the satellite image, about 100 m east of the outer edge of Juodkrantė harbour.
SAMPLE_POINT = (21.130085, 55.551998)
SAMPLE_POINT_ALT = (21.130878, 55.551997)  # about 150 m east of the harbour edge, to test sensitivity
GOOD_PERIODS = [("2022-06-30", "2023-01-31"), ("2023-08-01", "2023-10-31"), ("2025-12-01", "2026-09-14")]
NEW_STATION_START = "2022-06-30"
STATION_CLOCK_HOURS = 3   # the new station's clock is UTC+3 all year
ARTIFACT_FNU = 1000.0     # higher readings are a sensor artefact
UNDER_ICE_FNU = 1.0       # lower readings: probably under ice
MAX_STATION_WIND = 30.0   # m/s, higher = logger error
MATCH_MINUTES = 60        # station median within +-60 min of the pass
CLEAR_SCORE = 0.6         # Cloud Score+ at the sampling point
EARTH_ENGINE_PROJECT = os.environ.get("EARTH_ENGINE_PROJECT")  # your own project, only needed for part b
