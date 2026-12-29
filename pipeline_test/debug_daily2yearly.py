# ---------------------------------------------------------------------------
# debug_daily2yearly.py
# Step-through checks for the yearly AOD mean in daily2yearlyAOD_worker.py.
# Run cell by cell (# %%) in VS Code with the ArcGIS Pro Python interpreter.
# Writes only to OUT below.
# ---------------------------------------------------------------------------

# %% Setup
import glob, os, traceback
import arcpy

YEAR = "2000"
DAILY = r"S:\particulates\data_processing\data\MODIS_AOD\source\daily"
OUT = r"S:\particulates\data_processing\data_test\debug_daily2yearly"
CELLSIZE = r"S:\particulates\data_processing\data\GPW4\generated\aggregated\aggregated_gpw_2010.tif"
WGS84 = arcpy.SpatialReference(4326)
EXTENT = "-180 -59.9999999999918 180.000000000002 85.0000000000092"

os.makedirs(OUT, exist_ok=True)
arcpy.CheckOutExtension("Spatial")
arcpy.CheckOutExtension("ImageAnalyst")
arcpy.env.overwriteOutput = True
arcpy.env.scratchWorkspace = OUT

rasters = sorted(glob.glob(DAILY + r"\*3K_Terra_" + YEAR + "*tif"))
print(len(rasters), "daily rasters")

# %% 1. Are the daily rasters all on the same grid?
def describe(path):
    r = arcpy.Raster(path)
    sr = r.spatialReference
    return (sr.name, sr.factoryCode, round(r.meanCellWidth, 6), round(r.meanCellHeight, 6),
            round(r.extent.XMin, 3), round(r.extent.YMin, 3), round(r.extent.XMax, 3), round(r.extent.YMax, 3),
            r.width, r.height, r.pixelType, r.noDataValue, r.bandCount)

grids = {}
for p in rasters:
    grids.setdefault(describe(p), []).append(os.path.basename(p))
for g, files in grids.items():
    print(len(files), "rasters:", g, "e.g.", files[0])
# Expect one line. Several lines = different grids/extents/projections across days.
# sr name "Unknown" = no projection, which breaks any reprojection to WGS84.

# %% 2. Values of one daily raster at New York (scale, NoData)
r0 = arcpy.Raster(rasters[0])
pt = arcpy.PointGeometry(arcpy.Point(-74.041667, 40.708333), WGS84).projectAs(r0.spatialReference)
print(arcpy.management.GetCellValue(rasters[0], "%r %r" % (pt.firstPoint.X, pt.firstPoint.Y)).getOutput(0))

# %% 3. Reproduce the failure on 3 rasters, with the full error
def try_mean(label, env, func, sample):
    out = os.path.join(OUT, label + ".tif")
    try:
        with arcpy.EnvManager(**env):
            func(sample, "MEAN", "DATA").save(out)
        r = arcpy.Raster(out)
        print("OK  ", label, r.spatialReference.name, r.meanCellWidth, r.width, "x", r.height)
    except Exception:
        print("FAIL", label)
        print(traceback.format_exc())
        print(arcpy.GetMessages())

sample = rasters[:3]
wgs = dict(outputCoordinateSystem=WGS84, extent=EXTENT, geographicTransformations=None)
# try_mean("ia_current", dict(wgs, cellSize=CELLSIZE), arcpy.ia.CellStatistics, sample)
# try_mean("ia_nocell",  wgs,                            arcpy.ia.CellStatistics, sample)
# try_mean("ia_native",  dict(extent="MAXOF"),           arcpy.ia.CellStatistics, sample)

# %% 4. Same with the Spatial Analyst tool, and with explicit cell sizes
# try_mean("sa_nocell",  wgs,                        arcpy.sa.CellStatistics, sample)
# try_mean("sa_native",  dict(extent="MAXOF"),       arcpy.sa.CellStatistics, sample)
# try_mean("sa_nocell_minof", dict(wgs, cellSize="MINOF"), arcpy.sa.CellStatistics, sample)
# try_mean("sa_nocell_003",   dict(wgs, cellSize=0.03),    arcpy.sa.CellStatistics, sample)

