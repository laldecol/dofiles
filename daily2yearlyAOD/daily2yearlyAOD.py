# ---------------------------------------------------------------------------
# daily2yearlyAOD.py  [ORCHESTRATOR -- does NOT import arcpy]
# Description: Create a global AOD raster for each year from daily AOD files.
# Run time: ~5 mins per year with 8 workers.
#
# Updated from daily2yearlyAOD.py to py3/ArcGIS Pro on 2026-07-06.
# Main changes in this version:
#   - Pool workers now launch propy.bat subprocesses instead of calling arcpy
#     directly. All arcpy work is in daily2yearlyAOD_worker.py.
#   - Pool capped at 8 workers to reduce arcpy license collisions.
#   - Python 2 syntax updated to Python 3.
# 2026-07-07: Reverted python.exe -> propy.bat and file redirect -> capture_output
#   to match the proven pattern in run_month2dta_py3v3.py. File-redirect with
#   concurrent pool workers causes handle-inheritance problems on Windows.
# Previous version saved in _old/.
# 2026-11-30: optional arguments for test runs (dofiles#47):
#   --years 2000 or 2000-2018, --sats T, --env current|nocell|native|native54008|mosaic54008 (passed to
#   the worker), --data-root <sandbox>. With no arguments the run is unchanged.
# ---------------------------------------------------------------------------

import argparse, logging, os, shutil, subprocess, sys, time
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mylibrary"))
import data_paths

# Path to propy.bat and the worker script.
PROPY_BAT = r"C:\Program Files\ArcGIS\Pro\bin\Python\scripts\propy.bat"
WORKER_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "daily2yearlyAOD_worker.py")

WORKER_TIMEOUT = 7200  # seconds; worker killed and marked fatal if exceeded
MAX_RUNS = 3          # 2026-07-07: cap retries so persistent failures don't loop forever

