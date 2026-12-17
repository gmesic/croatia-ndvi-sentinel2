# Growing-season NDVI of north-western Croatia with Sentinel-2 and openEO

[![tests](https://github.com/gmesic/croatia-ndvi-sentinel2/actions/workflows/tests.yml/badge.svg)](https://github.com/gmesic/croatia-ndvi-sentinel2/actions/workflows/tests.yml)
[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/gmesic/croatia-ndvi-sentinel2/blob/main/notebooks/median_ndvi_croatia.ipynb)

A cloud-native remote sensing workflow that builds a cloud-free, 10 m **median NDVI composite** from Sentinel-2 for a ~2,850 km² study area in north-western Croatia (from Hrvatsko zagorje eastward), then analyses it by land-cover class and against the dry summer of 2022.

![Median NDVI map](outputs/figures/ndvi_median_map.png)

## In plain English

Healthy plants reflect a lot of near-infrared light and absorb red light. Satellites can measure both, and a simple formula turns the two into one number called **NDVI**: close to 0 means bare ground, roughly 0.6 to 0.9 means dense, healthy vegetation.

A single satellite photo is often spoiled by clouds. So this project takes every Sentinel-2 photo from April to September, removes the cloudy and shadowed spots, and keeps the **typical (median) value for each 10 × 10 m square**. The result is one clean "how green is it?" map of north-western Croatia. I then compare greenness between forests, fields and towns, and between 2025 and the dry summer of 2022.

The heavy work runs on the Copernicus servers, so the individual satellite scenes never have to be downloaded, only the finished results.

## Questions

1. How green was the study area in the 2025 growing season (April to September)?
2. How does vegetation vigour differ between forest, cropland, grassland and built-up land?
3. How does 2025 compare with the dry summer of 2022? (In the Croatia example: only slightly.)

## Key results (for the example area in Croatia)

These numbers describe the example study area that ships with the repository (`data/study_area.geojson`, north-western Croatia), 2025 growing season (April to September), 10 m pixels, 2,849 km² of valid NDVI. With your own area the notebook produces your own numbers:

- **Overall:** median NDVI **0.82** (mean 0.74). Forest dominates: tree cover is **59%** of the area with median NDVI **0.88**.
- **Land cover:** grassland 0.69, cropland **0.56**, built-up 0.36, permanent water -0.06. Cropland has the widest spread (10th to 90th percentile 0.33 to 0.72), as expected for fields in different crops and growth stages.
- **2025 vs 2022:** the two growing seasons are close. Mean change is **+0.005**, 7.9% of pixels are greener by more than 0.1 and 9.6% less green. Cropland is the only class that clearly dropped (-0.037); forest and grassland gained slightly (+0.01 to +0.02). So the dry 2022 summer leaves no strong signal in forest here.

| ![NDVI by land cover](outputs/figures/ndvi_by_landcover.png) | ![NDVI change](outputs/figures/ndvi_change.png) |
|---|---|

## The main output: a median NDVI GeoTIFF

The notebook saves the per-pixel median NDVI as a GeoTIFF, `ndvi_median_<label>.tif` (for the default run `ndvi_median_gs2025.tif`): one float32 band with values from -1 to 1 and no-data for pixels without a clear view, at 10 m resolution in the projection the back-end returns (UTM zone 33N, EPSG:32633, for this area). It opens directly in QGIS or ArcGIS.

- **In Colab** it is downloaded to your computer automatically when it is ready. Set `SAVE_TO_DRIVE = True` in the Parameters cell to keep a copy in your Google Drive as well (Colab asks for access).
- **Locally** it is written to the `outputs/` folder.
- It is not stored in this repository because the file is about 130 MB, above GitHub's limit for files uploaded in the browser. Running the notebook recreates it.
- **Annual median instead of growing season:** set `start="2025-01-01"` and `end="2026-01-01"` in `MAIN` in the Parameters cell.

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
| **openEO on Copernicus Data Space** | All scene access, masking and compositing run server-side, so the well over a hundred scenes that go into the median never need to be downloaded. |
| **Sentinel-2 L2A** | Atmospherically corrected surface reflectance, so it can be compared across dates and years. |
| **SCL mask with dilation** | Removes cloud, shadow and cirrus, plus a buffer around them. A plain class filter leaves bright, hazy cloud edges in. |
| **Median, not mean** | Robust to any cloud or shadow pixels that slip through the mask. |
| **April to September window** | A calendar-year median mixes dormant winter vegetation and snow with the growing season. |
| **Observation count layer** | Shows where the composite rests on few cloud-free looks. |
| **2022 comparison** | Same version of the Sentinel-2 processing, and a dry summer in much of Europe, which gives a natural contrast. |

## Repository layout

```
├── data/study_area.geojson                study-area polygon of the Croatia example (WGS84)
├── notebooks/median_ndvi_croatia.ipynb    end-to-end analysis
├── src/ndvi_pipeline.py                   reusable functions (openEO graph builders + analysis)
├── tests/test_ndvi_pipeline.py            offline unit tests (mocked openEO back-end)
├── outputs/figures/                       figures used in this README
├── .github/workflows/tests.yml            runs the tests on every push
├── requirements.txt, requirements-dev.txt
└── LICENSE
```

## Reproduce

1. Create a free [Copernicus Data Space](https://dataspace.copernicus.eu) account.
2. Install and run:
   ```bash
   pip install -r requirements.txt
   jupyter notebook notebooks/median_ndvi_croatia.ipynb
   ```
   or open the notebook in Colab (File > Open notebook > GitHub). Its first cell fetches the repository and installs the packages by itself. The first openEO call asks you to log in in the browser.
3. To use a different area or period, see [Use it for your own area](#use-it-for-your-own-area) below.

Run the tests (no account needed):
```bash
pip install -r requirements-dev.txt
pytest
```

## Use it for your own area

1. **Draw your area.** In a free tool such as [geojson.io](https://geojson.io) or QGIS, draw a polygon and save it as GeoJSON. Replace `data/study_area.geojson` with it. In Colab, upload your file into the `croatia-ndvi-sentinel2/data` folder in the file panel on the left (right-click the folder, Upload), or point `AOI_PATH` in the Parameters cell at it. It must use ordinary latitude/longitude (WGS84), which is the default in both tools, and it should contain a single feature.
2. **Pick your dates.** In the notebook's **Parameters** cell, change `start` and `end`. Choose the months when plants are growing and the sky is clearest: for example April to September in Central Europe, or the dry season in the tropics, where the rainy season is mostly cloud.
3. **Run all cells from the top.** You need a free Copernicus Data Space account. If you change the GeoJSON after running some cells, restart the session first so that every step uses the same area.

Good to know:
- Sentinel-2 data is available from 2017 onwards, so comparison years must be after that.
- Keep the area to a few thousand km² to start. Larger areas need more processing time, and the free account has a monthly processing allowance.
- The land-cover step uses ESA WorldCover, which is global, so it works anywhere.
- Very cloudy regions need a longer date range to get enough clear views. The observation-count map shows if you have too few.

## Limitations

- A seasonal median hides phenology, so crops with different peak months look alike. A monthly NDVI time series would separate them.
- In the Croatia example, cloud-free observations per pixel range from 17 to 48 (median 33), with a sharp diagonal boundary, most likely where neighbouring Sentinel-2 orbits overlap. The eastern half is a little noisier.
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
