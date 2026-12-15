# ---------------------------------------------------------------------------
# check_mean_probes.py
# Hand-computed yearly Terra AOD mean at probe cells, to compare with what the
# arcpy tools and the old 2021 data give there (dofiles#47).
# Reads one cell per daily raster at each probe, so the full year takes minutes,
# not days. Run cell by cell (# %%) in VS Code with the ArcGIS Pro Python.
# Writes only to OUT.
# ---------------------------------------------------------------------------

# %% Setup
import csv, glob, math, os, time
import numpy as np
import arcpy

YEAR = "2000"
N_DAYS = 10          # days for the arcpy unit test in cell 3
RUN_MOSAIC = True    # also run the gdb mosaic (variant D) on N_DAYS in cell 3
DAILY = r"S:\particulates\data_processing\data\MODIS_AOD\source\daily"
TEST = r"S:\particulates\data_processing\data_test"
OUT = os.path.join(TEST, "check_mean_probes")
C_YEARLY = os.path.join(TEST, "T%s_C" % YEAR, r"MODIS_AOD\generated\yearly\Terra%savg.tif" % YEAR)
C_UBER = os.path.join(TEST, "T%s_C" % YEAR, r"MODIS_AOD\generated\yearly\ubergrid\dtas\Terra%savg.dta" % YEAR)
OLD_FLUX = r"S:\particulates\data_processing\data\dtas_backup_aug26\analyze_me_flux.dta"
HERE = os.path.dirname(os.path.abspath(__file__))
NODATA = 32767

os.makedirs(OUT, exist_ok=True)
arcpy.CheckOutExtension("Spatial")
arcpy.env.overwriteOutput = True
arcpy.env.scratchWorkspace = OUT

rasters = sorted(glob.glob(os.path.join(DAILY, "3K_Terra_%s_*.tif" % YEAR)))
print(len(rasters), "daily rasters")
daily_sr = arcpy.Describe(rasters[0]).spatialReference

# Probe cells: probes.csv plus clean ocean and land cells, where old and new
# differ most in relative terms. Each is snapped to its ubergrid cell centre
# (4320 x 1740 cells of 1/12 degree, row-major from 85N, 180W).
extra = [("S Pacific", -120.0, -30.0), ("S Atlantic", -20.0, -40.0), ("S Indian", 80.0, -30.0),
         ("N Atlantic", -40.0, 35.0), ("N Pacific", -160.0, 40.0), ("Australia", 133.0, -25.0)]
probes = [(p["name"], float(p["lon"]), float(p["lat"])) for p in csv.DictReader(open(os.path.join(HERE, "probes.csv")))]
probes += extra
wgs84 = arcpy.SpatialReference(4326)
P = []
for name, lon, lat in probes:
    row = math.floor((85 - lat) * 12) + 1
    col = math.floor((lon + 180) * 12) + 1
    clon, clat = -180 + (col - 0.5) / 12, 85 - (row - 0.5) / 12
    pt = arcpy.PointGeometry(arcpy.Point(clon, clat), wgs84).projectAs(daily_sr).firstPoint
    P.append(dict(name=name, uber_code=(row - 1) * 4320 + col, lon=clon, lat=clat, x=pt.X, y=pt.Y))


_grid = {}
def read_cell(path, x, y):
    # Value of the cell containing (x, y), in the raster's own grid coordinates.
    # NaN outside the raster or on NoData.
    if path not in _grid:
        _grid[path] = arcpy.Describe(path)
    d = _grid[path]
    e, cw, ch = d.extent, d.meanCellWidth, d.meanCellHeight
    if not (e.XMin <= x < e.XMax and e.YMin < y <= e.YMax):
        return float("nan")
    c = math.floor((x - e.XMin) / cw)
    r = math.floor((e.YMax - y) / ch)
    ll = arcpy.Point(e.XMin + c * cw, e.YMax - (r + 1) * ch)
    v = arcpy.RasterToNumPyArray(path, ll, 1, 1, nodata_to_value=NODATA)[0, 0]
    return float("nan") if v == NODATA else float(v)


# %% 1. Daily values at each probe, all days of the year (a few minutes)
t = time.time()
vals = np.full((len(P), len(rasters)), np.nan)
for j, path in enumerate(rasters):
    for i, p in enumerate(P):
        vals[i, j] = read_cell(path, p["x"], p["y"])
print("read %d days x %d probes in %.0f s" % (len(rasters), len(P), time.time() - t))