def run_satyear_via_propy(prod, envmode, satyear):
    # Runs inside a Pool worker. Must NOT import arcpy.
    # Launches a licensed ArcGIS Pro Python process for one satellite-year.
    # Uses capture_output=True (pipes) to match the pattern in
    # run_month2dta_py3v3.py; file-redirect with concurrent workers causes
    # handle-inheritance problems on Windows.
    # Concurrent arcpy import serialization is handled by a file lock in the
    # worker script itself, so no stagger is needed here.
    cmd = [PROPY_BAT, WORKER_SCRIPT, str(prod), str(satyear), str(envmode)]
    script_dir = os.path.dirname(os.path.abspath(__file__))
    try:
        env = os.environ.copy()
        env.pop("PYTHONHOME", None)
        env["PYTHONNOUSERSITE"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        p = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=script_dir,
            env=env,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
        )
        try:
            out, err = p.communicate(timeout=WORKER_TIMEOUT)
        except subprocess.TimeoutExpired:
            # Killing propy.bat alone leaves the Python worker running, and
            # the pipes stay open until it ends. Kill the whole process tree.
            subprocess.call(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            p.communicate()
            return [998, satyear, "", "TIMEOUT: worker exceeded %ds" % WORKER_TIMEOUT]
        return [p.returncode, satyear, out, err]
    except Exception as e:
        return [999, satyear, "", "Exception launching subprocess: %r" % e]

def parse_years(text):
    if "-" in text:
        a, b = text.split("-")
        return [str(y) for y in range(int(a), int(b) + 1)]
    return [y.strip() for y in text.split(",")]

if __name__ == '__main__':

    parser = argparse.ArgumentParser()
    parser.add_argument("--years", default=None, help="e.g. 2000 or 2000-2018 (default 2000-2018)")
    parser.add_argument("--sats", default="T", help="comma-separated satellite prefixes")
    parser.add_argument("--env", default="current", choices=["current", "nocell", "native", "native54008", "mosaic54008"])
    parser.add_argument("--data-root", default=None, help="sandbox data root")
    args = parser.parse_args()
    data_paths.set_root(args.data_root)

    logging.basicConfig(format='%(asctime)s %(message)s',
                        filename='daily2yearlyAOD.log', filemode='w',
                        level=logging.DEBUG)
    logging.info('Starting daily2yearlyAOD.py.')

    # Clean temp/ to remove stale worker logs and scratch dirs from prior runs.
    # Workers recreate temp/ themselves when they start.
    _temp = data_paths.temp_dir("daily2yearlyAOD")  # <data root>/temp/daily2yearlyAOD, outside the repo
    shutil.rmtree(_temp, ignore_errors=True)
    os.makedirs(_temp, exist_ok=True)
    logging.info('Cleaned temp folder %s', _temp)

    # Declare start and end year.
    startyear = 2000
    endyear = 2018

    # Define satellite prefix list and year list.
    # 2026-07-07: Aqua removed -- no Aqua source data exists.
    sats = args.sats.split(",")
    years = [str(year) for year in range(startyear, endyear + 1)]
    if args.years:
        years = parse_years(args.years)

    # Set up output directory. A run limited with --years only replaces its own
    # outputs, so the other years in the folder are kept.
    out_folder = data_paths.resolve("../../../data/MODIS_AOD/generated/yearly")
    if args.years is None:
        shutil.rmtree(out_folder, ignore_errors=True)
    os.makedirs(out_folder, exist_ok=True)
    logging.info('Output folder: %s', out_folder)
    logging.info('Worker environment: %s', args.env)

    # Number of Pool workers. 2026-07-07: restored to 8 now that ArcGIS Pro init issue is resolved.
    nw = 8

    logging.info('Processing satellites %s', " ".join(sats))
    logging.info('Years: %s', " ".join(years))

    prod = "3K"
    satyears = [sat + year for sat in sats for year in years]
    print(satyears)

    # Pool workers launch propy.bat subprocesses for each satellite-year.
    # Concurrent arcpy import serialization is handled by a file lock in the
    # worker script; no stagger needed here.
    # Non-zero return codes trigger retries (matching pipeline convention).
    from functools import partial
    partial_runner = partial(run_satyear_via_propy, prod, args.env)
    t0 = time.process_time()
    run = 1
    pending = list(satyears)
    fatal = []  # accumulated across all runs (moved outside loop 2026-07-07)

    while pending:
        # Stop retrying after MAX_RUNS attempts; mark survivors as fatal.
        if run > MAX_RUNS:
            logging.error('MAX_RUNS (%d) exceeded. Marking %d remaining as fatal: %s',
                          MAX_RUNS, len(pending), ' '.join(pending))
            fatal.extend(pending)
            pending = []
            break

        logging.info('Run %d: submitting %d satellite-years to pool.',
                     run, len(pending))
        pool = Pool(processes=nw)
        results = pool.map(partial_runner, pending)
        pool.close()
        pool.join()

        pending = []
        for rc, satyear, out, err in results:
            logging.info('[%s] return code = %d', satyear, rc)
            if out:
                logging.info('[%s] stdout:\n%s', satyear, out)
            if err:
                logging.info('[%s] stderr:\n%s', satyear, err)
            if rc == 0:
                pass  # success
            elif rc == 998:
                logging.error('[%s] TIMEOUT -- marking as fatal, will not retry.', satyear)
                fatal.append(satyear)
            else:
                logging.warning('[%s] FAILED -- will retry.', satyear)
                pending.append(satyear)
        run += 1

    if fatal:
        logging.error('FATAL: the following satellite-years did not complete: %s',
                      ' '.join(fatal))

    elapsed = time.process_time() - t0
    logging.info('All satellite-years complete. Took %s minutes for %s items.',
                 str(elapsed / 60), str(len(satyears)))
    logging.info('Done with daily2yearlyAOD.py.')

# Erase the failmarker created by run_python_particulates.ado.
# Reaching this line means the script completed without an unhandled exception.
try:
    os.remove('failmarker.txt')
except FileNotFoundError:
    pass
