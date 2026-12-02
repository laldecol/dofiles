# ---------------------------------------------------------------------------
# run_stages.py
# Runs the Terra AOD stages for a few years in a sandbox data root:
# daily2yearlyAOD -> raster2ubergrid -> raster2list, with a raster checkpoint
# after each stage (check_raster.py). table2dta and compare_layer.do follow in
# Stata (see T2000_test.do). Writes stages_ok.txt in the sandbox on success.
#
#   run_stages.bat --data-root S:\particulates\data_processing\data_test\T2000_A
#                  --years 2000 --env nocell [--inspect]
#
# --inspect also checks one daily raster and the production Terra rasters.
# ---------------------------------------------------------------------------

import argparse, glob, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DOFILES = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(DOFILES, "mylibrary"))
import data_paths, run_manifest
import check_raster

YEARLY = "../../../data/MODIS_AOD/generated/yearly"
DAILY = "../../../data/MODIS_AOD/source/daily"


def run(script_dir, script, args, root):
    """Run a stage script with this Python (ArcGIS Pro) from its own folder."""
    cmd = [sys.executable, script] + args + ["--data-root", root]
    print("Running: " + " ".join(cmd), flush=True)
    rc = subprocess.call(cmd, cwd=os.path.join(DOFILES, script_dir))
    logdir = os.path.join(root, "logs")
    os.makedirs(logdir, exist_ok=True)
    for log in glob.glob(os.path.join(DOFILES, script_dir, "*.log")) + \
               glob.glob(os.path.join(DOFILES, script_dir, "temp", "worker_*.log")):
        shutil.copy(log, logdir)
    if rc != 0:
        raise RuntimeError("%s returned %d" % (script, rc))


def require(path):
    if not os.path.exists(path):
        raise RuntimeError("Expected output not found: " + path)
    return path


def ubergrid_size():
    s = {}
    with open(os.path.join(data_paths.PROD_DATA, "projections", "generated", "settings.txt")) as f:
        lines = [l.strip() for l in f]
    for i in range(0, len(lines) - 1, 2):
        s[lines[i]] = lines[i + 1]
    return int(s["COLUMNCOUNT"]), int(s["ROWCOUNT"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", required=True)
    parser.add_argument("--years", default="2000", help="e.g. 2000 or 2000-2003")
    parser.add_argument("--sat", default="Terra")
    parser.add_argument("--env", default="current", choices=["current", "nocell", "native", "native54008", "mosaic54008"])
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()

    data_paths.set_root(args.data_root)
    root = data_paths.data_root()
    checks = os.path.join(root, "checks")
    if "-" in args.years:
        a, b = args.years.split("-")
        years = [str(y) for y in range(int(a), int(b) + 1)]
    else:
        years = args.years.split(",")
    names = ["%s%savg" % (args.sat, y) for y in years]
    yearly = data_paths.resolve(YEARLY)
    ncols, nrows = ubergrid_size()

    with run_manifest.start(root, inputs=[data_paths.resolve(DAILY)], hash_files=False,
                            expected="ubergrid %d x %d; compare with old Terra in compare_layer.do" % (ncols, nrows),
                            issue="laldecol/dofiles#47",
                            note="env=%s years=%s" % (args.env, args.years)) as m:
        # Remove outputs of earlier runs in this sandbox, so a failed stage can't
        # leave an old file that looks like a new one.
        for n in names:
            for old in [os.path.join(yearly, n + ".tif"), os.path.join(yearly, "ubergrid", n + ".tif"),
                        os.path.join(yearly, "ubergrid", "table", n + ".txt"),
                        os.path.join(yearly, "ubergrid", "ascii", n + ".txt"),
                        os.path.join(root, "stages_ok.txt")]:
                if os.path.exists(old):
                    os.remove(old)

        if args.inspect:
            prod_yearly = os.path.join(data_paths.PROD_DATA, "MODIS_AOD", "generated", "yearly")
            daily = sorted(glob.glob(os.path.join(data_paths.resolve(DAILY), "*_%s_%s*tif" % (args.sat, years[0]))))
            check_raster.check(daily[:1], checks, "0_daily")
            check_raster.check([p for p in [os.path.join(prod_yearly, n + ".tif") for n in names] +
                                [os.path.join(prod_yearly, "ubergrid", n + ".tif") for n in names]
                                if os.path.exists(p)], checks, "0_production")

        # 1. Daily rasters -> yearly mean
        run("daily2yearlyAOD", "daily2yearlyAOD.py",
            ["--years", args.years, "--sats", args.sat[0], "--env", args.env], root)
        out1 = [require(os.path.join(yearly, n + ".tif")) for n in names]
        check_raster.check(out1, checks, "1_yearly")

        # 2. Yearly raster -> ubergrid
        for n in names:
            run("raster2ubergrid", "raster2ubergrid.py",
                ["--folders", YEARLY, "--pattern", n + ".tif"], root)
        out2 = [require(os.path.join(yearly, "ubergrid", n + ".tif")) for n in names]
        for row in check_raster.check(out2, checks, "2_ubergrid"):
            if (int(row["ncols"]), int(row["nrows"])) != (ncols, nrows):
                raise RuntimeError("%s is %s x %s, expected %d x %d" % (
                    row["raster"], row["ncols"], row["nrows"], ncols, nrows))

        # 3. Ubergrid raster -> table (uber_code, value)
        for n in names:
            run("raster2list", "raster2list.py",
                ["--folders", YEARLY + "/ubergrid", "--pattern", n + ".tif"], root)
        out3 = [require(os.path.join(yearly, "ubergrid", "table", n + ".txt")) for n in names]
        for t in out3:
            with open(t) as f:
                lines = sum(1 for _ in f)
            if lines != ncols * nrows:
                raise RuntimeError("%s has %d lines, expected %d" % (t, lines, ncols * nrows))

        m.outputs += out1 + out2 + out3
        with open(os.path.join(root, "stages_ok.txt"), "w") as f:
            f.write("\n".join(out3) + "\n")
    print("Stages done. Next: table2dta and compare_layer.do (T2000_test.do).")


if __name__ == "__main__":
    main()
