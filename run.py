"""The one way into the project.

    python run.py                      list all modules and what they do
    python run.py step3                run one module
    python run.py plumes               run steps 1 to 7 in order (the main result of the course work)
    python run.py check                check every module
    python run.py check step3          check one module
"""
import importlib
import subprocess
import sys
import time

import settings as S

PLUMES = {"step1": "step1_maps", "step2": "step2_shadows", "step3": "step3_outlines", "step4": "step4_wind",
          "step5": "step5_wind_vs_plume", "step6": "step6_one_threshold_test", "step7": "step7_figures"}
METHOD_CHOICE = {"a": "a_station_record", "a2": "a_station_clock", "b": "b_satellite_at_station",
                 "c": "c_download_scenes", "d": "d_run_acolite", "e": "e_run_c2rcc", "f": "f_compare",
                 "g": "g_recalibrate"}
MODULES = {k: f"plumes.{v}" for k, v in PLUMES.items()} | {k: f"method_choice.{v}" for k, v in METHOD_CHOICE.items()}


def purpose(name):
    """First sentence of the module's own description, read without importing it."""
    file = S.PROJECT / (MODULES[name].replace(".", "/") + ".py")
    title = file.read_text(encoding="utf-8").split('"""')[1].split("\n")[0]
    return title.split(". ", 1)[1]  # without "Step 1."


def show_list():
    for title, names in (("Main result: river plumes and wind", PLUMES),
                         ("Side study: which satellite method to trust", METHOD_CHOICE)):
        print(f"\n{title}")
        for name in names:
            print(f"  {name:<6} {purpose(name)}")
    print(__doc__.split("\n", 1)[1])


def run(name):
    print(f"\n{name}: {purpose(name)}", flush=True)
    start = time.time()
    importlib.import_module(MODULES[name]).run()
    print(f"{name} finished in {time.time() - start:.0f} s", flush=True)


def check(names):
    files = [f"checks/test_{MODULES[n].split('.')[1]}.py" for n in names] or ["checks"]
    return subprocess.call([sys.executable, "-m", "pytest", "-q", "-rs", *files], cwd=S.PROJECT)


def main(words):
    checking = words[:1] == ["check"]
    names = [n for w in words[checking:] for n in (PLUMES if w == "plumes" else [w])]
    unknown = [n for n in names if n not in MODULES]
    if unknown:
        sys.exit(f"There is no module called {', '.join(unknown)}. Run `python run.py` to see the list.")
    if checking:
        sys.exit(check(names))
    if not names:
        show_list()
    for name in names:
        run(name)


if __name__ == "__main__":
    main(sys.argv[1:])
