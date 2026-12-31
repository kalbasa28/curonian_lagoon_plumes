# The Nemunas river plume in the Curonian Lagoon

Code for the course work *Satellite Monitoring of the Nemunas River Plume in the Curonian Lagoon and Its Response to Wind* (Vilnius University, Faculty of Mathematics and Informatics, 2026).

## The question

The Nemunas brings most of the fresh water into the Curonian Lagoon. Where does that water go once it leaves the river, and does the wind change it?

The code finds the plume from the three northern mouths (Atmata, Pakalnė and Skirvytė) in satellite images, measures it, and compares it with the wind before each image. The approach follows the study of the Rhône plume by Gangloff et al. (2017), adapted to a shallow lagoon.

## Main results

- In 116 of 172 images from 2017 to 2026, the conditions were good enough to look for a plume. In 83 of them the river water was clearer than the lagoon, and in 2 it was more turbid. In the other 31 there was no distinct plume.
- The clear plume typically covers 85 km² (median).
- It is larger with easterly and south-easterly wind: 126 km² against 59 km² with other winds (Spearman r = −0.40 with the eastward wind, p < 0.001).
- One fixed turbidity threshold for all images, as used for the Rhône, does not work for the Nemunas, because its water is usually clearer than the lagoon. As a check of the method, the same test was run in the sea in front of the Klaipėda Strait, where it works as expected (Figure 6 of the paper).
- Several ways to correct the images for the atmosphere agreed about equally well with the turbidity station at Juodkrantė (typical error 36 to 49 %). Neither tuning the formula nor machine learning did better across the station's measuring periods.

## Data

| Data | Used for | Where it comes from |
|---|---|---|
| Sentinel-2 images, surface reflectance (L2A) | turbidity maps and plumes | public copy on Amazon, downloaded by step 1 |
| ERA5 hourly wind | wind before each image | public copies of NCAR and Google, downloaded by step 4 |
| Sentinel-2 images, top of atmosphere (L1C) | comparing atmospheric corrections | downloaded by part c |
| Turbidity measured at Juodkrantė, 2020 to 2026 | checking the satellite values | **not included** |

The station measurements were provided for this work and are not published here, and neither are the result files calculated from them. The parts that need them (a, a2, f and g below, and through them c, d and e) can be read but not rerun without the measurements. The main result does not use them.

The 172 image dates were chosen beforehand for clear sky: March to November in Google Earth Engine, December to February from the public copy on Amazon. In winter, a date also needed a high enough sun and no ice, and only 26 February 2023 passed. That selection is not part of this code. Its result is the list in `inputs/`.

## The method in short

1. Turn the red light reflected by the water into turbidity (Nechad formula), without land, clouds, haze and ice.
2. Remove cloud shadows, which look like clear river water.
3. Leave out images with a low sun (more than 70° from the zenith, where ESA advises against using this kind of image for analysis), with ice on 1 % or more of the visible northern lagoon, or with too much cloud.
4. For each image, take the median turbidity of northern lagoon water more than 15 km from any river mouth as the background.
5. The plume is the water connected to a river mouth that is clearly clearer (at least 1.37 times) or more turbid (at least 1.29 times) than this background. The two factors come from the data: they mark how far the outer 10 % of ordinary water lies from the median.
6. Measure its area, centre, direction and reach, and compare them with the average wind of the 24 hours before the image.

## How to run it

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/).

```
uv sync                         install the packages (once)
uv run python run.py            list all modules
uv run python run.py check      check the code
uv run python run.py plumes     the main result, steps 1 to 7
uv run python run.py step3      one step
```

`check` works straight after `uv sync`. It tests each module on small made-up cases with a known answer, and measures one real plume from an example map. Checks that need results you have not made yet are skipped, and say so.

`plumes` downloads several GB and takes about an hour, depending on the connection. It needs no account or password. Afterwards `check` also compares your results with the ones in `reference/`.

## What each part does

**`plumes/`** gives the main result. Each step reads what the one before it saved.

| Step | What it does |
|---|---|
| `step1_maps` | satellite images to turbidity maps |
| `step2_shadows` | removes cloud shadows |
| `step3_outlines` | outlines and measures the plume in every image |
| `step4_wind` | wind before every image |
| `step5_wind_vs_plume` | compares plume and wind, and gives the headline numbers |
| `step6_one_threshold_test` | tests one fixed threshold, as in Gangloff et al. (2017) |
| `step7_figures` | draws the figures |

`geography.py` (map grid, river mouths, lagoon and sea) and `turbidity.py` (the formulas) are shared by the steps.

**`method_choice/`** compares the satellite methods with the station.

| Part | What it does | Also needs |
|---|---|---|
| `a_station_record`, `a2` = `a_station_clock` | clean the station record and find its time zone | station data |
| `b_satellite_at_station` | satellite values off Juodkrantė harbour | Google Earth Engine account |
| `c_download_scenes` | downloads the top-of-atmosphere images | about 60 GB of disk |
| `d_run_acolite`, `e_run_c2rcc` | correct them with ACOLITE and C2RCC | ACOLITE, SNAP |
| `f_compare` | compares every method with the station | station data |
| `g_recalibrate` | tests a tuned formula and machine learning | station data |

For part b, set `EARTH_ENGINE_PROJECT` to the name of your own Earth Engine project.

**Other folders and files**

- `settings.py`: every number and place the method uses
- `inputs/`: the image dates and the time of each satellite pass
- `reference/`: results of the author's run, for the checks
- `checks/`: the checks, one file per module
- `data/` and `figures/`: created when the code runs, not included here

## Limits

- The wind result depends on where the northern part of the lagoon is taken to end. With the line at 55.20° N, r is −0.40. About 5 km further north it weakens to −0.20 and is no longer significant. 38 of the 83 plumes reach the line and are cut there.
- The background zone, this line and the rules for leaving out images were set after the wind results of an earlier rule were known. They were based on the images and on ESA's advice, not on the wind. With the images included that have no distinct plume, the result is similar (r = −0.42).
- Larger plumes with easterly wind do not mean that the whole plume is pushed downwind. That was not shown.
- Turbidity values are approximate. They were checked against a single sensor whose exact position is unknown, so satellite values were read in open water about 100 m east of Juodkrantė harbour.
- River discharge was not included, and clear days have less westerly wind than average.
- The checks show that the code does what it says, not that the definition of a plume is the only possible one.

## Reference

Gangloff, A., Verney, R., Doxaran, D., Ody, A., & Estournel, C. (2017). Investigating Rhône River plume (Gulf of Lions, France) dynamics using metrics analysis from the MERIS 300m Ocean Color archive (2002−2012). *Continental Shelf Research*, 144, 98–111. https://doi.org/10.1016/j.csr.2017.06.024
