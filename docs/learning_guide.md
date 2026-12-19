# Learning guide: explain every part of this project without notes

This guide is for the author. After reading it you should be able to answer, in an interview, what every cell of `notebooks/median_ndvi_croatia.ipynb` does, why it is there, and what its limits are.

**How to read the evidence tags.** Every factual claim is one of these:

* **[code]** you can see it in `src/ndvi_pipeline.py` or the notebook.
* **[real run]** it comes from your actual run on the Croatia example.
* **[docs]** it comes from public openEO, Copernicus or ESA documentation, read in December 2026. Such facts, above all credits and quotas, can change.
* **[not verified]** I could not confirm it. Section 10 says how to check each of these yourself. Say "I would have to check" in an interview, not a guess.

> **Read this first: annual versus growing season.**
> Your *original* Colab notebook computed an **annual** median for 1 January 2025 to 1 January 2026. The notebook in this repository computes a **growing-season** median, **1 April to 30 September 2025** (the end date is exclusive). The method is the same; only the dates differ, and so the numbers differ too. If someone asks "is this the annual median NDVI?", the honest answer is: "The first version was annual. The portfolio version uses April to September, because winter scenes are cloudy, sometimes snow-covered and show dormant vegetation, so a full-year median mixes two different signals."

---

## Contents

