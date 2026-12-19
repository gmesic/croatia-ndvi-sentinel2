"""Median NDVI compositing with Sentinel-2 L2A on openEO, plus local analysis helpers.

The module has two halves:

* **openEO process graph builders** (``build_*``): these only describe the
  computation. Nothing runs until a batch job is started, and all the heavy
  lifting (reading scenes, masking, compositing) happens on the Copernicus
  Data Space Ecosystem back-end.
* **Local analysis helpers** (``read_*``, ``summarise_*``, ``plot_*``): these work
  on the downloaded GeoTIFFs with rasterio and numpy and have no openEO
  dependency, so they can be unit tested offline.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import asdict, dataclass, is_dataclass
from pathlib import Path

import numpy as np

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

BACKEND_URL = "openeo.dataspace.copernicus.eu"
S2_COLLECTION = "SENTINEL2_L2A"
WORLDCOVER_COLLECTION = "ESA_WORLDCOVER_10M_2021_V2"

#: ESA WorldCover v200 class codes and names.
WORLDCOVER_CLASSES: dict[int, str] = {
    10: "Tree cover",
    20: "Shrubland",
    30: "Grassland",
    40: "Cropland",
    50: "Built-up",
    60: "Bare / sparse vegetation",
    70: "Snow and ice",
    80: "Permanent water",
    90: "Herbaceous wetland",
    95: "Mangroves",
    100: "Moss and lichen",
}


@dataclass(frozen=True)
class CompositeConfig:
    """Parameters of one median NDVI composite."""

    start: str  # inclusive, ISO date
    end: str  # exclusive, ISO date (openEO convention)
    max_cloud_cover: int = 80  # scene-level pre-filter, in percent
    label: str = "composite"


# ---------------------------------------------------------------------------
# Area of interest
# ---------------------------------------------------------------------------


def load_aoi(path: str | Path) -> dict:
    """Return the geometry of a single-feature GeoJSON file as a GeoJSON dict.

    The file must be in WGS84 (EPSG:4326 / CRS84), which is what openEO expects
    for ``mask_polygon`` and what QGIS writes for GeoJSON by default.
    """
    with open(path, encoding="utf-8") as f:
        gj = json.load(f)
    if gj.get("type") == "FeatureCollection":
        features = gj.get("features") or []
        if len(features) != 1:
            raise ValueError(f"{path} must contain exactly one feature, found {len(features)}")
        return features[0]["geometry"]
    if gj.get("type") == "Feature":
        return gj["geometry"]
    return gj  # bare geometry


def bbox_extent(geometry: dict) -> dict:
    """openEO ``spatial_extent`` dict for the bounding box of a GeoJSON geometry."""
    from shapely.geometry import shape

    west, south, east, north = shape(geometry).bounds
    return {"west": west, "south": south, "east": east, "north": north, "crs": "EPSG:4326"}


# ---------------------------------------------------------------------------
# openEO process graph builders
# ---------------------------------------------------------------------------


def connect(url: str = BACKEND_URL):
    """Connect and authenticate to openEO (OIDC device flow on first use)."""
    import openeo

    return openeo.connect(url).authenticate_oidc()


def build_masked_ndvi(connection, geometry: dict, cfg: CompositeConfig):
    """Cloud-masked NDVI time series (dimensions t, y, x), clipped to ``geometry``.

    Steps:
    1. Load Sentinel-2 L2A red (B04) and NIR (B08) at 10 m for the AOI bbox,
       skipping scenes above ``cfg.max_cloud_cover`` percent cloud.
    2. Load the Scene Classification Layer (SCL) separately and turn it into a
       mask with ``to_scl_dilation_mask``. This marks cloud, cloud shadow and
       cirrus, and dilates them so that the hazy edges around clouds are
       removed too. A plain SCL class filter leaves those edges in.
    3. Apply the mask, compute NDVI = (NIR - Red) / (NIR + Red).
    4. Clip to the AOI polygon, not just its bounding box.
    """
    extent = bbox_extent(geometry)
    temporal = [cfg.start, cfg.end]

    s2 = connection.load_collection(
        S2_COLLECTION,
        spatial_extent=extent,
        temporal_extent=temporal,
        bands=["B04", "B08"],
        max_cloud_cover=cfg.max_cloud_cover,
    )
    scl = connection.load_collection(
        S2_COLLECTION,
        spatial_extent=extent,
        temporal_extent=temporal,
        bands=["SCL"],
        max_cloud_cover=cfg.max_cloud_cover,
    )
    cloud_mask = scl.process("to_scl_dilation_mask", data=scl)

    s2_masked = s2.mask(cloud_mask)
    red = s2_masked.band("B04")
    nir = s2_masked.band("B08")
    ndvi = (nir - red) / (nir + red)
    return ndvi.mask_polygon(geometry)


def build_median_ndvi(ndvi_series):
    """Per-pixel temporal median of an NDVI time series.

    The median is robust to the residual clouds and shadows that slip through
    the mask, which would drag a mean down.
    """
    return ndvi_series.reduce_dimension(dimension="t", reducer="median")


def build_valid_count(ndvi_series):
    """Number of cloud-free observations per pixel (a quality layer for the median)."""
    return ndvi_series.reduce_dimension(dimension="t", reducer="count")


def build_worldcover(connection, geometry: dict):
    """ESA WorldCover 2021 land cover for the AOI, as a single 2-D layer."""
    wc = connection.load_collection(
        WORLDCOVER_COLLECTION,
        spatial_extent=bbox_extent(geometry),
        bands=["MAP"],
    )
    return wc.reduce_dimension(dimension="t", reducer="max").mask_polygon(geometry)


def output_name(stem: str, geometry: dict, *parts) -> str:
    """File name for a job result, tied to what was computed.

    The name carries a short hash of the study-area geometry and of every extra
    ``part`` (a ``CompositeConfig`` or any JSON-serialisable value). Changing the
    area, the dates or the cloud filter therefore gives a new name, so ``run_job``
    never reuses the results of a different run.
    """
    payload = {
        "geometry": geometry,
        "parts": [asdict(p) if is_dataclass(p) else p for p in parts],
    }
    digest = hashlib.sha1(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:8]
    return f"{stem}_{digest}.tif"


def run_job(cube, out_dir: str | Path, title: str, filename: str) -> Path:
    """Run ``cube`` as a batch job, download the GeoTIFF and return its path.

    Re-running is cheap: if the file already exists the job is skipped. Build
    ``filename`` with :func:`output_name` so that a changed area or period is
    never mistaken for a finished job.
    """
    out_dir = Path(out_dir)
    target = out_dir / filename
    if target.exists():
        print(f"{target} exists, skipping job '{title}'")
        return target

    job = cube.create_job(out_format="GTiff", title=title)
    job.start_and_wait()
    job_dir = out_dir / f"_job_{job.job_id}"
    job.get_results().download_files(job_dir)

    tifs = sorted(job_dir.glob("*.tif"))
    if len(tifs) != 1:
        raise RuntimeError(f"Expected one GeoTIFF from job {job.job_id}, got {tifs}")
    out_dir.mkdir(parents=True, exist_ok=True)
    tifs[0].rename(target)
    return target


def export_geotiff(src: str | Path, out_dir: str | Path, label: str) -> Path:
    """Copy a downloaded median NDVI GeoTIFF to a stable, readable file name.

    Job results carry a code for the area and dates in their names so that
    different runs never overwrite each other. The copy, ``ndvi_median_<label>.tif``,
    is the file to hand to QGIS or ArcGIS, or to share. It is overwritten by the
    next run with the same label.
    """
    src = Path(src)
    if not src.exists():
        raise FileNotFoundError(src)
    dest = Path(out_dir) / f"ndvi_median_{label}.tif"
    shutil.copyfile(src, dest)
    return dest


# ---------------------------------------------------------------------------
# Local analysis (no openEO needed)
# ---------------------------------------------------------------------------


def read_raster(path: str | Path, max_size: int | None = None):
    """Read band 1 of a GeoTIFF as a float array with NaN for no-data.

    ``max_size`` downsamples on read (decimated read) so that a large
    composite can be plotted without loading every pixel.
    Returns ``(array, profile)``.
    """
    import rasterio

    with rasterio.open(path) as src:
        if max_size and max(src.height, src.width) > max_size:
            scale = max_size / max(src.height, src.width)
            shape = (max(1, int(src.height * scale)), max(1, int(src.width * scale)))
            arr = src.read(1, out_shape=shape, masked=True)
        else:
            arr = src.read(1, masked=True)
        profile = src.profile
    return arr.astype("float32").filled(np.nan), profile


def align_to(src_path: str | Path, ref_path: str | Path) -> np.ndarray:
    """Reproject a categorical raster onto the grid of ``ref_path`` (nearest neighbour).

    Used to put WorldCover on exactly the same pixels as the NDVI composite,
    whatever CRS or grid the back-end returned for each.
    """
    import rasterio
    from rasterio.warp import Resampling, reproject

    with rasterio.open(ref_path) as ref, rasterio.open(src_path) as src:
        out = np.zeros((ref.height, ref.width), dtype=src.dtypes[0])
        reproject(
            source=rasterio.band(src, 1),
            destination=out,
            src_transform=src.transform,
            src_crs=src.crs,
            dst_transform=ref.transform,
            dst_crs=ref.crs,
            resampling=Resampling.nearest,
            src_nodata=src.nodata,
            dst_nodata=0,
        )
    return out


def pixel_area_m2(profile: dict) -> float:
    """Area of one pixel in m², from a rasterio profile in a projected CRS."""
    crs = profile.get("crs")
    if crs is None or crs.is_geographic:
        raise ValueError(f"pixel area needs a projected CRS, got {crs}")
    t = profile["transform"]
    return abs(t.a * t.e)


def assert_same_grid(*paths: str | Path) -> None:
    """Raise a clear error unless all rasters share shape, CRS and transform."""
    import rasterio

    grids = []
    for p in paths:
        with rasterio.open(p) as src:
            grids.append((src.height, src.width, src.crs, src.transform))
    for p, g in zip(paths[1:], grids[1:]):
        if g != grids[0]:
            raise ValueError(
                f"{Path(p).name} is not on the same grid as {Path(paths[0]).name}: {g} vs {grids[0]}"
            )


def sanity_check_ndvi(ndvi: np.ndarray) -> dict:
    """Basic plausibility checks; raises if the composite is clearly wrong.

    ``valid_fraction_of_raster`` is relative to the whole raster rectangle. That
    rectangle is larger than the study-area polygon (the polygon is slightly
    rotated in UTM), so the share is below 1 even if every pixel inside the
    polygon is valid.
    """
    valid = ndvi[np.isfinite(ndvi)]
    if valid.size == 0:
        raise ValueError("NDVI raster has no valid pixels")
    report = {
        "valid_pixels": int(valid.size),
        "valid_fraction_of_raster": float(valid.size / ndvi.size),
        "min": float(valid.min()),
        "max": float(valid.max()),
        "mean": float(valid.mean()),
        "median": float(np.median(valid)),
    }
    if report["min"] < -1.0001 or report["max"] > 1.0001:
        raise ValueError(f"NDVI outside [-1, 1]: {report}")
    return report


def summarise_by_class(
    ndvi: np.ndarray,
    classes: np.ndarray,
    names: dict[int, str] = WORLDCOVER_CLASSES,
    min_pixels: int = 100,
    pixel_area_m2: float = 100.0,
) -> list[dict]:
    """NDVI statistics per land-cover class, largest class first.

    ``pixel_area_m2`` defaults to 10 m x 10 m Sentinel-2 pixels.
    Classes with fewer than ``min_pixels`` valid pixels are dropped.
    """
    if ndvi.shape != classes.shape:
        raise ValueError(f"shape mismatch: ndvi {ndvi.shape} vs classes {classes.shape}")
    rows = []
    finite = np.isfinite(ndvi)
    for code in np.unique(classes):
        if code == 0:
            continue
        sel = finite & (classes == code)
        n = int(sel.sum())
        if n < min_pixels:
            continue
        v = ndvi[sel]
        rows.append(
            {
                "code": int(code),
                "class": names.get(int(code), f"class {code}"),
                "pixels": n,
                "area_km2": n * pixel_area_m2 / 1e6,
                "ndvi_mean": float(v.mean()),
                "ndvi_median": float(np.median(v)),
                "ndvi_p10": float(np.percentile(v, 10)),
                "ndvi_p90": float(np.percentile(v, 90)),
            }
        )
    if not rows:
        raise ValueError("no class has enough valid pixels; do the rasters overlap?")
    return sorted(rows, key=lambda r: r["pixels"], reverse=True)


def ndvi_change(new: np.ndarray, old: np.ndarray, threshold: float = 0.1) -> dict:
    """Difference map ``new - old`` and the share of pixels that gained or lost NDVI."""
    if new.shape != old.shape:
        raise ValueError(f"shape mismatch: {new.shape} vs {old.shape}")
    diff = new - old
    valid = np.isfinite(diff)
    n = int(valid.sum())
    if n == 0:
        raise ValueError("no overlapping valid pixels")
    return {
        "diff": diff,
        "valid_pixels": n,
        "mean_change": float(np.nanmean(diff)),
        "share_gain": float((diff[valid] > threshold).sum() / n),
        "share_loss": float((diff[valid] < -threshold).sum() / n),
    }


# ---------------------------------------------------------------------------
# Plotting
# ---------------------------------------------------------------------------


def aoi_rings(geometry: dict, crs) -> list[tuple[np.ndarray, np.ndarray]]:
    """Outer rings of a WGS84 GeoJSON polygon, projected to ``crs`` (metres)."""
    from pyproj import Transformer
    from shapely.geometry import shape

    to_raster = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    geom = shape(geometry)
    rings = []
    for poly in getattr(geom, "geoms", [geom]):
        xs, ys = poly.exterior.xy
        x, y = to_raster.transform(list(xs), list(ys))
        rings.append((np.asarray(x), np.asarray(y)))
    return rings


def assert_raster_covers(path: str | Path, geometry: dict, min_share: float = 0.95) -> None:
    """Raise unless the raster covers (almost all of) the study area.

    Catches the case where the raster on disk belongs to another area, for
    example when the GeoJSON was swapped but earlier notebook cells were not re-run.
    """
    import rasterio
    from shapely.geometry import Polygon, box

    with rasterio.open(path) as src:
        frame, crs = box(*src.bounds), src.crs
    rings = aoi_rings(geometry, crs)
    area = sum(Polygon(zip(x, y)).area for x, y in rings)
    inside = sum(Polygon(zip(x, y)).intersection(frame).area for x, y in rings)
    share = inside / area if area else 0.0
    if share < min_share:
        raise ValueError(
            f"{Path(path).name} covers only {share:.0%} of your study area. The raster belongs to a "
            "different area. Re-run the notebook from section 3 (Study area) so that all steps use "
            "the same GeoJSON."
        )


def bbox_matches(geometry: dict, reference: dict, tol: float = 1e-3) -> bool:
    """True if the bounding box of ``geometry`` equals ``reference`` (an openEO extent dict)."""
    got = bbox_extent(geometry)
    return all(abs(got[k] - reference[k]) <= tol for k in ("west", "south", "east", "north"))


def plot_map(data, title, extent, crs=None, cmap="viridis", vmin=None, vmax=None,
             cbar_label="", ax=None, outline=None):
    """Raster map with kilometre axes.

    ``extent`` is (left, right, bottom, top) in metres, as from :func:`raster_extent`.
    Both axes are shown in km without matplotlib's "1e6" offset, and the CRS is
    named in the labels so the numbers can be read as map coordinates. The axes
    follow the raster, so any study area is shown with its own coordinates.
    ``outline`` (a WGS84 GeoJSON geometry, needs ``crs``) is drawn on top as a thin line.
    """
    import matplotlib.pyplot as plt

    if ax is None:
        _, ax = plt.subplots(figsize=(12, 4.5))
    km = tuple(v / 1000 for v in extent)
    im = ax.imshow(data, cmap=cmap, vmin=vmin, vmax=vmax, extent=km, interpolation="nearest")
    where = f", {crs.to_string()}" if crs is not None else ""
    ax.set_xlabel(f"Easting (km{where})")
    ax.set_ylabel(f"Northing (km{where})")
    ax.ticklabel_format(useOffset=False, style="plain")
    ax.set_title(title)
    if outline is not None and crs is not None:
        for x, y in aoi_rings(outline, crs):
            ax.plot(x / 1000, y / 1000, color="black", linewidth=0.8)
        ax.set_xlim(km[0], km[1])
        ax.set_ylim(km[2], km[3])
    plt.colorbar(im, ax=ax, label=cbar_label, shrink=0.8)
    return ax


def plot_ndvi_map(ndvi: np.ndarray, title: str, extent, crs=None, ax=None, outline=None):
    """NDVI map with a fixed -0.2..0.9 colour range, so composites are comparable."""
    return plot_map(ndvi, title, extent, crs, cmap="RdYlGn", vmin=-0.2, vmax=0.9,
                    cbar_label="NDVI", ax=ax, outline=outline)


def plot_histogram(ndvi: np.ndarray, title: str, ax=None, label: str | None = None):
    """Distribution of valid NDVI values."""
    import matplotlib.pyplot as plt

    if ax is None:
        _, ax = plt.subplots(figsize=(7, 4))
    v = ndvi[np.isfinite(ndvi)]
    ax.hist(v, bins=120, range=(-0.3, 1.0), histtype="step", linewidth=1.5, label=label)
    ax.set_xlabel("NDVI")
    ax.set_ylabel("Pixel count")
    ax.set_title(title)
    return ax


def raster_extent(profile: dict) -> tuple[float, float, float, float]:
    """matplotlib ``extent`` (left, right, bottom, top) of a raster, valid for decimated reads too."""
    t = profile["transform"]
    left, top = t.c, t.f
    right = left + t.a * profile["width"]
    bottom = top + t.e * profile["height"]
    return (left, right, bottom, top)
