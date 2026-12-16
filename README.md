# Growing-season NDVI of northern Croatia with Sentinel-2 and openEO

A cloud-native remote sensing workflow that builds a cloud-free, 10 m **median NDVI composite** from Sentinel-2 for a ~2,850 km² study area in northern Croatia, then analyses it by land-cover class and against the 2022 drought summer.

![Median NDVI map](outputs/figures/ndvi_median_map.png)

## Questions

1. How green was the study area in the 2025 growing season (April to September)?
2. How does vegetation vigour differ between forest, cropland, grassland and built-up land?
3. How does 2025 compare with the dry summer of 2022?

## Key results

> _Fill in after running the notebook. Keep it to three bullets with numbers._

- Median growing-season NDVI of the study area: **…**
- Greenest class: **…** (median NDVI …); cropland shows the widest spread (P10–P90 …)
- 2025 vs 2022: mean ΔNDVI **…**; **…%** of pixels greener by more than 0.1

| ![NDVI by land cover](outputs/figures/ndvi_by_landcover.png) | ![NDVI change](outputs/figures/ndvi_change.png) |
|---|---|

## Method

```
Sentinel-2 L2A (B04 red, B08 NIR, 10 m)        Sentinel-2 SCL
            │                                       │
            │                       to_scl_dilation_mask (cloud, shadow, cirrus + buffer)
            └──────────────── mask ◄────────────────┘
                               │
                 NDVI = (NIR − Red) / (NIR + Red)
                               │
                     clip to study-area polygon
                     ┌─────────┴─────────┐
            median over time      count over time
            (composite)           (quality layer)
                     │
     ESA WorldCover 2021 ──► per-class statistics, 2025 − 2022 change map
```

| Choice | Why |
|---|---|
| **openEO on Copernicus Data Space** | All scene access, masking and compositing run server-side, so the hundreds of scenes that go into the median never need to be downloaded. |
| **Sentinel-2 L2A** | Atmospherically corrected surface reflectance, so it can be compared across dates and years. |
| **SCL mask with dilation** | Removes cloud, shadow and cirrus, plus a buffer around them. A plain class filter leaves bright, hazy cloud edges in. |
| **Median, not mean** | Robust to any cloud or shadow pixels that slip through the mask. |
| **April to September window** | A calendar-year median mixes dormant winter vegetation and snow with the growing season. |
| **Observation count layer** | Shows where the composite rests on few cloud-free looks. |
| **2022 comparison** | Same processing baseline (04.00+), and a known drought year, which gives a natural contrast. |

## Repository layout

```
├── data/study_area.geojson          study-area polygon (WGS84)
├── notebooks/
│   └── median_ndvi_northern_croatia.ipynb   end-to-end analysis
├── src/ndvi_pipeline.py             reusable functions (openEO graph builders + analysis)
├── tests/test_ndvi_pipeline.py      offline unit tests (mocked openEO back-end)
└── outputs/figures/                 figures used in this README
```

## Reproduce

1. Create a free [Copernicus Data Space](https://dataspace.copernicus.eu) account.
2. Install and run:
   ```bash
   pip install -r requirements.txt
   jupyter notebook notebooks/median_ndvi_northern_croatia.ipynb
   ```
   or open the notebook in Colab and run the clone cell at the top. The first openEO call asks you to log in in the browser.
3. To use a different area or period, replace `data/study_area.geojson` and edit the **Parameters** cell.

Run the tests (no account needed):
```bash
pip install -r requirements-dev.txt
pytest
```

## Limitations

- A seasonal median hides phenology, so crops with different peak months look alike. A monthly NDVI time series would separate them.
- The SCL mask is not perfect. The observation-count layer flags where the composite is weaker.
- WorldCover is from 2021 and does not capture later land-cover change.
- NDVI saturates over dense canopy, which understates differences between healthy forests.

## Possible extensions

- Monthly NDVI profiles per land-cover class (phenology curves).
- Use the same pipeline with other indices, such as NDMI for moisture stress in 2022.
- A small interactive web map of the composite (folium or leafmap).

## Data and credits

Contains modified Copernicus Sentinel data (2022, 2025), processed on the Copernicus Data Space Ecosystem.
ESA WorldCover 10 m 2021 v200, © ESA WorldCover project, CC BY 4.0.
