# ---------------------------------------------------------------------------
# dailytile2ubergrid_worker.py  [WORKER -- imports arcpy; called by propy.bat]
#
# Processes one MODIS fire tile or mosaics all tiles for one year.
# Called by dailytile2ubergrid.py (the orchestrator) via propy.bat.
# NOT called by Stata directly.
#
# Two modes (first argv):
#
#   tile HV YEAR INPUT_FOLDER OUT_FOLDER
#       Recode all daily FireMask TIF files for tile HV and sum them across days.
#       Writes <OUT_FOLDER>/_H??_V??Fire.tif and _H??_V??Data.tif.
#
#   mosaic YEAR OUT_YEARLY OUT_1K OUT_5K
#       Sum the yearly tiles in OUT_YEARLY into global 5 km rasters in OUT_5K
#       (see mylibrary/fire_grid.py), and mosaic them at 1 km in OUT_1K.
#
# Created 2026-07-21 as part of py3 / ArcGIS Pro 3.1 refactor.
# Previous single-file version saved in _old/dailytile2ubergrid.py.
# ---------------------------------------------------------------------------

import datetime, glob, os, shutil, sys, time

# ---------------------------------------------------------------------------
# Per-worker log -- written BEFORE arcpy import so we can diagnose a hang
# at DLL loading vs. a hang that happens later during processing.
# ---------------------------------------------------------------------------
_pid = os.getpid()
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mylibrary"))
import data_paths, fire_grid
_temp = data_paths.temp_dir("dailytile2ubergrid")  # outside the repo
_logpath = os.path.join(_temp, "worker_%d.log" % _pid)


def _wlog(msg):
    """Append a timestamped line to the per-worker log and flush to stdout."""
    line = datetime.datetime.now().strftime("%H:%M:%S") + " [pid %d] " % _pid + msg
    print(line, flush=True)
    with open(_logpath, "a") as fh:
        fh.write(line + "\n")


_wlog("Worker started (mode=%s) -- about to import arcpy"
      % (sys.argv[1] if len(sys.argv) > 1 else "?"))

import arcpy
import numpy as np

_wlog("arcpy imported successfully")

# ---------------------------------------------------------------------------
# Per-worker scratch workspace -- each worker gets its own directory so
# concurrent Pool workers do not contend for the same file locks.
# ---------------------------------------------------------------------------
_scratch = os.path.join(_temp, "scratch_%d" % _pid)
os.makedirs(_scratch, exist_ok=True)

arcpy.env.scratchWorkspace = _scratch
arcpy.env.workspace        = _scratch
arcpy.env.overwriteOutput  = True
arcpy.env.pyramid          = "NONE"   # skip pyramid building (saves time)
arcpy.env.rasterStatistics = "NONE"   # skip stats building (saves time)

_wlog("Scratch workspace: " + _scratch)
_wlog("Checking out Spatial Analyst extension...")
_lic = arcpy.CheckOutExtension("Spatial")
_wlog("CheckOutExtension returned: " + str(_lic))


# ---------------------------------------------------------------------------
# Tile-aggregation mode
# ---------------------------------------------------------------------------

def grid_of(raster):
    """Left, top, cell width, cell height, columns and rows of a raster."""
    e = raster.extent
    return e.XMin, e.YMax, raster.meanCellWidth, raster.meanCellHeight, raster.width, raster.height


def write_raster(a, left, bottom, width, height, nodata, sr, path):
    """Save an array as a GeoTIFF, replacing any existing one."""
    if arcpy.Exists(path):
        arcpy.management.Delete(path)
    arcpy.NumPyArrayToRaster(a, arcpy.Point(left, bottom), width, height, nodata).save(path)
    arcpy.management.DefineProjection(path, sr)
    _wlog("Saved " + path)


