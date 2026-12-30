"""Part D. ACOLITE atmospheric correction of the downloaded scenes, in four variants.

  dsf              ACOLITE's default for Sentinel-2
  dsf_glint        the same with sun-glint correction  <- chosen as best for water
  dsf_fixed_glint  one haze value for the whole scene, with glint correction
  radcor           also corrects light from bright land nearby. It cannot be used within 5 km of the image edge, and
                   the sampling point is 1.5 km from it, so it only gives values when two tiles are joined (--two-tiles)

ACOLITE lives in its own Python environment (its packages clash with ours). About 1-9 minutes per scene:
    micromamba run -n acolite python method_choice/d_run_acolite.py dsf_glint
    micromamba run -n acolite python method_choice/d_run_acolite.py --two-tiles radcor dsf_glint

Needs:  data/l1c, ACOLITE in ~/Repos/acolite (or set ACOLITE_DIR)
Makes:  data/station/acolite_<variant>.json: values at the sampling point (3 x 3 pixels) for every scene
"""
import glob
import json
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # this file is started directly, see above
import settings as S

SCENES = S.DATA / "l1c"
AREA = [55.25, 20.90, 55.72, 21.40]  # south, west, north, east: enough water around that point for the haze estimate
COMMON = dict(limit=AREA, s2_target_res=10, l2w_parameters=["t_nechad2016", "t_dogliotti2015", "spm_nechad2016", "rhos_*"],
              ancillary_data=False, rgb_rhot=False, rgb_rhos=False, map_l2w=False, output_geometry=True,
              l1r_delete_netcdf=False, l2r_delete_netcdf=False)
VARIANTS = {
    "dsf": {},
    "dsf_glint": dict(dsf_residual_glint_correction=True),
    "dsf_fixed_glint": dict(dsf_aot_estimate="fixed", dsf_residual_glint_correction=True),
    "radcor": dict(atmospheric_correction_method="radcor"),
}


def window(values, lat, lon, place):
    """3 x 3 pixels around a place."""
    distance = (place[1] - lat) ** 2 + ((place[0] - lon) * np.cos(np.radians(lat))) ** 2
    row, col = np.unravel_index(np.nanargmin(distance), distance.shape)
    return values[row - 1:row + 2, col - 1:col + 2]


def summary(name, at_point, at_alt):
    """Median, spread and number of valid pixels, as stored in the JSON file."""
    good = np.isfinite(at_point)
    return {f"{name}_median": float(np.nanmedian(at_point)) if good.any() else None,
            f"{name}_std": float(np.nanstd(at_point)) if good.any() else None,
            f"{name}_nvalid": int(good.sum()),
            f"{name}_alt": float(np.nanmedian(at_alt)) if np.isfinite(at_alt).any() else None}


def correct(scenes, variant):
    """Run ACOLITE on one scene (or two tiles of one pass) and read the values at the sampling point."""
    import acolite
    from netCDF4 import Dataset
    with tempfile.TemporaryDirectory(prefix="acolite_", ignore_cleanup_errors=True) as folder:
        acolite.acolite.acolite_run(settings={
            **COMMON, **VARIANTS[variant], "inputfile": ",".join(map(str, scenes)), "output": folder,
            **({"merge_tiles": True} if len(scenes) > 1 else {})})
        result = {}
        with Dataset(glob.glob(f"{folder}/*L2W.nc")[0]) as nc:
            lat, lon = (np.ma.filled(nc[k][:].astype(float), np.nan) for k in ("lat", "lon"))
            for name in nc.variables:
                if name.startswith(("rhos_", "TUR_", "SPM_", "l2_flags")):
                    values = np.ma.filled(nc[name][:].astype("float32"), np.nan)
                    result |= summary(name, window(values, lat, lon, S.SAMPLE_POINT),
                                      window(values, lat, lon, S.SAMPLE_POINT_ALT))
            result["aot_550"] = getattr(nc, "ac_aot_550_mean", None)
    return result


def jobs(two_tiles):
    """{name: list of scene folders}"""
    singles = sorted((SCENES / "DG").glob("*.SAFE"))
    if not two_tiles:
        return {s.stem: [s] for s in singles}
    by_date = {s.name.split("_")[2][:8]: s for s in singles}
    return {s.name.split("_")[2][:8]: [by_date[s.name.split("_")[2][:8]], s]
            for s in sorted((SCENES / "EG").glob("*.SAFE")) if s.name.split("_")[2][:8] in by_date}


def main(variants, two_tiles):
    os.environ.setdefault("HDF5_USE_FILE_LOCKING", "FALSE")
    sys.path.insert(0, os.environ.get("ACOLITE_DIR", str(Path("~/Repos/acolite").expanduser())))
    for variant in variants:
        file = S.STATION_DATA / f"acolite_{variant}{'_two_tiles' if two_tiles else ''}.json"
        done = json.loads(file.read_text()) if file.exists() else {}
        for name, scenes in jobs(two_tiles).items():
            if name in done:
                continue
            try:
                done[name] = {"scene": name, "variant": variant, **correct(scenes, variant)}
            except Exception as error:  # keep going; the scene is tried again next time
                print("failed", variant, name, repr(error), flush=True)
                continue
            file.write_text(json.dumps(done, indent=0, default=float))
            print("done", variant, name, flush=True)


def run():
    main(list(VARIANTS), two_tiles=False)
    main(["dsf_glint", "radcor"], two_tiles=True)


if __name__ == "__main__":
    names = [a for a in sys.argv[1:] if a != "--two-tiles"]
    main(names or list(VARIANTS), "--two-tiles" in sys.argv)
