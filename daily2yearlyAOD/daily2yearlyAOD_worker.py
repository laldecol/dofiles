# ---------------------------------------------------------------------------
# daily2yearlyAOD_worker.py  [WORKER -- imports arcpy; called by propy.bat]
# Description: Create a global AOD raster for one satellite-year token.
# Called by daily2yearlyAOD.py via propy.bat; NOT called by Stata directly.
#
# Created 2026-07-06 as part of py3/ArcGIS Pro refactor.
# Previous single-file version saved in _old/daily2yearlyAOD.py.
# 2026-11-30: third argument selects the environment for the yearly mean
#   (dofiles#47): current = WGS84 + extent + ubergrid cellSize; nocell = same
#   with a 0.025 degree cell instead of the ubergrid cell; native = mean on the
#   daily rasters' own sinusoidal grid; native54008 = native, then labelled
#   World Sinusoidal (54008) as the old code did. mosaic54008 = the old code's
#   method in ArcGIS Pro: MosaicToNewRaster MEAN, 16_BIT_SIGNED, native 3 km
#   grid, labelled 54008. Output goes to the data root set by the orchestrator.
# 2026-12-12: mosaic54008 sets NoData 32767 on the .tif and logs the mosaic grid.
# 2026-12-15: timed log line for each mosaic step, --data-root and --max-days
#   for running the worker directly (VS Code) on a few days.
# ---------------------------------------------------------------------------

import datetime, glob, os, shutil, sys, time, traceback

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mylibrary"))
import data_paths

# A sandbox root given on the command line must be set before temp_dir() below.
if "--data-root" in sys.argv:
    data_paths.set_root(sys.argv[sys.argv.index("--data-root") + 1])

# Per-worker log written before arcpy import so we can tell whether the process
# started but hung at DLL loading versus never started at all.
_pid = os.getpid()
_temp = data_paths.temp_dir("daily2yearlyAOD")  # outside the repo
_logpath = os.path.join(_temp, "worker_%d.log" % _pid)

def _wlog(msg):
    line = datetime.datetime.now().strftime("%H:%M:%S") + " " + msg
    print(line, flush=True)
    with open(_logpath, "a") as f:
        f.write(line + "\n")

def _step(label, func, *args, **kwargs):
    # Runs one arcpy call and logs its start, end and wall-clock time.
    _wlog("start %s" % label)
    t = time.time()
    out = func(*args, **kwargs)
    _wlog("end   %s (%.0f s)" % (label, time.time() - t))
    return out

_wlog("Worker started (PID %d) -- about to import arcpy" % _pid)

import arcpy
from arcpy import env
from arcpy.sa import *

_wlog("arcpy imported successfully")

# Give each worker its own scratch workspace to prevent lock contention when
# multiple workers run concurrently. Placed in <data root>/temp/daily2yearlyAOD,
# outside the repo and not in the OS temp directory.
_scratch = os.path.join(_temp, "scratch_%d" % _pid)
os.makedirs(_scratch, exist_ok=True)
arcpy.env.scratchWorkspace = _scratch
arcpy.env.workspace = _scratch
_wlog("Scratch workspace: " + _scratch)

_wlog("Calling CheckOutExtension('Spatial')...")
_lic_result = arcpy.CheckOutExtension("Spatial")
_wlog("CheckOutExtension returned: " + str(_lic_result))
arcpy.env.overwriteOutput = True
arcpy.env.pyramid = "NONE"
arcpy.env.rasterStatistics = "NONE"

WGS84 = 'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
EXTENT = '-180 -59.9999999999918 180.000000000002 85.0000000000092 ' + WGS84
FINE_CELLSIZE = 0.025  # degrees, about the 3 km daily cell; ArcGIS can't derive a default here
CELLSIZE = "S:\\particulates\\data_processing\\data\\GPW4\\generated\\aggregated\\aggregated_gpw_2010.tif"

def cell_statistics(rasters):
    return arcpy.ia.CellStatistics(
        in_rasters_or_constants=rasters,
        statistics_type="MEAN",
        ignore_nodata="DATA",
        process_as_multiband="SINGLE_BAND",
        percentile_value=90,
        percentile_interpolation_type="AUTO_DETECT"
        )

