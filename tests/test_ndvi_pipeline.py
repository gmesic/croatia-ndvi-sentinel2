"""Offline tests for the AOI helpers and the local analysis functions.

The openEO graph builders are covered by building their process graphs against
a mocked back-end, so no account or network access is needed.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import ndvi_pipeline as P  # noqa: E402

AOI = ROOT / "data" / "study_area.geojson"


# --- AOI ---------------------------------------------------------------------


def test_load_aoi_and_bbox():
    geom = P.load_aoi(AOI)
    assert geom["type"] in {"Polygon", "MultiPolygon"}
    ext = P.bbox_extent(geom)
    assert ext["crs"] == "EPSG:4326"
    assert 15 < ext["west"] < ext["east"] < 18
    assert 45 < ext["south"] < ext["north"] < 47


def test_load_aoi_accepts_bare_geometry(tmp_path):
    g = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}
    p = tmp_path / "g.geojson"
    p.write_text(json.dumps(g))
    assert P.load_aoi(p) == g


def test_load_aoi_rejects_empty(tmp_path):
    p = tmp_path / "e.geojson"
    p.write_text(json.dumps({"type": "FeatureCollection", "features": []}))
    with pytest.raises(ValueError):
        P.load_aoi(p)


def test_load_aoi_rejects_several_features(tmp_path):
    g = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}
    f = {"type": "Feature", "properties": {}, "geometry": g}
    p = tmp_path / "two.geojson"
    p.write_text(json.dumps({"type": "FeatureCollection", "features": [f, f]}))
    with pytest.raises(ValueError, match="exactly one feature"):
        P.load_aoi(p)


# --- analysis ----------------------------------------------------------------


def test_sanity_check_ndvi():
    a = np.array([[0.1, 0.5], [np.nan, 0.9]], dtype="float32")
    r = P.sanity_check_ndvi(a)
    assert r["valid_pixels"] == 3
    assert r["valid_fraction_of_raster"] == pytest.approx(0.75)
    assert r["max"] == pytest.approx(0.9)


def test_sanity_check_rejects_out_of_range():
    with pytest.raises(ValueError):
        P.sanity_check_ndvi(np.array([0.2, 1.5]))
    with pytest.raises(ValueError):
        P.sanity_check_ndvi(np.array([np.nan, np.nan]))


def test_summarise_by_class():
    ndvi = np.array([[0.8, 0.8, 0.2, np.nan], [0.8, 0.8, 0.2, 0.2]])
    classes = np.array([[10, 10, 40, 40], [10, 10, 40, 0]])
    rows = P.summarise_by_class(ndvi, classes, min_pixels=1)
    by = {r["class"]: r for r in rows}
    assert set(by) == {"Tree cover", "Cropland"}
    assert by["Tree cover"]["pixels"] == 4
    assert by["Cropland"]["pixels"] == 2  # NaN and class 0 are excluded
    assert by["Tree cover"]["ndvi_median"] == pytest.approx(0.8)
    assert by["Tree cover"]["area_km2"] == pytest.approx(4 * 100 / 1e6)
    assert rows[0]["class"] == "Tree cover"  # largest first


def test_summarise_by_class_shape_mismatch():
    with pytest.raises(ValueError):
        P.summarise_by_class(np.zeros((2, 2)), np.zeros((3, 2)))


def test_ndvi_change():
    new = np.array([0.8, 0.5, 0.3, np.nan])
    old = np.array([0.5, 0.5, 0.6, 0.4])
    c = P.ndvi_change(new, old, threshold=0.1)
    assert c["valid_pixels"] == 3
    assert c["share_gain"] == pytest.approx(1 / 3)
    assert c["share_loss"] == pytest.approx(1 / 3)
    assert c["mean_change"] == pytest.approx(0.0)


# --- raster I/O --------------------------------------------------------------


def _write(path, arr, crs, transform, nodata):
    with rasterio.open(
        path, "w", driver="GTiff", height=arr.shape[0], width=arr.shape[1], count=1,
        dtype=arr.dtype, crs=crs, transform=transform, nodata=nodata,
    ) as dst:
        dst.write(arr, 1)


def test_read_raster_nodata_and_decimation(tmp_path):
    arr = np.full((100, 200), 0.5, dtype="float32")
    arr[0, 0] = -9999
    p = tmp_path / "ndvi.tif"
    _write(p, arr, "EPSG:32633", from_origin(500000, 5100000, 10, 10), -9999)

    full, profile = P.read_raster(p)
    assert np.isnan(full[0, 0]) and full[1, 1] == pytest.approx(0.5)
    assert P.pixel_area_m2(profile) == pytest.approx(100)
    assert P.raster_extent(profile) == (500000, 502000, 5099000, 5100000)

    small, _ = P.read_raster(p, max_size=50)
    assert max(small.shape) == 50


def test_pixel_area_rejects_geographic(tmp_path):
    p = tmp_path / "geo.tif"
    _write(p, np.zeros((2, 2), "float32"), "EPSG:4326", from_origin(16, 46, 0.001, 0.001), None)
    _, profile = P.read_raster(p)
    with pytest.raises(ValueError):
        P.pixel_area_m2(profile)


def test_align_to_reprojects_classes(tmp_path):
    # Reference grid in UTM 33N, classes in WGS84 covering it: left half 10, right half 40.
    ref = tmp_path / "ref.tif"
    _write(ref, np.zeros((50, 100), "float32"), "EPSG:32633", from_origin(580000, 5100000, 10, 10), None)
    with rasterio.open(ref) as r:
        from rasterio.warp import transform_bounds
        w, s, e, n = transform_bounds(r.crs, "EPSG:4326", *r.bounds)
    mid = (w + e) / 2
    cls = np.zeros((40, 80), "uint8")
    cls[:, :40] = 10
    cls[:, 40:] = 40
    src = tmp_path / "wc.tif"
    _write(src, cls, "EPSG:4326", from_origin(w, n, (e - w) / 80, (n - s) / 40), 0)

    out = P.align_to(src, ref)
    assert out.shape == (50, 100)
    assert out[25, 5] == 10 and out[25, 95] == 40


# --- openEO graph (mocked back-end) ------------------------------------------


def test_process_graph_builds():
    requests_mock = pytest.importorskip("requests_mock")
    # openEO ships this test helper in a private module, so skip rather than fail if it moves.
    testing = pytest.importorskip("openeo.rest._testing")
    build_capabilities = testing.build_capabilities
    import openeo

    with requests_mock.Mocker() as m:
        m.get("https://oeo.test/", json=build_capabilities(api_version="1.2.0"))
        for cid, bands in [("SENTINEL2_L2A", ["B04", "B08", "SCL"]), ("ESA_WORLDCOVER_10M_2021_V2", ["MAP"])]:
            m.get(f"https://oeo.test/collections/{cid}", json={
                "id": cid,
                "cube:dimensions": {
                    "x": {"type": "spatial"}, "y": {"type": "spatial"}, "t": {"type": "temporal"},
                    "bands": {"type": "bands", "values": bands},
                },
            })
        con = openeo.connect("https://oeo.test")
        geom = P.load_aoi(AOI)
        series = P.build_masked_ndvi(con, geom, P.CompositeConfig("2025-04-01", "2025-10-01"))
        graph = P.build_median_ndvi(series).flat_graph()

    procs = {n["process_id"] for n in graph.values()}
    assert {"load_collection", "to_scl_dilation_mask", "mask", "mask_polygon", "reduce_dimension"} <= procs
    loads = [n["arguments"] for n in graph.values() if n["process_id"] == "load_collection"]
    assert sorted(tuple(a["bands"]) for a in loads) == [("B04", "B08"), ("SCL",)]
    assert all(a["temporal_extent"] == ["2025-04-01", "2025-10-01"] for a in loads)


# --- output naming and grid checks -------------------------------------------


def test_output_name_changes_with_area_and_period():
    geom = P.load_aoi(AOI)
    a = P.output_name("ndvi", geom, P.CompositeConfig("2025-04-01", "2025-10-01"))
    same = P.output_name("ndvi", geom, P.CompositeConfig("2025-04-01", "2025-10-01"))
    other_dates = P.output_name("ndvi", geom, P.CompositeConfig("2024-04-01", "2024-10-01"))
    other_area = P.output_name(
        "ndvi", {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]},
        P.CompositeConfig("2025-04-01", "2025-10-01"),
    )
    assert a == same and a.startswith("ndvi_") and a.endswith(".tif")
    assert len({a, other_dates, other_area}) == 3


def test_assert_same_grid(tmp_path):
    t = from_origin(500000, 5100000, 10, 10)
    a, b, c = tmp_path / "a.tif", tmp_path / "b.tif", tmp_path / "c.tif"
    _write(a, np.zeros((5, 5), "float32"), "EPSG:32633", t, None)
    _write(b, np.ones((5, 5), "float32"), "EPSG:32633", t, None)
    _write(c, np.zeros((5, 6), "float32"), "EPSG:32633", t, None)
    P.assert_same_grid(a, b)
    with pytest.raises(ValueError):
        P.assert_same_grid(a, c)


# --- plotting ----------------------------------------------------------------


def test_plot_map_uses_km_and_names_crs():
    import matplotlib

    matplotlib.use("Agg")
    from rasterio.crs import CRS

    ax = P.plot_map(
        np.random.default_rng(0).random((10, 20)), "t",
        extent=(558000, 654000, 5090000, 5121000), crs=CRS.from_epsg(32633),
    )
    assert "Easting (km, EPSG:32633)" == ax.get_xlabel()
    assert "Northing (km, EPSG:32633)" == ax.get_ylabel()
    left, right = ax.get_xlim()
    bottom, top = ax.get_ylim()
    assert (left, right) == (558.0, 654.0)
    assert (min(bottom, top), max(bottom, top)) == (5090.0, 5121.0)


# --- GeoTIFF export ------------------------------------------------------------


def test_export_geotiff_copies_to_stable_name(tmp_path):
    src = tmp_path / "ndvi_median_gs2025_ab12cd34.tif"
    _write(src, np.full((4, 4), 0.5, "float32"), "EPSG:32633", from_origin(500000, 5100000, 10, 10), np.nan)
    dest = P.export_geotiff(src, tmp_path, "gs2025")
    assert dest.name == "ndvi_median_gs2025.tif" and src.exists()
    arr, profile = P.read_raster(dest)
    assert arr.shape == (4, 4) and profile["crs"].to_epsg() == 32633


def test_export_geotiff_missing_source(tmp_path):
    with pytest.raises(FileNotFoundError):
        P.export_geotiff(tmp_path / "nope.tif", tmp_path, "x")


# --- any study area ------------------------------------------------------------


def _small_aoi():
    return {"type": "Polygon", "coordinates": [[[16.0, 46.0], [16.1, 46.0], [16.1, 46.1], [16.0, 46.1], [16.0, 46.0]]]}


def _raster_over(path, aoi, pad=0.0):
    from rasterio.crs import CRS
    from rasterio.warp import transform_bounds

    left, bottom, right, top = transform_bounds("EPSG:4326", "EPSG:32633", 16.0 - pad, 46.0 - pad, 16.1 + pad, 46.1 + pad)
    _write(path, np.zeros((50, 50), "float32"), CRS.from_epsg(32633),
           from_origin(left, top, (right - left) / 50, (top - bottom) / 50), None)


def test_assert_raster_covers(tmp_path):
    aoi = _small_aoi()
    ok = tmp_path / "ok.tif"
    _raster_over(ok, aoi, pad=0.01)
    P.assert_raster_covers(ok, aoi)  # no error

    other = tmp_path / "other.tif"
    _write(other, np.zeros((10, 10), "float32"), "EPSG:32633", from_origin(558000, 5121000, 10, 10), None)
    with pytest.raises(ValueError, match="different area"):
        P.assert_raster_covers(other, aoi)


def test_plot_map_follows_raster_and_draws_outline(tmp_path):
    import matplotlib

    matplotlib.use("Agg")
    from rasterio.crs import CRS

    aoi = _small_aoi()
    for left in (200000, 800000):  # two different places: axes must follow the raster
        ax = P.plot_map(np.zeros((5, 5)), "t", extent=(left, left + 10000, 5000000, 5010000),
                        crs=CRS.from_epsg(32633), outline=aoi)
        assert ax.get_xlim() == (left / 1000, left / 1000 + 10)
        assert len(ax.lines) == 1


def test_bbox_matches():
    ref = P.bbox_extent(_small_aoi())
    assert P.bbox_matches(_small_aoi(), ref)
    assert not P.bbox_matches(P.load_aoi(AOI), ref)
