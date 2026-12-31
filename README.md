# Nemunas River plume viewer

An interactive map of the Nemunas River plume in the northern Curonian Lagoon (Lithuania), on 172 clear Sentinel-2 dates from 2017 to 2026. Pick a date to see:

- the satellite colour image next to turbidity estimated from it
- the outline of the river plume, with its area, reach and direction
- the wind during the 48 hours before the image

You can also move the plume limits and see how the outline changes. "How to read this" at the bottom of the page explains the method and its limits.

## Open it on your computer

Browsers block pages opened straight from a folder from loading their data, so start a small web server in this folder:

```
python3 -m http.server 8000
```

Then open http://localhost:8000.

## Host it

The site is plain files with no build step, database or outside services. Copy the folder to any web host, at the root or in a subfolder. On GitHub Pages it is served from the `gh-pages` branch, which holds only the site.

## Files

| Path | Content |
|---|---|
| `index.html`, `app.js`, `plume.js` | the page, the map and the plume rule |
| `data/scenes.json` | date, plume measurements and wind for each image |
| `data/outlines-YYYY.json` | plume outlines on the map grid |
| `data/colour/` | satellite colour images (WebP) |
| `data/turbidity/` | turbidity images (8-bit grey PNG, about 40 m pixels) |
| `data/grid.json`, `data/zones.png` | map grid, river mouths, and land and lagoon masks |
| `data/passes.json` | cloud cover of satellite passes, and the winter passes ruled out by low sun or ice |

In the turbidity images, 0 means no data, codes 1–200 are 0.1–20 FNU in steps of 0.1, and codes 201–255 are 20–150 FNU in logarithmic steps. To save space, close values were merged at sea, so they are within about 6% of the original there; the lagoon is unchanged. Areas and distances in `scenes.json` were measured on the original 20 m maps.

## Sources

- Contains modified Copernicus Sentinel data 2017–2026.
- Wind: ERA5. Contains modified Copernicus Climate Change Service information. Neither the European Commission nor ECMWF is responsible for any use that may be made of it.
- Font: Instrument Sans, SIL Open Font License (`fonts/OFL.txt`).