def aggregate(satyear, prod, envmode="current", max_days=None):
    # Aggregate all daily AOD .tif files for a satellite-year into one yearly raster.

    # Split satyear token into satellite name and year.
    if satyear[0] == "A":
        sat = "Aqua"
    elif satyear[0] == "T":
        sat = "Terra"

    year = satyear[1:5]
    print("year is " + year)
    print("sat is " + sat)

    # Set directories.
    data_aod = "../../../data/MODIS_AOD"
    # in_folder="S:\particulates\data_processing\data\MODIS_AOD\\arcpro_unit_tests\daily_AOD"
    in_folder = data_paths.resolve(data_aod + "/source/daily")
    out_folder = data_paths.resolve(data_aod + "/generated/yearly")
    # out_folder= "S:\particulates\data_processing\data\MODIS_AOD\\arcpro_unit_tests\yearly_aggregated"
    raster_name = sat + year + "avg.tif"
    output_raster = out_folder + "/" + raster_name
     
    try:
        # Build list of daily .tif files for this satellite and year.
        rasters = glob.glob(in_folder + "/*" + prod + "_" + sat + "_" + year + "*tif")
        rasters = [os.path.abspath(r).replace('\\', '/') for r in sorted(rasters)]
        if max_days:
            rasters = rasters[:max_days]
        _wlog("%s: found %d rasters" % (satyear, len(rasters)))

        # Define spatial reference (World Sinusoidal).
        sr = arcpy.SpatialReference(54008)

        # Per-cell mean across all daily rasters, ignoring NoData days.
        # 2026-07-07: Replaced MosaicToNewRaster (wrong tool -- produced tiny output)
        # with CellStatistics, which is the correct ArcGIS Pro replacement for
        # RasterCatalogToRasterDataset MEAN. CellStatistics computes per-cell
        # statistics across co-registered rasters of the same extent; "DATA" means
        # NoData cells are excluded from each cell's mean rather than forcing NoData.
        _wlog("%s: starting CellStatistics" % satyear)
        
    
        _wlog("%s: environment %s" % (satyear, envmode))
        if envmode == "current":
            with arcpy.EnvManager(outputCoordinateSystem=WGS84, extent=EXTENT, cellSize=CELLSIZE, geographicTransformations=None):
                out_raster = cell_statistics(rasters)
                out_raster.save(output_raster)
        elif envmode == "nocell":
            with arcpy.EnvManager(outputCoordinateSystem=WGS84, extent=EXTENT, cellSize=FINE_CELLSIZE, geographicTransformations=None):
                out_raster = cell_statistics(rasters)
                out_raster.save(output_raster)
        elif envmode in ("native", "native54008"):
            # Union of the daily extents, like the old raster catalog mosaic.
            with arcpy.EnvManager(extent="MAXOF"):
                out_raster = cell_statistics(rasters)
                out_raster.save(output_raster)
            # The old code defined its output as World Sinusoidal (WGS84
            # ellipsoid), while the daily rasters use the MODIS sphere.
            if envmode == "native54008":
                arcpy.DefineProjection_management(output_raster, sr)
        elif envmode == "mosaic54008":
            # Old code: raster catalog + RasterCatalogToRasterDataset MEAN,
            # 16_BIT_SIGNED, then DefineProjection 54008. Raster catalogs don't
            # exist in ArcGIS Pro, MosaicToNewRaster MEAN is the same mosaic.
            # Output on the daily grid: the dailies' own coordinate system and
            # 3 km cell, given explicitly. Inputs as one string, like the old code.
            # MosaicToNewRaster fails writing a .tif here, so it writes to a file
            # geodatabase in the worker's scratch folder and is copied to .tif.
            daily_sr = arcpy.Describe(rasters[0]).spatialReference
            cell = arcpy.Describe(rasters[0]).meanCellWidth
            inputs = ";".join(os.path.normpath(r) for r in rasters)
            gdb = arcpy.management.CreateFileGDB(_scratch, "mosaic_" + satyear + ".gdb").getOutput(0)
            _step("MosaicToNewRaster on %d rasters" % len(rasters), arcpy.management.MosaicToNewRaster,
                  inputs, gdb, "mean_" + satyear, daily_sr, "16_BIT_SIGNED", cell, 1, "MEAN", "FIRST")
            mosaic = arcpy.Raster(os.path.join(gdb, "mean_" + satyear))
            e = mosaic.extent
            _wlog("%s: mosaic grid %d x %d, extent %.0f %.0f %.0f %.0f" % (
                satyear, mosaic.width, mosaic.height, e.XMin, e.YMin, e.XMax, e.YMax))
            # The geodatabase masks empty cells and has no NoData value, so the
            # .tif gets the dailies' NoData value (32767) explicitly.
            _step("CopyRaster to tif", arcpy.management.CopyRaster, mosaic, output_raster,
                  nodata_value="32767", pixel_type="16_BIT_SIGNED")
            _step("DefineProjection 54008", arcpy.DefineProjection_management, output_raster, sr)
        else:
            raise ValueError("Unknown environment: " + envmode)
        _wlog("%s: CellStatistics done, saved %s" % (satyear, output_raster))
        _wlog("%s: done" % satyear)
        return True
    except Exception as e:
        tb = sys.exc_info()[2]
        print("An error occured on line %i" % tb.tb_lineno)
        print(traceback.format_exc())
        print(arcpy.GetMessages())
        return False

if __name__ == "__main__":
    # Called by propy.bat from the orchestrator, or directly for debugging, e.g.
    #   python daily2yearlyAOD_worker.py 3K T2000 mosaic54008 --data-root S:/particulates/data_processing/data_test/T2000_D --max-days 10
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("prod")
    parser.add_argument("satyear")
    parser.add_argument("envmode", nargs="?", default="current")
    parser.add_argument("--data-root", default=None, help="sandbox data root (set at the top of this script)")
    parser.add_argument("--max-days", type=int, default=None, help="use only the first N daily rasters")
    args = parser.parse_args()

    t0 = time.time()
    success = aggregate(args.satyear, args.prod, args.envmode, args.max_days)
    elapsed = time.time() - t0
    print("[%s] completed in %.1fs. success=%s" % (satyear, elapsed, str(success)))

    sys.exit(0 if success else 1)