def process_tile(HV, year, input_folder, out_folder, remap_fire_file, remap_data_file):
    """
    Recode the daily FireMask rasters of one HV tile and sum them over the year.

    The recoding files are text copies of the REMAPFIRESV2 and REMAPDATAV2
    tables in info/:
      remapfiresv2.txt -- FireMask values 8-9 are fires, 3-7 are not
      remapdatav2.txt  -- FireMask values 3, 5 and 7-9 have data, 4 and 6 don't
    Values not listed (0-2, not processed) are NoData. They are left out of the
    sum, and pixels with NoData on every day are NoData in the output.

    Input files:  INPUT_FOLDER/*_H??_V??_B*.tif
    Output files:
        OUT_FOLDER/_H{H}_V{V}Fire.tif  -- annual fire-count raster
        OUT_FOLDER/_H{H}_V{V}Data.tif  -- annual data-count raster
    """
    tile = "_H" + HV[0:2] + "_V" + HV[2:4]
    _wlog("process_tile: HV=%s year=%s tile=%s" % (HV, year, tile))

    daylist = sorted(glob.glob(os.path.join(input_folder, "*" + tile + "*.tif")))
    if not daylist:
        _wlog("ERROR: no daily TIF files found for tile %s in %s"
              % (tile, input_folder))
        return False
    _wlog("Found %d daily file(s) for tile %s" % (len(daylist), tile))

    try:
        first = arcpy.Raster(daylist[0])
        grid, sr = grid_of(first), first.spatialReference
        recode = {"Fire": fire_grid.read_remap(remap_fire_file), "Data": fire_grid.read_remap(remap_data_file)}
        total = {k: np.zeros((grid[5], grid[4]), dtype="uint16") for k in recode}
        valid = {k: np.zeros((grid[5], grid[4]), dtype=bool) for k in recode}

        for day in daylist:
            raster = arcpy.Raster(day)
            a = arcpy.RasterToNumPyArray(raster, nodata_to_value=0)
            day_grid = grid_of(raster)
            if day_grid[4:] != grid[4:] or not np.allclose(day_grid[:4], grid[:4], rtol=0, atol=1e-7):
                _wlog("Different grid, moved to the first day's: " + os.path.basename(day))
                a = fire_grid.regrid(a, day_grid, grid)
            for k, (value, listed) in recode.items():
                total[k] += value[a]
                valid[k] |= listed[a]

        for k in recode:
            write_raster(np.where(valid[k], total[k], 65535).astype("uint16"), grid[0], grid[1] - grid[3] * grid[5],
                         grid[2], grid[3], 65535, sr, os.path.join(out_folder, tile + k + ".tif"))

    except Exception as e:
        import traceback
        _wlog("ERROR in process_tile: " + str(e))
        _wlog(traceback.format_exc())
        return False

    _wlog("process_tile done: " + tile)
    return True


# ---------------------------------------------------------------------------
# Mosaic mode
# ---------------------------------------------------------------------------

def sum_to_5k(inputs, out_raster, sr):
    """Global 5 km sums of the yearly tiles, on the grid of the old Fire data."""
    rasters = {os.path.basename(f): arcpy.Raster(f) for f in inputs}
    grids = {name: grid_of(r) for name, r in rasters.items()}
    sums = fire_grid.Sum5k(grids)
    _wlog("5 km grid: 1 km cell %.10f, left %.8f, bottom %.8f" % (sums.cell, sums.left, sums.bottom))
    for name, r in rasters.items():
        a = arcpy.RasterToNumPyArray(r, nodata_to_value=65535)
        sums.add(a, a != 65535, grids[name])
    write_raster(sums.result(-9999), sums.left, sums.bottom, sums.size, sums.size, -9999, sr, out_raster)