1. [The story in 10 sentences](#1-the-story-in-10-sentences)
2. [openEO itself](#2-openeo-itself)
3. [Cell by cell](#3-cell-by-cell)
4. [What the clean-up changed (before and after)](#4-what-the-clean-up-changed-before-and-after)
5. [Interpretation](#5-interpretation)
6. [Every number and parameter](#6-every-number-and-parameter)
7. [Twenty interview questions](#7-twenty-interview-questions)
8. [Five hands-on exercises](#8-five-hands-on-exercises)
9. [Glossary](#9-glossary)
10. [What I could not verify, and how to check it](#10-what-could-not-be-verified-and-how-to-check-it)

---

## 1. The story in 10 sentences

1. I wanted a map of how green north-western Croatia is, so I used **NDVI**, an index computed from the red and near-infrared light that plants reflect.
2. The data come from **Sentinel-2**, a group of European satellites (two in 2022, three in 2025) that image every spot on land every few days at 10 m pixel size, free of charge.
3. Downloading and processing hundreds of full scenes on my own computer would be slow and huge, so I used **openEO** on the **Copernicus Data Space Ecosystem (CDSE)**, which runs the processing on the data centre's servers and sends back only the result.
4. In Python I *describe* the computation (load red and near-infrared bands for my area and dates, remove clouds, compute NDVI, take the median over time), and nothing runs until I start a **batch job**.
5. Clouds, cloud shadows, cirrus and snow would ruin the vegetation signal, so I remove them with the satellite's own **Scene Classification Layer (SCL)**, using a process that also widens (dilates) the masked areas to catch hazy cloud edges.
6. For each pixel I then take the **median** of all clear NDVI values over the season, which is robust against the odd bad value that slipped through the mask.
7. The result is a GeoTIFF, about 130 MB for my 2,850 km² area, that opens in QGIS; I also compute a layer that counts how many clear observations each pixel's median rests on.
8. To interpret the map I compared NDVI across **ESA WorldCover** land-cover classes: forest came out at 0.88, grassland 0.69, cropland 0.56, built-up 0.36 and water below zero, which is what the physics predicts.
9. I compared the 2025 growing season with 2022 and found almost no difference (mean change +0.005). A six-month median is no drought test, so I do not claim that the 2022 drought had no effect.
10. The original notebook was an annual median that ended at the download; the portfolio version adds the growing-season window, the quality layer, sanity checks, land-cover statistics, tests and documentation, and I can explain each step and its limits.

---

## 2. openEO itself

### What openEO is
openEO is an open standard (a common language and a common web interface) for processing Earth-observation data. You write the same kind of Python code, and any compatible service, called a **back-end**, can run it. It is not a satellite or a dataset. It is the layer between you and the data.
**[docs]**

### What the Copernicus Data Space Ecosystem (CDSE) is
CDSE is the European Union's free data platform for Copernicus satellite data, including all Sentinel missions. It offers downloads, a catalogue, and processing services. One of its processing services is an **openEO back-end** at `openeo.dataspace.copernicus.eu` (this is the `BACKEND_URL` in the code). You need a free CDSE account.
**[docs] [code]**

### How a process graph works: lazy building, remote execution
When I write

```python
s2 = connection.load_collection("SENTINEL2_L2A", ...)
ndvi = (nir - red) / (nir + red)
```

**nothing is downloaded and nothing is calculated.** The Python client only records each step in a **process graph**, a JSON description such as "load these bands, then mask, then divide, then reduce over time". This is called **lazy** building. Only when I call `create_job(...).start_and_wait()` (or `.download()`) is the whole graph sent to the back-end, which runs it next to the data. So the heavy part (hundreds of scenes) never touches my laptop or the Colab machine; only the final GeoTIFF comes back.
**[code] [docs]**

Useful trick for an interview: `cube.to_json()` prints the process graph. You can show that it is plain data. **[not verified in this repo, but a standard client method; try it once]**

### Synchronous download versus batch job
* **Synchronous** (`cube.download("file.tif")`): you send the graph and wait on an open connection. It is meant for small areas or quick tests, and it has a time limit on the back-end (I did not verify the exact number).
* **Batch job** (`create_job` → `start_and_wait` → download results): the back-end queues the job, runs it in the background, stores the result, and you download it afterwards. This is the right choice for a 2,850 km² area over six months. The notebook uses batch jobs only (`run_job` in the code).

**[code] [docs]**

### Authentication (OIDC) and why credentials must never be printed or committed
`connect()` calls `openeo.connect(url).authenticate_oidc()`. OIDC (OpenID Connect) is the standard "log in with an account" mechanism. On the first run you get a **device code** flow: the notebook prints a web address and a short code, you open the address in a browser, log in to your CDSE account, and enter the code. The Python client then keeps a **token** so you are not asked again every time (it stores a refresh token in a small file on the machine; in Colab that disappears with the session).
**[code]** for the call; **[docs]** for the flow; the token location is **[not verified]**.

Why it matters:
* A token or password is the key to your account and your credit balance. Anyone who has it can run jobs as you.
* Notebook files store **outputs**. In the original notebook the `describe_account()` call printed the account name and e-mail into the saved outputs. That is why the clean-up removed it. Never print tokens, never commit `.json` credential files, and clear outputs before sharing if you are unsure.

### Free quotas and credits
CDSE gives free users a monthly balance of **credits** that are consumed by processing. When I checked (December 2026) the documentation said roughly:
* about **10,000 free credits per month** for general users (a temporary boost; the baseline was not stated), more for some user groups,
* a batch job costs a small fixed overhead (2 credits) plus credits for the CPU, memory and storage used; a synchronous request costs a fixed 7 credits,
* at most **2 concurrent processing jobs** and about **12 requests per minute**,
* free credits cannot be refunded.

**[docs, subject to change; check the current CDSE documentation before quoting numbers]**
You chose not to look up how many credits your own runs used, so say "I did not record my credit usage" if asked.

---

## 3. Cell by cell

The notebook has 27 cells (markdown and code). The table of code cells is below, then one subsection per topic. Line references are to `src/ndvi_pipeline.py` unless said otherwise.

| # | Section | What it does in one line |
|---|---------|--------------------------|
| 2 | 1. Setup | Clones the repo in Colab, installs packages, imports the module |
| 4 | 2. Parameters | All settings in one place: area, dates, cloud filter, outputs |
| 6 | 3. Study area | Loads the polygon, prints bounding box and area, plots the outline |
| 8 | 4. Connect | Logs in to openEO |
| 10 | 5. Process graphs | Builds (does not run) the NDVI median, count and WorldCover graphs |
| 12 | 6. Batch jobs | Runs the jobs on the back-end and downloads GeoTIFFs |
| 14 | 7. GeoTIFF | Copies the median to a stable name, prints facts, offers a download |
| 16 | 8. Sanity checks | Checks the raster covers the area, values are plausible, counts are enough |
| 18 | 9. Maps | Median NDVI map and observation-count map |
| 20 | 10. Histogram | NDVI value distribution |
| 22 | 11. Land cover | NDVI per WorldCover class |
| 24 | 12. Change | 2025 minus 2022 |
| 25 | (check) | Tells you whether you are on the Croatia example |

### 3.1 Setup (cell 2)

**What it does.** In Colab (`"google.colab" in sys.modules`), it clones this repository (or pulls the latest), installs `openeo` and `rasterio`, and changes into the `notebooks` folder. Everywhere, it works out the repository root, adds `src/` to the import path, and imports `ndvi_pipeline` as `P`.
**Why.** Colab starts with an empty machine; without cloning there would be no code and no GeoJSON.
**Without it.** `import ndvi_pipeline` fails with "No module named".
**Key lines.**

```python
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "openeo", "rasterio"], check=True)
sys.path.insert(0, str(ROOT / "src"))   # lets "import ndvi_pipeline" find src/ndvi_pipeline.py
import ndvi_pipeline as P
```

**Known trap.** If a Colab session imported an old version of the module before a code update, Python keeps the old one in memory. Fix: *Runtime → Restart session*, then run all cells. This is what happened with the `assert_raster_covers` error.

### 3.2 Parameters (cell 4)

**What it does.** Defines everything that changes between runs: `AOI_PATH` (the polygon), `MAIN` (April–September 2025, 80% scene cloud cap, label `gs2025`), `COMPARE` (the same for 2022), plot size, and what to do with the GeoTIFF in Colab.
**Why.** One place to edit means no hunting through code, and the file names and labels follow the dates automatically.
**Without it.** Dates and settings would be scattered through the cells and easy to leave inconsistent.
**Key lines.**

```python
MAIN = P.CompositeConfig(start="2025-04-01", end="2025-10-01", max_cloud_cover=80, label="gs2025")
```

`end` is **exclusive** (openEO convention), so this means 1 April up to and including 30 September.

### 3.3 Study area (cell 6)

**What it does.** Reads the polygon with `P.load_aoi` (which stops with an error unless the file holds exactly one feature), prints its bounding box (`P.bbox_extent`) and its area (computed on the WGS84 ellipsoid with `pyproj.Geod`, not by multiplying degrees), and draws the outline.
**Why.** To confirm you are working on the area you think you are, and to know the size before spending credits.
**Without it.** A wrong or empty file would only show up after a long job. The note for areas under 10 km² warns that per-class statistics will be thin.
**Key point.** A degree of longitude is shorter than a degree of latitude at 46° N, so `set_aspect(1 / cos(latitude))` keeps the outline from looking stretched.

### 3.4 Connect (cell 8)

**What it does.** `connection = P.connect()` → `openeo.connect("openeo.dataspace.copernicus.eu").authenticate_oidc()`.
**Why.** Every job needs an authenticated account because processing costs credits.
**Without it.** The back-end rejects the job. See section 2 for the login and for why nothing here prints account details.

### 3.5 Process graphs (cell 10) and `build_masked_ndvi`

This is the core. The function `build_masked_ndvi` does four things.

#### a) `load_collection`: which data, where, when, which bands

```python
s2 = connection.load_collection(
    "SENTINEL2_L2A",
    spatial_extent=extent,            # the polygon's bounding box, EPSG:4326
    temporal_extent=["2025-04-01", "2025-10-01"],
    bands=["B04", "B08"],             # red and near-infrared
    max_cloud_cover=80,               # skip scenes with more than 80% cloud
)
```

* **Which collection: L2A, not L1C.** Sentinel-2 comes in levels. **L1C** is *top-of-atmosphere* reflectance: what the satellite saw, including haze and scattering by the air. **L2A** is *bottom-of-atmosphere* (surface) reflectance: an atmospheric correction has been applied so values are closer to what the ground reflects, and it comes with the SCL classification. For comparing places and dates, L2A is the right level. NDVI from L1C would be affected by atmospheric haze.
* **Spatial extent.** `load_collection` accepts only a rectangle, so the code passes the **bounding box** of the polygon. The exact polygon is applied later by `mask_polygon` (see d).
* **Temporal extent.** Start inclusive, end exclusive. Everything with an acquisition time in that range is loaded.
* **Bands.**
  * **B04 = red**, centre about 665 nm, 10 m pixels. Healthy leaves absorb red light for photosynthesis, so red reflectance is low.
  * **B08 = near-infrared (NIR)**, centre about 833 nm, 10 m pixels. Leaf structure scatters NIR strongly, so NIR reflectance is high.
  * **SCL = Scene Classification Layer**, 20 m native pixels, loaded separately (see 3.6).
* **Why `max_cloud_cover=80`.** A coarse scene-level filter using the cloud percentage in the product's metadata. It drops scenes that are almost entirely cloud before any pixel-level work. It is deliberately loose: 80 means you only lose the cloudiest scenes, because a mostly cloudy scene can still have clear patches that the pixel mask will rescue. It is *not* the cloud removal itself. The original notebook had no such filter.
**[code]**

**Output grid.** The notebook sets no resolution or CRS, so the back-end uses the native 10 m grid of the bands in an automatically chosen UTM zone. Your real run produced **EPSG:32633** (UTM zone 33N, metres) with **10 m** pixels. **[real run]** The collection's CRS is documented as "AUTO 42001", meaning "pick the UTM zone from the extent". **[docs]**

#### b) Scaling and offsets of the reflectance values

* Sentinel-2 L2A stores reflectance as integers (int16). The real reflectance is the integer × **0.0001** (scale factor): a stored 400 means 0.04. **[docs]**
* From processing baseline **04.00** (data processed from **25 January 2022** on), the raw product also contains a **+1000 offset**: reflectance = (integer − 1000) × 0.0001. This was introduced so that very dark surfaces do not produce negative values that cannot be stored. **[docs]** (Exact date: I recalled it; double-check if you quote it.)
* **Does this notebook need an offset correction? No.** The CDSE collection metadata (`connection.describe_collection("SENTINEL2_L2A")`) lists B04 and B08 with scale 0.0001 and **offset 0**: the back-end has already removed the +1000, so the values you get are surface reflectance on the 0–1 scale (stored scaled). **[docs: collection metadata, December 2026]** And NDVI is a **ratio**, so the ×0.0001 scale cancels anyway: (0.40 − 0.04)/(0.40 + 0.04) is the same as (4000 − 400)/(4000 + 400).
* **Where the offset would matter.** If you took raw tile files (for instance from a direct download) and computed NDVI from the integers, you would have to subtract 1000 first. The offset does not cancel in a ratio: with red = 1400 and NIR = 5000 the wrong result is (5000 − 1400)/(5000 + 1400) = 0.56, while the right one is (4000 − 400)/(4000 + 400) = 0.82. On CDSE this does not limit which years you can compare, because the back-end removes the offset for every year. The 2022 scenes it serves were reprocessed in 2024 with baseline 05.10, the 2025 scenes use 05.11: close, but not identical. **[docs: CDSE STAC catalogue, December 2026]**

#### c) Cloud mask: see 3.6.

#### d) NDVI formula and clipping

```python
s2_masked = s2.mask(cloud_mask)           # masked pixels become "no value"
red = s2_masked.band("B04")
nir = s2_masked.band("B08")
ndvi = (nir - red) / (nir + red)          # NDVI
return ndvi.mask_polygon(geometry)        # keep only pixels inside the polygon
```

* **NDVI = (NIR − Red) / (NIR + Red).** Healthy vegetation: NIR high, red low → close to +1 (0.7 to 0.9). Bare soil: NIR and red similar → near 0 to 0.2. Water: NIR lower than red → negative. Clouds and snow: NIR and red similar and high → near 0, which is why they must be masked: a cloud looks "not green" and drags the value down.
* **Value range.** Mathematically −1 to +1, because the numerator is never larger in magnitude than the denominator when both reflectances are positive. `sanity_check_ndvi` raises an error if any value is outside [−1.0001, 1.0001]. Your real run: min −0.45, max 0.947, median 0.823.
* **Division by zero.** If NIR + red is exactly 0 (for example a pixel with no value), the result is undefined and the output stays empty there. How exactly the back-end treats it is **[not verified]**.
* **`mask_polygon`.** The data were loaded for the rectangular bounding box; this step sets every pixel outside the real polygon to no-data. For your nearly rectangular area it removes very little, but it makes the code correct for irregular shapes.

### 3.6 The SCL cloud mask in detail

```python
scl = connection.load_collection("SENTINEL2_L2A", ..., bands=["SCL"], max_cloud_cover=80)
cloud_mask = scl.process("to_scl_dilation_mask", data=scl)
```

**What SCL is.** A classification of every pixel into one of 12 classes, produced by ESA's atmospheric-correction processor (Sen2Cor). **[docs]**

| Value | Class | Kept by the default mask? |
|------:|-------|---------------------------|
| 0 | No data | removed |
| 1 | Saturated or defective | removed |
| 2 | Topographic cast shadows (called "dark features/shadows" before 25 Jan 2022) | **kept** (see below) |
| 3 | Cloud shadows | removed |
| 4 | Vegetation | kept |
| 5 | Not vegetated | kept |
| 6 | Water | kept |
| 7 | Unclassified | kept |
| 8 | Cloud, medium probability | removed |
| 9 | Cloud, high probability | removed |
| 10 | Thin cirrus | removed |
| 11 | Snow or ice | removed |

The "kept/removed" column follows the **defaults** of `to_scl_dilation_mask`. The back-end itself lists them: `connection.describe_process("to_scl_dilation_mask")` gives `mask1_values` 2, 4, 5, 6, 7 and `mask2_values` 3, 8, 9, 10, 11. That the first list is the classes to keep comes from the openEO community example. **[docs: describe_process, December 2026]**

**What `to_scl_dilation_mask` does.** It is a *non-standard* process offered by the CDSE back-end, not part of the core openEO specification. Per the community example: it builds a "mask 1" for pixels *not* in a list of good classes (default 2, 4, 5, 6, 7), smoothed with a Gaussian kernel of 17 pixels and a small threshold, and a "mask 2" for pixels in a list of bad classes (default 3, 8, 9, 10, 11), smoothed with a much larger Gaussian kernel of 201 pixels, and combines them with OR. In plain words: it finds the bad pixels and then **widens** them, clouds more than other classes. The output is 1 where the pixel is masked and 0 where it is valid. The optional erosion step is off by default (`erosion_kernel_size` 0). The back-end marks the process as experimental. **[docs: describe_process for the classes, kernel sizes and erosion; community example for how the masks are combined and the thresholds]**

**Is the mask dilated? Yes**, that is the whole point of using this process instead of keeping only class 4/5/6/7. A plain class filter removes the pixels labelled cloud but leaves the **bright, hazy edges and thin outskirts** of clouds, which are classified as vegetation or unclassified yet are contaminated. Dilation removes a margin around each cloud. The cost is that some clear pixels near clouds are thrown away too, and that the mask is blunt and not tuned to Croatia.

**Why each hazard matters.**
* **Cloud (8, 9):** thick cloud hides the surface; NDVI near 0 or even negative.
* **Cloud shadow (3):** a shadowed field reflects far less NIR, so NDVI drops falsely.
* **Thin cirrus (10):** a faint veil you may not see, which brightens red and flattens NDVI.
* **Snow or ice (11):** high reflectance in red; NDVI near 0 or negative. Relevant in winter, which is one reason for the growing-season window.
* **No data and saturated (0, 1):** no valid measurement.

**Class 2 (topographic cast shadows) is kept by default.** That is a real weakness in hilly terrain: a north-facing slope in shade can be darker in both bands and give a distorted NDVI, and the mask does not remove it. Mention this honestly (section 5).

**Resampling of SCL.** The SCL has 20 m pixels, the bands 10 m (collection metadata). The openEO definition of `mask` says the mask is aligned to the data with `resample_cube_spatial` and its default method, which `describe_process` gives as `near` (nearest neighbour). **[docs: process definitions, December 2026]**

**Why SCL is loaded separately and why `.mask`.** `s2.mask(cloud_mask)` replaces the value of every masked pixel with "no value", so it neither counts in the median nor in the count layer.

### 3.7 Temporal median (`build_median_ndvi`)

```python
ndvi_series.reduce_dimension(dimension="t", reducer="median")
```

`reduce_dimension` collapses one dimension, here the time axis `t`, into a single value for every pixel. At each pixel the many NDVI values (one per clear date) become the **median**: sort them, take the middle one.

**Why median, not mean or maximum.**
* **Mean:** every leftover cloud edge or shadow with a low NDVI pulls the mean down; with ~30 values, a few bad ones matter. The median ignores a few extreme values at either end.
* **Maximum:** the "maximum NDVI composite" is a classic, and it does remove clouds (clouds lower NDVI). But it picks the single greenest observation, which can be a glint, an unmasked bright pixel, or the peak of the season, so it systematically over-estimates vigour and is noisy. It also hides the typical state of the vegetation.
* **Median:** robust and represents the typical value across the season. The price: it does not capture peaks or phenology (see section 5).

**No-data handling.** openEO's median reducer ignores no-value entries (masked pixels) by default (`ignore_nodata` is true in `describe_process("median")`), so the median is over clear observations only. **[docs: describe_process]** If a pixel has *no* clear observation at all, its result is empty (no-data). The count layer lets you see how many each pixel had (real run: min 17, so none empty). **[real run]**

### 3.8 Valid-observation count (`build_valid_count`)

Same graph but `reducer="count"`: number of non-empty values per pixel (by default `count` counts only valid values). The notebook computes it for 2022 too and prints it in section 12. This is your quality layer. A median of 3 values is much less trustworthy than a median of 33. Real run: median 33, minimum 17, maximum about 48, and 0.0% of pixels have fewer than 5. **[real run]**

### 3.9 WorldCover (`build_worldcover`)

Loads the ESA WorldCover 2021 land-cover map (10 m, 11 classes, band `MAP`) for the same area. The collection has a time axis with a single entry, so `reduce_dimension("t", "max")` flattens it to 2D. Used only to group NDVI by land cover.

### 3.10 Batch jobs (cell 12) and `run_job`

```python
job = cube.create_job(out_format="GTiff", title=title)
job.start_and_wait()                  # polls until finished
job.get_results().download_files(job_dir)
```

* `out_format="GTiff"`: the result is a GeoTIFF.
* **Skip if exists.** `run_job` skips a job when the target file is already there, so re-running a notebook does not spend credits twice.
* **Hashed names.** `output_name` adds a short **SHA-1 hash** (8 hex characters) of the polygon and the configuration to the file name. That way a changed area or changed dates produce a *new* name and force a new job. Without it, old results from a different area would be silently reused (a bug in an earlier version, fixed in the clean-up).
* **One-file check.** The code raises an error unless exactly one `.tif` came back.

### 3.11 The GeoTIFF export and loading it in QGIS (cell 14)

`export_geotiff` copies the hashed file to the stable name `ndvi_median_gs2025.tif`. The cell prints size, CRS, pixel size and data type, and in Colab offers a browser download and an optional copy to Google Drive.

**What is in the file.** One band of **float32** NDVI values, 10 m pixels, **EPSG:32633**, **[real run]**, about 130 MB for 2,850 km². Empty pixels carry a no-data value. Which value the back-end writes (often NaN or a large negative number) is **[not verified]**; check with QGIS or `rasterio`.

**How to load it correctly in QGIS.**
1. *Layer → Add Layer → Add Raster Layer* (or drag the file in).
2. Open *Layer Properties → Information*: confirm CRS EPSG:32633, pixel size 10, data type Float32, and read the **no-data** value there. If no-data values are drawn as an extreme colour, set *Transparency → Additional no data value* to that value.
3. *Symbology*: render type **Singleband pseudocolor**, a colour ramp such as RdYlGn, and set **Min −0.2 and Max 0.9** (what the notebook plots use). Without fixed limits QGIS stretches to the extremes and a few outliers make the map look washed out.
4. Leave the layer in its own CRS (EPSG:32633). QGIS reprojects it on the fly when the project uses another CRS, and you need not convert the file.

### 3.12 Sanity checks (cell 16)

Checks, in order, and why:
1. **Polygon unchanged since section 3**: if you edit the GeoJSON after running cells, stop. Prevents mixed-up areas.
2. **`assert_raster_covers`**: the downloaded raster must actually cover at least 95% of the polygon; otherwise a stale file or a wrong area.
3. **`sanity_check_ndvi`**: values within [−1, 1], at least one valid pixel; prints valid pixel count, min, max, mean, median.
4. **Valid km²** equals pixel count × pixel area, to compare with the polygon area. Real run: 2,849 km² of 2,850 km².
5. **`assert_same_grid`**: the NDVI and count rasters must have identical shape, CRS and transform, or per-pixel operations would be wrong.
6. **Observation counts**: median, min, and share of pixels with fewer than 5 clear values.

Without these, a wrong result would look like a normal map.
*Why `valid_fraction_of_raster` is 0.933:* the raster is the rectangle around the polygon in UTM, and the polygon is a rectangle in the Croatian grid, so it looks slightly rotated and the corners are empty.

### 3.13 Maps, histogram, land cover, change (cells 18–24)

* **Map and count map.** Axes are in **kilometres** with the CRS named in the labels (an earlier version showed raw metres with an offset like 1e6). Colour limits −0.2 to 0.9, `RdYlGn`. `PLOT_MAX_SIZE=3000` reads a thinned version of the raster so plotting 30 million pixels does not exhaust memory.
* **Histogram.** 120 bins from −0.3 to 1.0. Real run: sharp peak between 0.85 and 0.92.
* **Land cover.** `align_to` reprojects WorldCover onto the NDVI grid with **nearest neighbour** (the only correct choice for classes: averaging "10" and "40" would invent a class 25). `summarise_by_class` gives area, mean, median, 10th and 90th percentile per class and drops classes with fewer than 100 pixels (too few for stable statistics).
* **Change.** `ndvi_change(new, old, threshold=0.1)` computes new − old per pixel, the mean change, and the share of pixels that gained or lost more than 0.1.

### 3.14 The "which area am I on" cell (cell 25)

Compares your polygon with the Croatia bounding box (`bbox_matches`, tolerance 0.001°), and the start, end and cloud filter of `MAIN` and `COMPARE` with the example's, and prints whether the written findings apply to your run.

---

## 4. What the clean-up changed (before and after)

"Changes the result?" means: does your median NDVI map differ because of this change.

| # | Aspect | Before (your original) | After (this repo) | Why | Changes the result? |
|---|--------|------------------------|-------------------|-----|---------------------|
| 1 | Time window | 1 Jan 2025 to 1 Jan 2026 (annual) | 1 Apr to 1 Oct 2025 (growing season) | Winter scenes are cloudy, sometimes snowy and show dormant vegetation; an annual median mixes seasons | **Yes**, the main change. Values and the number of observations per pixel both differ (I did not run the annual version again, so I cannot give the size of the difference) |
| 2 | Scene cloud filter | None | `max_cloud_cover=80` on both loads | Drops almost fully cloudy scenes early; reduces load | **Slightly**, only if some retained clear patches were in very cloudy scenes |
| 3 | Clipping | Bounding box only | `mask_polygon` to the polygon | Correct for non-rectangular areas | **Tiny** here (the area is nearly a rectangle); pixels outside the polygon become empty |
| 4 | Cloud mask itself | `to_scl_dilation_mask` | the same process, same defaults | (unchanged) | No. The cloud-removal step is the same as in your original |
| 5 | NDVI formula and median | (NIR−Red)/(NIR+Red), median over time | same | (unchanged) | No |
| 6 | Valid-observation count | Not computed | Extra job with the `count` reducer | A median without its sample size can't be trusted | No (a new, separate layer) |
| 7 | Land cover and class statistics | Not there | WorldCover 2021 per-class NDVI | To interpret the map | No (analysis added) |
| 8 | 2022 comparison | Not there | Same method on April–Sep 2022, ΔNDVI | A simple, interpretable test of the data | No (analysis added) |
| 9 | Output file name | `openEO.tif` | Hashed name per run, plus stable `ndvi_median_<label>.tif` | A fixed name let old results be reused for a different area (stale-result bug) | No (same pixels) |
| 10 | Sanity checks | None | Plausibility, same grid, raster covers polygon, polygon unchanged | A wrong result should fail loudly | No (can only stop a bad run) |
| 11 | Account details | `describe_account()` printed name and e-mail into saved outputs | Removed | Privacy: public repo | No |
| 12 | Code structure | One long notebook with a failed attempt and duplicate cell | Logic in `src/ndvi_pipeline.py`, notebook only sets parameters and tells the story | Readable, testable, reusable | No |
| 13 | Parameters | Hard-coded in cells | All in one Parameters cell | Easy to change | No |
| 14 | Input polygon | Lived only in Colab `/content` | `data/study_area.geojson` in the repo | Reproducible | No |
| 15 | Plots | None | Maps (km axes, outline), histogram, bar chart, change map | See the result | No |
| 16 | Tests and CI | None | 20 tests with pytest on GitHub Actions | Catch regressions | No |
| 17 | Licence and docs | None | MIT licence, README, this guide | Reuse and clarity | No |
| 18 | Colab convenience | Manual | Auto-clone, download and optional Drive copy | Easier use | No |

**Explain with care.** Only rows 1 to 3 can change the numbers, and row 1 dominates. So the 2025 growing-season map is **not** comparable pixel for pixel with your original annual map. If an interviewer asks "did the cleaning change your map?", say: "The cloud masking and NDVI maths are unchanged. I changed the time window to April–September on purpose, so the values differ from the annual version, and I added a scene cloud filter and a polygon clip, which change very little."

---

## 5. Interpretation

### Typical NDVI by surface (growing season)
Ranges are rules of thumb; your real run is in the last column. **[real run]** for those values.

| Surface | Rule of thumb | Why | Your median (Croatia) |
|---------|---------------|-----|-----------------------|
| Dense forest | 0.8 to 0.9 | Lots of leaves, strong NIR, strong red absorption | 0.88 (10th to 90th percentile 0.73–0.90) |
| Cropland | 0.3 to 0.8, varies widely | Depends on crop and growth stage; bare after harvest | 0.56 (0.33–0.72) |
| Grassland | 0.5 to 0.8 | Less leaf layer, mown or grazed | 0.69 |
| Built-up | 0.1 to 0.4 | Roofs and roads are dark in NIR; gardens add some green | 0.36 |
| Water | below 0 (about −0.3 to 0.1) | Water absorbs NIR, so NIR is lower than red | −0.06 |
| Bare soil or sparse vegetation | 0.05 to 0.2 | NIR and red are similar | 0.09 |

Built-up is higher than the textbook value because a 10 m pixel in a village includes trees and gardens.

### Why an annual median mixes seasons
A winter pixel of cropland is bare soil (NDVI ~0.2), a summer one is full green (0.8). A year-long median lands somewhere in between and describes neither season. Add snow, low sun and leafless deciduous forest in winter, and an annual median is hard to interpret. A growing-season median compares like with like. It still blends spring, summer and early autumn.

### Pitfalls
* **Mixed pixels.** A 10 m pixel can contain several surfaces (road plus field edge, forest edge). The NDVI is an average, and the WorldCover class is just the dominant one.
* **Terrain shadows in hills.** Class 2 shadows are not masked by default, so shaded slopes can have darker, biased values. Look at the hills (Ivanščica and Kalnik are inside or close to the study area) and compare slopes.
* **Residual clouds and shadows.** The mask is good, not perfect; thin or small clouds and their shadows can survive. The median reduces their effect, the count layer shows where fewer observations exist.
* **Few clear observations.** In winter there are fewer, and an annual composite is dominated by the clearer months. In your example every pixel has at least 17 clear values.
* **Saturation.** In dense canopy NDVI flattens near 0.9, so differences between healthy forests are hidden.
* **Phenology.** A median over six months hides timing: crops that peak in May and ones that peak in August both end up mid-range.
* **WorldCover is 2021**, so newer land-cover change is missing.
* **Orbit-overlap seam.** Your count map shows a diagonal boundary near easting 610 km with more observations to the west. It is the eastern edge of the swath of Sentinel-2 relative orbit 122: in the CDSE STAC catalogue its scene footprints reach about easting 610 km in the south and 618 km in the north, while orbit 79 covers the whole area. West of the edge two orbits see the ground, east of it only one. **[docs: STAC footprints, checked December 2026]**

### How many clear observations does a pixel rest on?
Use the `valid_count` raster (section 8 of the notebook prints it). For the Croatia example: median 33, minimum 17, about 48 at most, and no pixel with fewer than 5. **[real run]** To check for your own area: look at the count map, the printed statistics and the share of pixels below a threshold such as 5 or 10. A median over fewer than about 5 observations should not be trusted.

---

## 6. Every number and parameter

| Where | Parameter / value | What it is | Why this value | If it were different |
|-------|-------------------|------------|----------------|----------------------|
| Parameters | `start="2025-04-01"`, `end="2025-10-01"` | Growing season, end exclusive | April–September covers leaf-out to late season in temperate Europe | A June–August window gives a "peak summer" composite with fewer observations; a full year mixes seasons |
| Parameters | `max_cloud_cover=80` | Scene-level cloud cap in percent | Loose: removes only nearly fully cloudy scenes, keeps scenes with clear patches | Lower (say 20) keeps fewer, clearer scenes and lowers the count; 100 keeps all scenes and costs more |
| Parameters | `label="gs2025"` | Short name used in file names | Readability | Only names change |
| Parameters | `COMPARE` 2022 | Second growing season for the comparison | Same method; a [drought year in much of Europe](https://climate.copernicus.eu/esotc/2022/drought); baselines 05.10 (2022) and 05.11 (2025), offset removed by the back-end for both | Another year changes the comparison |
| Parameters | `RUN_COMPARISON=True` | Whether to compute 2022 | Set False to save credits | Skips section 12 |
| Parameters | `PLOT_MAX_SIZE=3000` | Max plotted pixels on the long side | Keeps memory use low | Larger means sharper but slower plots; no effect on data |
| Parameters | `DOWNLOAD_IN_COLAB`, `SAVE_TO_DRIVE`, `DRIVE_FOLDER` | What to do with the GeoTIFF | Convenience | Only delivery changes |
| openEO | `SENTINEL2_L2A` | Surface-reflectance collection | See 3.5 | L1C would include atmospheric haze |
| openEO | `bands=["B04","B08"]` | Red and NIR | The two bands NDVI needs | Other bands do not give NDVI |
| openEO | `bands=["SCL"]` | Classification layer | For the cloud mask | No mask means clouds in the median |
| openEO | `to_scl_dilation_mask` defaults (good classes 2,4,5,6,7; bad classes 3,8,9,10,11; kernel sizes 17 and 201 px; erosion 0; thresholds ~0.057 and ~0.025) | Mask classes and how much it widens them | Back-end defaults; I did not tune them | Larger kernels remove more around clouds but lose more clear pixels. **[describe_process; thresholds from the community example]** |
| openEO | `reducer="median"` | Temporal composite | Robust | Mean is pulled by outliers; max picks the greenest value |
| openEO | `reducer="count"` | Number of clear observations | Quality layer | n/a |
| openEO | `reducer="max"` over `t` for WorldCover | Collapses a single-date time axis | Only one date, so any reducer gives the same | n/a |
| openEO | `out_format="GTiff"` | Output format | Opens everywhere | Other formats (NetCDF) possible |
| Code | NDVI formula | (NIR − Red)/(NIR + Red) | The definition | n/a |
| Code | Output pixel 10 m, EPSG:32633 | Native resolution, auto UTM 33N | Back-end default for this area | Change by `resample_spatial`; I did not use it |
| Code | `hash` length 8 hex | Short code in file name | Short but practically unique per run | n/a |
| Code | `min_share=0.95` in `assert_raster_covers` | Raster must cover 95% of the polygon | Allows small edge differences | Higher is stricter |
| Code | `[-1.0001, 1.0001]` in `sanity_check_ndvi` | NDVI plausibility bound | Tiny tolerance for floating point | n/a |
| Code | `min_pixels=100` in `summarise_by_class` | Smallest class that gets statistics | Avoids statistics from a handful of pixels | Lower shows tiny classes, noisier |
| Code | `pixel_area_m2=100` | 10 m × 10 m | Sentinel-2 pixel; the notebook passes the true value from the raster | Wrong area if the grid changes |
| Code | percentiles 10 and 90 | Spread per class | Show typical range without extremes | Wider (5/95) shows more extremes |
| Code | `threshold=0.1` in `ndvi_change` | Pixel counts as "gain" or "loss" beyond ±0.1 | Larger than typical noise, small enough to matter | Lower catches more noise, higher fewer pixels |
| Code | `tol=1e-3` in `bbox_matches` | Degrees tolerance for "same area" | About 100 m | n/a |
| Plot | `vmin=-0.2`, `vmax=0.9` | NDVI colour limits | Water and dense forest at the ends | Other limits change only appearance |
| Plot | `bins=120`, `range=(-0.3, 1.0)` | Histogram | Fine resolution, includes water | Cosmetic |
| Plot | `dpi=150` | Saved figure resolution | Sharp enough for the README | Cosmetic |
| Change map | `vmin=-0.3`, `vmax=0.3` | Colour limits for ΔNDVI | Symmetric around 0 | Cosmetic |
| Data | WorldCover 2021, 11 classes | Land-cover map | Latest 10 m global product at the time | A different year shows other classes |

Your own results to remember: **valid pixels 28.49 million; 2,849 km²; median NDVI 0.82; mean 0.74; min −0.45; max 0.947; observations 17 to 48, median 33; forest 59% at 0.88; 2025 minus 2022 mean +0.005; 7.9% of pixels gained more than 0.1; 9.6% lost more than 0.1.**

---

## 7. Twenty interview questions

Answers are deliberately short and honest. Adapt the wording to your own voice.

### Easy

**1. What does the project do?**
It builds a 10 m map of the median NDVI over the 2025 growing season for north-western Croatia, using Sentinel-2 data processed on openEO, then looks at how NDVI differs by land cover and compared with 2022.

**2. What is NDVI?**
(NIR − red)/(NIR + red). Healthy plants absorb red and reflect near-infrared, so the index is high (about 0.8 to 0.9) for dense vegetation, near zero for bare soil and negative for water.

**3. Why median?**
It represents the typical clear value and is robust to a few leftover cloud or shadow pixels. A mean is pulled down by them; a maximum picks the single greenest observation, which may be an artefact.

**4. Why Sentinel-2 and not Landsat?**
Sentinel-2 has 10 m pixels and a revisit of about five days, Landsat has 30 m and 8 to 16 days. For field and forest patterns in a 2025 map that gives a sharper image and more clear observations. Landsat would be better for a very long history (back to the 1980s).

**5. Why L2A and not L1C?**
L2A is surface reflectance with atmospheric correction and a classification layer, so values compare better across dates and places. L1C is top-of-atmosphere and still affected by haze.

**6. What is openEO and why use it?**
A standard API for processing Earth-observation data on the server. I describe the computation in Python, the CDSE back-end runs it next to the data and returns only the result. That avoids downloading hundreds of scenes.

**7. Why a batch job rather than a direct download?**
For a 2,850 km² area and six months the job is large. A batch job runs in the background and returns a file; a synchronous request is meant for small tests and has time limits.

### Medium

**8. How do you remove clouds?**
With the Scene Classification Layer through `to_scl_dilation_mask`: it flags cloud, cloud shadow, cirrus, snow and no-data pixels and widens the flagged areas to catch hazy edges. I also drop scenes with more than 80% cloud first.

**9. How do you know clouds are fully removed?**
I don't. The mask is good but not perfect: thin or small clouds and some shadows can survive. The median reduces their effect, and the sanity checks, the histogram and the observation-count layer show where problems could be. To really know I would compare against a reference, for example visual inspection of RGB images on specific dates.

**10. What is the offset in Sentinel-2 L2A data and does it matter here?**
Since processing baseline 04.00 in January 2022, raw L2A integers include a +1000 offset. The CDSE collection metadata lists offset 0 for B04 and B08, meaning the back-end has already removed it, so I don't correct it. NDVI from raw tile values would need the correction first. It does not limit which years I can compare.

**11. Why April to September instead of the full year?**
A winter median mixes snow, bare soil, leafless trees and clouds with the growing season. A growing-season median compares comparable conditions. The cost is that I no longer describe the whole year.

**12. What does the observation-count layer tell you?**
How many clear observations each pixel's median is based on. For my area the median is 33 and the minimum 17, so the composite is well supported everywhere. A value under about 5 would make me distrust it.

**13. Why did you clip to the polygon if you already used a bounding box?**
`load_collection` only takes a rectangle. `mask_polygon` removes everything outside the real polygon. For my near-rectangular area it changes very little, but it makes the code correct for irregular areas.

**14. What does the 2025 versus 2022 comparison show?**
Almost no change: mean +0.005, forest +0.016, cropland −0.037. That is not evidence against a drought effect, because a six-month median changes little when only one or two summer months are dry. The cropland decrease is concentrated in the east and north-east, which has fewer usable dates; my data cannot separate crop rotation, harvest dates, weather and observation count.

### Hard

**15. How would you validate this map?**
Compare with independent data: field or forest inventory points, high-resolution aerial or drone imagery, other vegetation products such as the Copernicus HRVPP, or a second sensor like Landsat. Check consistency over time at fixed sample points. Inside my project I only check plausibility (range, land-cover ordering), not accuracy.

**16. What are the main sources of error?**
Residual clouds and shadows, terrain shadows in hills (class 2 is not masked), mixed pixels, NDVI saturation over dense canopy, the 20 m SCL resampled to 10 m, and a median that hides seasonal timing.

**17. What would you change to study drought or deforestation?**
For drought: use anomalies against a multi-year baseline of the same months, add a moisture-sensitive index such as NDMI or NDWI and climate data (rainfall, soil moisture), and separate forest from cropland. For deforestation: build a time series, detect abrupt breaks per pixel (for example with breakpoint methods) and confirm with higher-resolution imagery; use a forest mask and a minimum area.

**18. How would you build a monthly time series instead of one composite?**
Use `aggregate_temporal_period` with a monthly period and the median reducer inside the same process graph, then export a multi-band GeoTIFF or NetCDF. That shows crop phenology that the single median hides.

**19. What are the limits of NDVI?**
It saturates at high leaf area, depends on soil background where vegetation is sparse, is affected by atmosphere and illumination, and says nothing about plant species or health on its own.

### The honest one

**20. How much of this did you write yourself?**
Suggested honest answer: "I wrote the first notebook, the analysis backbone of loading Sentinel-2, masking clouds and computing the median NDVI, with help, and I did not write every line myself. The restructuring into a module, the tests, the additional analysis and the documentation were done with Claude, an AI assistant. I ran every job myself in Colab, I checked the results, and I can explain each step and its limits." Keep it truthful and then show you can explain the details.

---

## 8. Five hands-on exercises

### Exercise 1: NDVI by hand for one pixel
Take these (surface) reflectances: red = 0.04, NIR = 0.40.
1. Compute NDVI = (0.40 − 0.04)/(0.40 + 0.04).
2. **Expected: 0.36 / 0.44 = 0.818.**
3. Redo it with stored integers red = 400, NIR = 4000: the same **0.818** (the scale cancels).
4. Now pretend these were raw tile values with the +1000 offset: red 1400, NIR 5000. The naive result is (5000 − 1400)/(5000 + 1400) = **0.56**, wrong. The correct result after subtracting 1000 is 0.818 again.
5. Water example: red 0.03, NIR 0.02 gives **−0.2**; bare soil red 0.25, NIR 0.30 gives **0.09**.

### Exercise 2: June–August median, predict first
1. Before you run anything, write down your prediction: Will the forest median go up or down? Cropland? How many clear observations?
2. Change `MAIN` to `start="2025-06-01", end="2025-09-01", label="jja2025"` (a new label gives new file names, so nothing is reused) and run the notebook.
3. **Expected (a prediction I did not test):** forest changes little (still around 0.88 to 0.90); cropland changes more and the spread differs, since many crops are harvested in July and maize peaks in July–August; the number of clear observations per pixel falls to roughly half of 33 because the window is three months instead of six. Compare with your prediction and explain any mismatch.

### Exercise 3: Count clear observations per pixel
1. After the jobs, open `valid_count_gs2025_<hash>.tif` in QGIS (or look at the second map in the notebook).
2. Use the *Identify* tool on a pixel in the west and one in the east of the seam near easting 610 km, and read the values.
3. **Expected for the Croatia example:** values between 17 and about 48, median 33, more in the west than in the east of the seam. In Python: `np.median(counts)` and `(counts < 5).mean()` (already printed in section 8: 0.0%).

### Exercise 4: Forest and cropland NDVI in QGIS
1. Load `ndvi_median_gs2025.tif`. Style it as in 3.11.
2. Load WorldCover or just use a basemap with imagery; pick a clearly forested hill and a large field.
3. With *Identify*, read the NDVI at five forest points and five cropland points.
4. **Expected:** forest around 0.85 to 0.90, narrow spread; cropland lower and much more varied (about 0.3 to 0.7). Optionally run *Raster layer statistics* or *Zonal statistics* with a polygon around each.

### Exercise 5: Find residual cloud or shadow bias
1. In QGIS look at the NDVI map with a high-contrast ramp and zoom into the hills (Ivanščica, Kalnik) and along river valleys.
2. Look for streaks or patches of unusually low NDVI inside a forest, or a sharp light/dark pattern that follows slope direction (shadow) or has a cloud-like shape.
3. Compare with the count map at the same place and with a Sentinel-2 true-colour image from the Copernicus Browser (browser.dataspace.copernicus.eu).
4. **Expected:** you can usually find a few small patches or slope-aligned areas (class 2 shadows are not masked) where NDVI is lower than neighbours of the same land cover. Write down one location and explain the likely cause. If you find nothing, that is a result too; say so.

---

## 9. Glossary

* **AOI (area of interest):** the polygon you study.
* **Atmospheric correction:** removing the effect of air (haze, scattering) from satellite measurements to estimate surface reflectance.
* **Bands:** separate wavelength channels recorded by the satellite (B04 red, B08 NIR, etc.).
* **Back-end:** the server that runs your openEO process graph.
* **Batch job:** a background job on the back-end that stores its result for download.
* **BOA (bottom-of-atmosphere):** reflectance at the surface, the L2A level.
* **Bounding box (bbox):** the smallest rectangle that contains a shape.
* **Cirrus:** high, thin ice-crystal clouds that veil the image.
* **CDSE (Copernicus Data Space Ecosystem):** the EU platform that offers Copernicus data and processing, including the openEO back-end.
* **Cloud shadow:** the dark area a cloud casts on the ground.
* **CRS (coordinate reference system):** how coordinates map to the Earth, for example EPSG:4326 (latitude/longitude) or EPSG:32633 (UTM 33N, metres).
* **Dilation:** widening a mask by a margin so edge pixels are removed too.
* **DN (digital number):** the integer stored in the file before scaling.
* **Datacube:** a multi-dimensional array (bands, time, y, x) openEO works on.
* **Device-code flow:** login where you open a web page and type a code shown by the program.
* **EPSG code:** a number that identifies a CRS.
* **Float32:** a 32-bit decimal number, the data type of the output.
* **GeoJSON:** a text format for geographic shapes, in latitude/longitude by default.
* **GeoTIFF:** a raster image file that stores its coordinates and CRS.
* **Gaussian kernel:** a smoothing window with a bell-shaped weighting.
* **HRVPP:** Copernicus High Resolution Vegetation Phenology and Productivity, a product usable for comparison.
* **L1C / L2A:** Sentinel-2 processing levels; top-of-atmosphere reflectance and surface reflectance with classification.
* **Lazy evaluation:** recording steps now and running them later.
* **Median:** the middle value of a sorted list.
* **Mixed pixel:** a pixel that covers more than one surface type.
* **NDVI:** Normalised Difference Vegetation Index, (NIR − Red)/(NIR + Red).
* **NIR (near-infrared):** light just beyond visible red, strongly reflected by leaves.
* **No-data:** a pixel with no valid value.
* **Nearest neighbour:** resampling that copies the closest value, used for classes.
* **OIDC (OpenID Connect):** the standard login mechanism used here.
* **openEO:** the open API standard for processing Earth-observation data.
* **Orbit overlap:** areas covered by two adjacent satellite swaths, which get more observations.
* **Phenology:** the timing of plant growth stages through the year.
* **Pixel:** one cell of a raster; here 10 m × 10 m.
* **Process graph:** the JSON description of the computation that openEO sends to the back-end.
* **Processing baseline:** a version number of the Sentinel-2 processing; baseline 04.00 introduced the +1000 offset in January 2022.
* **Quota / credits:** the free allowance of processing on CDSE.
* **Raster:** a grid of values.
* **Reducer:** a function that collapses many values into one (median, count, max).
* **Reflectance:** the share of incoming light a surface reflects.
* **Resampling:** computing values on a different pixel grid (nearest neighbour, bilinear).
* **Saturation (of NDVI):** the flattening of the index at high leaf density.
* **SCL (Scene Classification Layer):** the per-pixel class map from Sen2Cor.
* **Sen2Cor:** ESA's processor that creates L2A from L1C.
* **Sentinel-2:** the pair (or more) of ESA satellites with a 13-band imager, 10 to 60 m pixels, revisit about five days.
* **Spatial extent / temporal extent:** the area and time range to load.
* **Surface reflectance:** reflectance after atmospheric correction.
* **Synchronous request:** a processing request that waits for the answer on the open connection.
* **Temporal composite:** one image summarising many dates.
* **Token:** a temporary key proving you logged in.
* **Top-of-atmosphere (TOA):** reflectance measured at the satellite, before atmospheric correction.
* **UTM:** Universal Transverse Mercator, a metric map projection by zone.
* **WGS84:** the global latitude/longitude reference system.
* **WorldCover:** ESA's 10 m global land-cover map (2021 version used here).

---

## 10. What could not be verified, and how to check it

I wrote this guide from the code, your real run and public documentation. In December 2026 the public openEO process and collection metadata and the CDSE STAC catalogue settled the mask defaults, the offset, the SCL alignment and the orbit seam (sections 3.5, 3.6 and 5). These points remain open:

| Open point | How you can check it |
|------------|----------------------|
| Thresholds of `to_scl_dilation_mask` (not listed by `describe_process`) | The openEO community example for this process, or ask CDSE support |
| The no-data value in the exported GeoTIFF | QGIS: *Layer Properties → Information*; or `rasterio.open(path).nodata` |
| Synchronous time limit and current credit prices | The current CDSE openEO and quota pages |
| Whether the count can include two acquisitions of the same day | Download a small area as a multi-date result and inspect its dates, or compare with the acquisition dates in the Copernicus Browser |
| Exact introduction date of processing baseline 04.00 (25 January 2022) | ESA Sentinel-2 processing baseline documentation |

If an interviewer asks about one of these, say what you know, say you did not verify the rest, and say how you would check. That is a good answer.