def running_mean(v, truncate=False):
    # Mean built one day at a time as (previous + new) / 2, the suspected
    # behaviour of MosaicToNewRaster MEAN. Skips missing days.
    m = float("nan")
    for x in v:
        if math.isnan(x):
            continue
        m = x if math.isnan(m) else (m + x) / 2
        if truncate:
            m = math.trunc(m)
    return m


# %% 2. Full-year mean by hand vs C's yearly raster, C's ubergrid value and old 2021 Terra
import pandas as pd

codes = {p["uber_code"] for p in P}
def uber_values(path, var):
    out = {}
    for chunk in pd.read_stata(path, columns=[var[0], var[1]], chunksize=500000):
        chunk = chunk[chunk[var[0]].isin(codes)]
        out.update(dict(zip(chunk[var[0]], chunk[var[1]])))
    return out

old = uber_values(OLD_FLUX, ("uber_code", "Terra" + YEAR))
cub = uber_values(C_UBER, ("v1", "Terra%savg" % YEAR))

rows = []
for i, p in enumerate(P):
    v = vals[i]
    ok = v[~np.isnan(v)]
    c_ub = cub.get(p["uber_code"], float("nan"))
    rows.append(dict(
        name=p["name"], uber_code=p["uber_code"], lat=round(p["lat"], 3), lon=round(p["lon"], 3),
        n_days=len(ok),
        hand_mean=ok.mean() if len(ok) else float("nan"),
        C_yearly_tif=read_cell(C_YEARLY, p["x"], p["y"]),
        C_ubergrid=float("nan") if c_ub == -9999 else c_ub,
        old_2021=old.get(p["uber_code"], float("nan")) * 1000,
        hand_running=running_mean(v)))
df = pd.DataFrame(rows)
df["C_tif_minus_hand"] = df.C_yearly_tif - df.hand_mean
df["old_minus_hand"] = df.old_2021 - df.hand_mean
pd.set_option("display.width", 200)
print(df.round(1).to_string(index=False))
df.to_csv(os.path.join(OUT, "probes_full_year.csv"), index=False)
# C_tif_minus_hand near 0: CellStatistics computes the plain mean of these files.
# old_minus_hand near -10 everywhere: the old tool did something else to the same
# files. old_2021 near hand_running: the old tool also averaged day by day.

# %% 3. Unit test on the first N_DAYS: arcpy on a small stack vs the same mean by hand
sample = rasters[:N_DAYS]
res = {}
t = time.time()
with arcpy.EnvManager(extent="MAXOF"):
    arcpy.sa.CellStatistics(sample, "MEAN", "DATA").save(os.path.join(OUT, "unit_C_%d.tif" % N_DAYS))
res["arcpy_C"] = os.path.join(OUT, "unit_C_%d.tif" % N_DAYS)
print("CellStatistics on %d days: %.0f s" % (N_DAYS, time.time() - t))
if RUN_MOSAIC:
    gdb = os.path.join(OUT, "unit.gdb")
    if not arcpy.Exists(gdb):
        arcpy.management.CreateFileGDB(OUT, "unit.gdb")
    t = time.time()
    arcpy.management.MosaicToNewRaster(";".join(os.path.normpath(r) for r in sample), gdb, "D_%d" % N_DAYS,
                                       daily_sr, "16_BIT_SIGNED", arcpy.Describe(sample[0]).meanCellWidth,
                                       1, "MEAN", "FIRST")
    res["arcpy_D"] = os.path.join(gdb, "D_%d" % N_DAYS)
    print("MosaicToNewRaster on %d days: %.0f s" % (N_DAYS, time.time() - t))

rows = []
for i, p in enumerate(P):
    v = vals[i, :N_DAYS]
    ok = v[~np.isnan(v)]
    r = dict(name=p["name"], n_days=len(ok),
             hand_mean=ok.mean() if len(ok) else float("nan"),
             hand_running=running_mean(v), hand_running_trunc=running_mean(v, truncate=True))
    for k, path in res.items():
        r[k] = read_cell(path, p["x"], p["y"])
    rows.append(r)
unit = pd.DataFrame(rows)
print(unit.round(1).to_string(index=False))
unit.to_csv(os.path.join(OUT, "probes_unit_%d_days.csv" % N_DAYS), index=False)
# arcpy_C should equal hand_mean. If arcpy_D equals hand_running or
# hand_running_trunc, the mosaic averages day by day, which explains variant D.