# %% 5. If a variant works on 3 rasters, time it on 30, then run the full year
# try_mean("sa_native_30", dict(extent="MAXOF"), arcpy.sa.CellStatistics, rasters[:30])

# %% 6. Variant D: MosaicToNewRaster MEAN on 3 rasters, several ways of calling it
def try_mosaic(label, inputs, sr, cell, env):
    try:
        with arcpy.EnvManager(**env):
            arcpy.management.MosaicToNewRaster(inputs, OUT, label + ".tif", sr,
                                               "16_BIT_SIGNED", cell, 1, "MEAN", "FIRST")
        r = arcpy.Raster(os.path.join(OUT, label + ".tif"))
        print("OK  ", label, r.spatialReference.name, r.meanCellWidth, r.width, "x", r.height)
    except Exception:
        print("FAIL", label)
        print(traceback.format_exc())
        print(arcpy.GetMessages())


d0 = arcpy.Describe(sample[0])
semi = ";".join(os.path.normpath(p) for p in sample)
# gdb = arcpy.management.CreateFileGDB(OUT, "mosaic.gdb").getOutput(0)
# arcpy.management.MosaicToNewRaster(semi, gdb, "m3", d0.spatialReference, "16_BIT_SIGNED", d0.meanCellWidth, 1, "MEAN", "FIRST")

# try_mosaic("mosaic_worker_v1", sample, None, None, dict(extent="MAXOF", cellSize="MINOF"))
# try_mosaic("mosaic_explicit", semi, d0.spatialReference, d0.meanCellWidth, {})
# try_mosaic("mosaic_explicit_list", sample, d0.spatialReference, d0.meanCellWidth, {})
# try_mosaic("mosaic_54008", semi, arcpy.SpatialReference(54008), d0.meanCellWidth, {})

# %% 7. MosaicToNewRaster into a file geodatabase (this works where .tif fails)
# Uses the same 3-day sample as cell 6. Set sample = rasters for the full year.
gdb = os.path.join(OUT, "mosaic.gdb")
if not arcpy.Exists(gdb):
    arcpy.management.CreateFileGDB(OUT, "mosaic.gdb")
try:
    arcpy.management.MosaicToNewRaster(";".join(os.path.normpath(p) for p in sample), gdb, "m3",
                                       d0.spatialReference, "16_BIT_SIGNED", d0.meanCellWidth, 1, "MEAN", "FIRST")
    r = arcpy.Raster(os.path.join(gdb, "m3"))
    print("OK m3", r.spatialReference.name, r.meanCellWidth, r.width, "x", r.height, r.pixelType, r.noDataValue)
    print("extent", r.extent.XMin, r.extent.YMin, r.extent.XMax, r.extent.YMax)
    arcpy.management.CalculateStatistics(os.path.join(gdb, "m3"))
    r = arcpy.Raster(os.path.join(gdb, "m3"))
    print(r.minimum, r.maximum, r.mean)
except Exception:
    print(traceback.format_exc())
    print(arcpy.GetMessages())

# %% 8. How does mosaic time grow with the number of days?
# The full-year mosaic ran for over a day. Time 3, 10 and 30 days and watch
# the trend: roughly linear means about (298/30) x the 30-day time for the year,
# much faster growth means the mosaic itself is the problem.
import time
for n in (3, 10, 30):
    name = "m_%d" % n
    t = time.time()
    try:
        arcpy.management.MosaicToNewRaster(";".join(os.path.normpath(p) for p in rasters[:n]), gdb, name,
                                           d0.spatialReference, "16_BIT_SIGNED", d0.meanCellWidth, 1, "MEAN", "FIRST")
        r = arcpy.Raster(os.path.join(gdb, name))
        print(n, "days: %.0f s," % (time.time() - t), r.width, "x", r.height)
    except Exception:
        print(n, "days: FAILED after %.0f s" % (time.time() - t))
        print(arcpy.GetMessages())
        break

