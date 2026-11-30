# ---------------------------------------------------------------------------
# check_raster.py
# Records a raster checkpoint: grid (projection, cell size, extent, rows/cols),
# pixel type, NoData count, value distribution, and values at the probe pixels
# in probes.csv. Appends to raster_summary.csv and raster_probes.csv in --out.
#
#   propy.bat check_raster.py <raster> [<raster> ...] --out <folder> --label <step>
# ---------------------------------------------------------------------------

import argparse, csv, datetime, os, sys

import arcpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PROBES = os.path.join(HERE, "probes.csv")

SUMMARY_FIELDS = ["time", "label", "raster", "sr_name", "sr_code", "cellsize_x", "cellsize_y",
                  "xmin", "ymin", "xmax", "ymax", "ncols", "nrows", "pixel_type", "nodata_value",
                  "n_cells", "n_valid", "n_nodata", "mean", "min", "max", "p1", "p50", "p99", "note"]
PROBE_FIELDS = ["time", "label", "raster", "name", "uber_code", "lon", "lat", "value"]


def read_probes():
    with open(PROBES, newline="") as f:
        return list(csv.DictReader(f))


def _append(path, fields, rows):
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        if new:
            w.writeheader()
        w.writerows(rows)


def summarize(path):
    r = arcpy.Raster(path)
    sr = r.spatialReference
    ext = r.extent
    row = {"raster": os.path.abspath(path), "sr_name": sr.name, "sr_code": sr.factoryCode,
           "cellsize_x": r.meanCellWidth, "cellsize_y": r.meanCellHeight,
           "xmin": ext.XMin, "ymin": ext.YMin, "xmax": ext.XMax, "ymax": ext.YMax,
           "ncols": r.width, "nrows": r.height, "pixel_type": r.pixelType,
           "nodata_value": r.noDataValue, "note": ""}
    try:
        a = arcpy.RasterToNumPyArray(path)
        valid = np.ones(a.shape, dtype=bool)
        if r.noDataValue is not None:
            valid &= a != r.noDataValue
        if np.issubdtype(a.dtype, np.floating):
            valid &= ~np.isnan(a)
        v = a[valid].astype("float64")
        row.update({"n_cells": a.size, "n_valid": int(valid.sum()), "n_nodata": int(a.size - valid.sum())})
        if v.size:
            row.update({"mean": v.mean(), "min": v.min(), "max": v.max(),
                        "p1": np.percentile(v, 1), "p50": np.percentile(v, 50), "p99": np.percentile(v, 99)})
    except MemoryError:
        row["note"] = "stats skipped: raster too large for memory"
    return row, sr


def probe_values(path, sr):
    wgs84 = arcpy.SpatialReference(4326)
    out = []
    for p in read_probes():
        value = ""
        if sr.name != "Unknown":
            pt = arcpy.PointGeometry(arcpy.Point(float(p["lon"]), float(p["lat"])), wgs84).projectAs(sr)
            xy = "%s %s" % (repr(pt.firstPoint.X), repr(pt.firstPoint.Y))
            try:
                value = arcpy.management.GetCellValue(path, xy).getOutput(0)
            except Exception as e:
                value = "error: %s" % str(e).splitlines()[0]
        else:
            value = "unknown projection"
        out.append({"raster": os.path.abspath(path), "name": p["name"], "uber_code": p["uber_code"],
                    "lon": p["lon"], "lat": p["lat"], "value": value})
    return out


def check(paths, outdir, label):
    os.makedirs(outdir, exist_ok=True)
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    summaries, probes = [], []
    for path in paths:
        row, sr = summarize(path)
        summaries.append(dict(row, time=now, label=label))
        probes += [dict(p, time=now, label=label) for p in probe_values(path, sr)]
        print("[%s] %s: %s x %s, cell %s, %s valid, mean %s" % (
            label, os.path.basename(path), row["ncols"], row["nrows"], row["cellsize_x"],
            row.get("n_valid", "?"), row.get("mean", "?")))
    _append(os.path.join(outdir, "raster_summary.csv"), SUMMARY_FIELDS, summaries)
    _append(os.path.join(outdir, "raster_probes.csv"), PROBE_FIELDS, probes)
    return summaries


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("rasters", nargs="+")
    parser.add_argument("--out", required=True, help="folder for the checkpoint CSVs")
    parser.add_argument("--label", required=True, help="e.g. 1_yearly")
    args = parser.parse_args()
    check(args.rasters, args.out, args.label)
