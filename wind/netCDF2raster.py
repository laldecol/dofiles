# ---------------------------------------------------------------------------
# netCDF2raster.py
# Converts the monthly CCMP wind files (uwnd, vwnd) from netCDF to raster.
#   Input:  data/CCMP/source/CCMP_Wind_Analysis_<year>_<month>_*.nc
#   Output: data/CCMP/generated/monthly/<var>_<year>_<month>.tif
# Every raster is read back after it is written, and converted again if that fails.
# Run with the ArcGIS Pro Python. Run aggregate_wind.py afterwards.

#Created Nov 3 2016, by Lorenzo
#Last modified June 13 2017, by Marcel
# ---------------------------------------------------------------------------

import arcpy, glob, logging, os, shutil, sys

REBUILD_ALL = False     # False converts only the months that are missing or can't be read
ATTEMPTS = 3
VARIABLES = ['uwnd', 'vwnd']

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.normpath(os.path.join(HERE, '..', '..', '..', 'data'))
SOURCE = os.path.join(DATA, 'CCMP', 'source')
MONTHLY = os.path.join(DATA, 'CCMP', 'generated', 'monthly')

arcpy.env.overwriteOutput = True


def readable(path):
    """True if every value of the raster can be read."""
    try:
        return os.path.getsize(path) > 0 and arcpy.RasterToNumPyArray(path).size > 0
    except Exception:
        return False


def convert(nc, variable, outpath):
    """One variable of a netCDF file to raster."""
    layer = '%s_layer' % os.path.splitext(os.path.basename(outpath))[0]
    arcpy.MakeNetCDFRasterLayer_md(nc, variable, "longitude", "latitude", layer, "", "", "BY_VALUE")
    arcpy.CopyRaster_management(layer, outpath, "", "", "-9.999000e+003", "NONE", "NONE", "", "NONE", "NONE")
    arcpy.Delete_management(layer)


if __name__ == '__main__':

    logging.basicConfig(format='%(asctime)s %(message)s', level=logging.INFO,
                        handlers=[logging.FileHandler(os.path.join(HERE, 'netCDF2raster.log'), mode='w'),
                                  logging.StreamHandler(sys.stdout)])
    logging.info('Starting netCDF2raster.py.')

    if REBUILD_ALL:
        shutil.rmtree(MONTHLY, ignore_errors=True)
    os.makedirs(MONTHLY, exist_ok=True)

    kept, written, failed = 0, [], []
    for nc in sorted(glob.glob(os.path.join(SOURCE, '*.nc'))):
        # CCMP_Wind_Analysis_2000_10_V02.0_L3.5_RSS.nc
        year, month = os.path.basename(nc)[19:23], os.path.basename(nc)[24:26]
        for variable in VARIABLES:
            name = '%s_%s_%s.tif' % (variable, year, month)
            outpath = os.path.join(MONTHLY, name)
            if readable(outpath):
                kept += 1
                continue
            for attempt in range(1, ATTEMPTS + 1):
                try:
                    convert(nc, variable, outpath)
                    problem = None if readable(outpath) else 'written but it cannot be read'
                except Exception as e:
                    problem = str(e).strip()
                if problem is None:
                    logging.info('%s converted.', name)
                    written.append(name)
                    break
                logging.warning('%s, attempt %d: %s', name, attempt, problem)
            else:
                failed.append(name)

    logging.info('Kept %d rasters, converted %d, failed %d.', kept, len(written), len(failed))
    if failed:
        logging.error('Not converted: %s', ' '.join(failed))
        sys.exit(1)
    logging.info('Done with netCDF2raster.py.')
