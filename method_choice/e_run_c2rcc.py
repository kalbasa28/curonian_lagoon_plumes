"""Part E. C2RCC, a neural-network correction for coastal water, run in ESA's SNAP software.

Two networks are run: the standard one (C2RCC-Nets) and the one for very turbid water (C2X-COMPLEX-Nets). About 8 s
per scene. C2RCC gives suspended matter (TSM, g/m3), not turbidity.

Needs:  data/l1c, SNAP 14 in ~/esa-snap (or set SNAP_GPT to its `gpt` program). On an Apple Silicon Mac,
        SNAP's OpenJPEG programs expect the Homebrew libraries libpng, libtiff and lcms2 before Sentinel-2 opens.
Makes:  data/station/c2rcc_<network>.json: values at the sampling point (3 x 3 pixels) for every date
"""
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np

import settings as S
from plumes.geography import TO_UTM

GPT = Path(os.environ.get("SNAP_GPT", "~/esa-snap/bin/gpt")).expanduser()
RECIPE = Path(__file__).with_name("c2rcc_recipe.xml")  # read, resample to 10 m, cut out the sampling area, C2RCC, write
NETWORKS = ("C2RCC-Nets", "C2X-COMPLEX-Nets")
AREA = "POLYGON((21.10 55.535, 21.16 55.535, 21.16 55.57, 21.10 55.57, 21.10 55.535))"
SALINITY, TEMPERATURE = 1, 15  # nearly fresh lagoon water; SNAP assumes sea water (35) otherwise
BANDS = ["rhow_B2", "rhow_B3", "rhow_B4", "rhow_B5", "rhow_B6", "rhow_B8A", "iop_bpart", "iop_bwit", "iop_apig",
         "iop_adet", "iop_agelb"]
FLAGS = {"Rtosa_OOS": 0, "Rtosa_OOR": 1, "Rhow_OOR": 2, "Cloud_risk": 3, "Iop_OOR": 4, "Bpart_at_max": 8,
         "Rhow_OOS": 15, "Valid_PE": 31}  # name: bit
ENVI_TYPES = {"1": "u1", "2": "i2", "3": "i4", "4": "f4", "5": "f8", "12": "u2", "13": "u4"}


def suspended_matter(bpart, bwit):
    """SNAP's default: TSM from total particle scattering."""
    return 1.06 * (bpart + bwit) ** 0.942


def read_band(file):
    """One band SNAP wrote: the values and a function that turns UTM x, y into row, column."""
    header = file.with_suffix(".hdr").read_text()
    field = lambda pattern: re.search(pattern, header).group(1)
    order = ">" if field(r"byte order = (\d)") == "1" else "<"
    shape = int(field(r"lines = (\d+)")), int(field(r"samples = (\d+)"))
    values = np.fromfile(file, dtype=order + ENVI_TYPES[field(r"data type = (\d+)")]).reshape(shape)
    px, py, east, north, dx, dy = map(float, field(r"map info = \{UTM,([^}]*)\}").split(",")[:6])
    return values, lambda x, y: (int(np.floor((north - y) / dy + py - 1)), int(np.floor((x - east) / dx + px - 1)))


def sampled_values(folder):
    result = {}
    for ending, place in (("", S.SAMPLE_POINT), ("_alt", S.SAMPLE_POINT_ALT)):
        cut = {}
        for band in BANDS + ["c2rcc_flags"]:
            values, pixel = read_band(folder / f"{band}.img")
            row, col = pixel(*TO_UTM.transform(*place))
            cut[band] = values[row - 1:row + 2, col - 1:col + 2]
        median = lambda v: float(np.nanmedian(v)) if np.isfinite(v).any() else None
        result |= {f"{b}{ending}": median(cut[b].astype(float)) for b in BANDS}
        result[f"conc_tsm{ending}"] = median(suspended_matter(cut["iop_bpart"].astype(float), cut["iop_bwit"].astype(float)))
        flags = cut["c2rcc_flags"].astype(np.int64)
        result |= {f"f_{name}{ending}": float(((flags >> bit) & 1).mean()) for name, bit in FLAGS.items()}
    return result


def correct(scene, network):
    with tempfile.TemporaryDirectory(prefix="c2rcc_") as folder:
        output = Path(folder) / "result.dim"
        subprocess.run([GPT, RECIPE, "-q", "4", "-c", "6G", f"-Pinput={scene / 'MTD_MSIL1C.xml'}", f"-Poutput={output}",
                        f"-Pregion={AREA}", f"-PnetSet={network}", f"-Psalinity={SALINITY}",
                        f"-Ptemperature={TEMPERATURE}"], check=True, capture_output=True, text=True)
        return sampled_values(output.with_suffix(".data"))


def run():
    for network in NETWORKS:
        file = S.STATION_DATA / f"c2rcc_{network}.json"
        done = json.loads(file.read_text()) if file.exists() else {}
        for scene in sorted((S.DATA / "l1c" / "DG").glob("*.SAFE")):
            date = scene.name.split("_")[2][:8]
            if date in done:
                continue
            try:
                done[date] = {"date": date, "scene": scene.name, "netset": network, **correct(scene, network)}
            except (subprocess.CalledProcessError, FileNotFoundError) as error:
                print("failed", network, date, str(getattr(error, "stderr", error))[-300:], flush=True)
                continue
            file.write_text(json.dumps(done, indent=0))
        print(network, len(done), "dates")
