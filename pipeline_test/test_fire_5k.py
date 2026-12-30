# ---------------------------------------------------------------------------
# test_fire_5k.py
# Runs the production Fire steps on every tile of a few years, in a sandbox, and
# compares the result with the old Fire (analyze_me_land_mod5.dta in dtas_backup_aug26).
# Run in VS Code with the ArcGIS Pro Python, whole or cell by cell (# %%).
# Run the Setup cell first. Production is only read, everything is written to OUT.
# ---------------------------------------------------------------------------

# %% Setup
import os, subprocess, sys
import numpy as np
import pandas as pd

DATA = "S:/particulates/data_processing/data"
OUT = "S:/particulates/data_processing/data_test/fire_5k"
OLD = DATA + "/dtas_backup_aug26/analyze_me_land_mod5.dta"
YEARS = [2000, 2015]        # any of 2000, 2005, 2010, 2015
REBUILD = False             # True to sum the daily tiles again when OUT already has the year

HERE = os.path.dirname(os.path.abspath(__file__))
DOFILES = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(DOFILES, "mylibrary"))
import ascii_grid, run_manifest

FIRE = "MODIS_FIRE/generated/yearly"
GRID = ascii_grid.read_settings(DATA + "/projections/generated/settings.txt")
os.makedirs(OUT, exist_ok=True)
pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 30)


def run(folder, script, *args):
    """Run a pipeline script on the sandbox."""
    cmd = [sys.executable, os.path.join(DOFILES, folder, script), *args, "--data-root", OUT]
    print("Running:", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=os.path.join(DOFILES, folder))


def compare(new, old):
    """Match between two series. share_identical_fires is among pixels with fires in either."""
    both = new.notna() & old.notna()
    n, o = new[both], old[both]
    fires = (n > 0) | (o > 0)
    return dict(n=len(n), missing_new_only=int((new.isna() & old.notna()).sum()), n_fires=int(fires.sum()),
                share_identical=(n == o).mean(), share_identical_fires=(n[fires] == o[fires]).mean(), corr=n.corr(o),
                mean_new=n.mean(), mean_old=o.mean(), ratio=n.sum() / o.sum() if o.sum() else np.nan,
                max_new=n.max(), max_old=o.max())


manifest = run_manifest.start(OUT, inputs=[OLD], hash_files=False, issue="laldecol/dofiles#47",
                              script=os.path.join(HERE, "test_fire_5k.py"), expected="Fire matches the old data")

# %% Stage 1. Daily tiles -> 5 km rasters -> ubergrid -> tables (the first step is long, progress is printed)
for year in YEARS:
    name = "Fire%d" % year
    raster = os.path.join(OUT, FIRE, name + ".tif")
    if REBUILD or not os.path.exists(raster):
        run("dailytile2ubergrid", "dailytile2ubergrid.py", "--years", str(year))
    for f in ("ubergrid/%s.tif", "ubergrid/ascii/%s.txt", "ubergrid/table/%s.txt"):     # no stale results
        if os.path.exists(os.path.join(OUT, FIRE, f % name)):
            os.remove(os.path.join(OUT, FIRE, f % name))
    run("raster2ubergrid", "raster2ubergrid.py", "--folders", FIRE, "--pattern", name + ".tif")
    run("raster2list", "raster2list.py", "--folders", FIRE + "/ubergrid", "--pattern", name + ".tif")

# %% Stage 2. Compare with the old Fire, overall and by MODIS tile
keep = []
for chunk in pd.read_stata(OLD, columns=["uber_code", "year", "Fire"], chunksize=500000):
    keep.append(chunk[chunk.year.isin(YEARS)])
old = pd.concat(keep)
overall, by_tile = [], []
for year in YEARS:
    table = os.path.join(OUT, FIRE, "ubergrid/table/Fire%d.txt" % year)
    new = pd.read_csv(table, sep=" ", header=None, names=["uber_code", "Fire"], index_col=0)["Fire"].replace(-9999, np.nan)
    d = old[old.year == year].set_index("uber_code").Fire.astype("float64").to_frame("old")
    d["new"] = new.reindex(d.index).astype("float64")
    overall.append(dict(year=year, **compare(d.new, d.old)))
    # MODIS tile of each pixel centre (sinusoidal, 10 degree tiles)
    code = d.index.to_numpy(dtype="int64") - 1
    lon = GRID["left"] + (code % GRID["ncols"] + 0.5) * GRID["cellsize"]
    lat = GRID["top"] - (code // GRID["ncols"] + 0.5) * GRID["cellsize"]
    h = np.floor((lon * np.cos(np.radians(lat)) + 180) / 10).astype(int)
    v = np.floor((90 - lat) / 10).astype(int)
    for (hh, vv), t in d.groupby([h, v]):
        by_tile.append(dict(year=year, tile="H%02d_V%02d" % (hh, vv), **compare(t.new, t.old)))

outputs = [os.path.join(OUT, "overall.csv"), os.path.join(OUT, "by_tile.csv")]
overall, by_tile = pd.DataFrame(overall), pd.DataFrame(by_tile)
overall.to_csv(outputs[0], index=False)
by_tile.to_csv(outputs[1], index=False)
print("Saved", *outputs)
print("\nOverall:\n" + overall.round(4).to_string(index=False))
show = ["year", "tile", "n_fires", "share_identical_fires", "corr", "ratio"]
for year in YEARS:
    t = by_tile[(by_tile.year == year) & (by_tile.n_fires >= 200)].sort_values("share_identical_fires")
    print("\n%d: %d tiles with 200 or more pixels with fires. Median share identical among those pixels %.3f. Worst 15:" % (
        year, len(t), t.share_identical_fires.median()))
    print(t[show].head(15).round(3).to_string(index=False))
manifest.finish(outputs)