def run_mosaic(year, out_yearly, out_1k, out_5k):
    """
    Combine all per-tile yearly fire and data rasters into global GeoTIFFs.

    MosaicToNewRaster with mosaic_method="SUM" combines spatially non-overlapping
    MODIS tiles into a single global raster. For non-overlapping areas (the normal
    case) SUM == FIRST; the SUM method matches the original code's behavior and
    handles any small edge overlaps between tiles consistently.

    Input files:  OUT_YEARLY/*Fire.tif, OUT_YEARLY/*Data.tif
    Output files:
        OUT_5K/Fire{year}.tif, Data{year}.tif  -- global 5 km sums, used by the pipeline
        OUT_1K/Fire{year}.tif, Data{year}.tif  -- global 1 km counts
    """
    _wlog("run_mosaic: year=%s" % year)

    inputs_fire = glob.glob(os.path.join(out_yearly, "*Fire.tif"))
    inputs_data = glob.glob(os.path.join(out_yearly, "*Data.tif"))

    if not inputs_fire:
        _wlog("ERROR: no *Fire.tif files found in " + out_yearly)
        return False

    _wlog("Mosaicking %d fire tile(s) and %d data tile(s)."
          % (len(inputs_fire), len(inputs_data)))

    # WGS84 geographic coordinate system (WKID 4326).
    sr = arcpy.SpatialReference(4326)

    try:
        for raster_label, inputs, outname in [
            ("Fire", inputs_fire, "Fire" + year + ".tif"),
            ("Data", inputs_data, "Data" + year + ".tif"),
        ]:
            sum_to_5k(inputs, os.path.join(out_5k, outname), sr)

            out_raster = os.path.join(out_1k, outname)

            # Remove any existing output so MosaicToNewRaster can write cleanly.
            if arcpy.Exists(out_raster):
                arcpy.management.Delete(out_raster)

            _wlog("%s: MosaicToNewRaster -> %s" % (raster_label, outname))
            arcpy.management.MosaicToNewRaster(
                input_rasters=inputs,
                output_location=out_1k,
                raster_dataset_name_with_extension=outname,
                coordinate_system_for_the_raster=sr,
                pixel_type="16_BIT_UNSIGNED",
                cellsize=None,
                number_of_bands=1,
                mosaic_method="SUM",
                mosaic_colormap_mode="FIRST"
            )
            _wlog("%s: mosaic done -> %s" % (raster_label, out_raster))

    except Exception as e:
        import traceback
        _wlog("ERROR in run_mosaic: " + str(e))
        _wlog(traceback.format_exc())
        return False

    _wlog("run_mosaic done for year " + year)
    return True


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage:")
        print("  dailytile2ubergrid_worker.py tile HV YEAR INPUT_FOLDER OUT_FOLDER")
        print("  dailytile2ubergrid_worker.py mosaic YEAR OUT_YEARLY OUT_1K OUT_5K")
        sys.exit(1)

    mode = sys.argv[1]
    # mode = "tile"
    # mode = "mosaic"
    t0   = time.process_time()

    if mode == "tile":
        if len(sys.argv) < 6:
            print("tile mode requires: HV YEAR INPUT_FOLDER OUT_FOLDER")
            sys.exit(1)
        HV           = sys.argv[2]
        year         = sys.argv[3]
        input_folder = sys.argv[4]
        out_folder   = sys.argv[5]

        # HV           = "2006"
        # year         = "2000"
        # input_folder = "S:\\particulates\\data_processing\\data\\MODIS_FIRE\\source\\daily\\2000"
        # out_folder   = "S:\\particulates\\data_processing\\data\\MODIS_FIRE\\generated\\unit_tests"
        remap_fire_file = os.path.join(SCRIPT_DIR, "remapfiresv2.txt")
        remap_data_file = os.path.join(SCRIPT_DIR, "remapdatav2.txt")

        success = process_tile(HV, year, input_folder, out_folder, remap_fire_file, remap_data_file )

    elif mode == "mosaic":
        if len(sys.argv) < 6:
            print("mosaic mode requires: YEAR OUT_YEARLY OUT_1K OUT_5K")
            sys.exit(1)
            
        year       = sys.argv[2]
        out_yearly = sys.argv[3]
        out_1k     = sys.argv[4]
        out_5k     = sys.argv[5]
        # year       = "2015"
        # out_yearly = "S:\\particulates\\data_processing\\data\\MODIS_FIRE\\generated\\yearly\\2015"
        # out_1k     = "S:\\particulates\\data_processing\\data\\MODIS_FIRE\\generated\\yearly\\1k"

        success = run_mosaic(year, out_yearly, out_1k, out_5k)

    else:
        print("Unknown mode: %s  (expected 'tile' or 'mosaic')" % mode)
        sys.exit(1)

    elapsed = time.process_time() - t0
    _wlog("Worker done. mode=%s success=%s elapsed=%.1fs" % (mode, success, elapsed))
    sys.exit(0 if success else 1)
