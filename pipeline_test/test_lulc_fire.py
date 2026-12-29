# ---------------------------------------------------------------------------
# test_lulc_fire.py
# Tests of the land use, density and Fire layers against the old data
# (analyze_me_land_mod5.dta in dtas_backup_aug26).
# Run in VS Code with the ArcGIS Pro Python, whole or cell by cell (# %%).
# Run the Setup cell first. Stage 3 needs stage 2. Production is only read,
# everything is written to OUT.
# ---------------------------------------------------------------------------

# %% Setup
import csv, datetime, glob, os, shutil, subprocess, sys
import numpy as np
import pandas as pd

DATA = "S:/particulates/data_processing/data"
OUT = "S:/particulates/data_processing/data_test/lulc_fire"
OLD = DATA + "/dtas_backup_aug26/analyze_me_land_mod5.dta"
LULC_YEARS = {2001: 2000}   # raster year: year in the dta. Others: 2005: 2005, 2010: 2010, 2012: 2015
FIRE_YEARS = [2000]         # any of 2000, 2005, 2010, 2015
SHIFTS = range(-24, 25)     # rows tested in stage 1

HERE = os.path.dirname(os.path.abspath(__file__))
DOFILES = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(DOFILES, "mylibrary"))
import ascii_grid, run_manifest

LULC = "MODIS_LULC/generated/yearly/dummy"
FIRE = "MODIS_FIRE/generated/yearly"
CATEGORIES = {"water": 0, "crops": 4, "barren": 3}
GRID = ascii_grid.read_settings(DATA + "/projections/generated/settings.txt")
NCOLS, NROWS = GRID["ncols"], GRID["nrows"]
PROBES = {int(p["uber_code"]): p["name"] for p in csv.DictReader(open(os.path.join(HERE, "probes.csv")))}
os.makedirs(OUT, exist_ok=True)
pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 30)


def load_old():
    """Old values by year, indexed by uber_code (populated pixels only)."""
    cols = ["uber_code", "year", "gpwpop", "area", "density", "Fire"] + list(CATEGORIES)
    years = set(LULC_YEARS.values()) | set(FIRE_YEARS)
    keep = []
    for chunk in pd.read_stata(OLD, columns=cols, chunksize=500000):
        keep.append(chunk[chunk.year.isin(years)])
    old = pd.concat(keep)
    return {int(y): d.set_index("uber_code").sort_index() for y, d in old.groupby("year")}


def compare(label, new, old):
    """Compare two series on the old data's pixels. Prints and returns one row."""
    new = new.reindex(old.index).astype("float64")
    old = old.astype("float64")
    both = new.notna() & old.notna()
    n, o = new[both], old[both]
    row = {"variable": label, "n_old": int(old.notna().sum()), "n_both": int(both.sum()),
           "missing_new_only": int((new.isna() & old.notna()).sum()),
           "missing_old_only": int((new.notna() & old.isna()).sum()),
           "share_identical": np.isclose(n, o, rtol=1e-4, atol=1e-9).mean() if len(n) else np.nan,
           "corr": n.corr(o), "mean_new": n.mean(), "mean_old": o.mean(),
           "max_new": n.max(), "max_old": o.max()}
    # Same missing pixels up to 0.1%, correlation and means as in the old data.
    row["pass"] = bool(len(n) and row["corr"] > 0.99 and abs(row["mean_new"] / row["mean_old"] - 1) < 0.01
                       and row["missing_new_only"] + row["missing_old_only"] < 0.001 * row["n_old"])
    print(pd.Series(row).to_string(), "\n")
    at = [c for c in PROBES if c in old.index]
    print(pd.DataFrame({"new": new[at], "old": old[at]}).rename(index=PROBES).to_string(), "\n")
    return row


def save(rows, name):
    path = os.path.join(OUT, name)
    pd.DataFrame(rows).to_csv(path, index=False)
    print("Saved", path)


def read_table(path):
    """Value by uber_code from a raster2list table."""
    t = pd.read_csv(path, sep=" ", header=None, names=["uber_code", "value"], index_col=0)
    if len(t) != NCOLS * NROWS:
        raise RuntimeError("%s has %d lines, expected %d" % (path, len(t), NCOLS * NROWS))
    return t["value"].replace(-9999, np.nan)


def run(script_dir, script, folder, pattern):
    """Run a pipeline script on the sandbox."""
    cmd = [sys.executable, os.path.join(DOFILES, script_dir, script),
           "--folders", folder, "--pattern", pattern, "--data-root", OUT]
    print("Running:", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=os.path.join(DOFILES, script_dir))


def fresh(folder, names):
    """Delete earlier outputs of this test, so a failed run can't look like a new one."""
    base = os.path.join(OUT, folder)
    for n in names:
        for f in (n + ".tif", "ubergrid/" + n + ".tif", "ubergrid/ascii/" + n + ".txt", "ubergrid/table/" + n + ".txt"):
            if os.path.exists(os.path.join(base, f)):
                os.remove(os.path.join(base, f))
    os.makedirs(base, exist_ok=True)


def to_table(folder, name):
    """Sandbox raster -> ubergrid -> table, with the pipeline's own scripts."""
    run("raster2ubergrid", "raster2ubergrid.py", folder, name + ".tif")
    run("raster2list", "raster2list.py", folder + "/ubergrid", name + ".tif")
    return read_table(os.path.join(OUT, folder, "ubergrid", "table", name + ".txt"))


manifest = run_manifest.start(OUT, inputs=[OLD], hash_files=False, issue="laldecol/dofiles#47",
                              script=os.path.join(HERE, "test_lulc_fire.py"),
                              expected="water, crops, barren, density and Fire match the old data")

# %% Stage 0. Grid check: which ubergrid files don't cover the whole ubergrid (seconds)
# offset_rows > 0 means that uber_codes numbered from the first line are too low.
ASCII_FOLDERS = [
    "MODIS_AOD/generated/yearly/ubergrid", "GPW4/generated/projected",
    "GPW4/generated/gpw-v4-national-identifier-grid/ubergrid",
    "GPW4/generated/gpw-v4-data-quality-indicators-mean-administrative-unit-area/ubergrid",
    "CRU/generated/yearly/ubergrid", "MODIS_FIRE/generated/yearly/ubergrid",
    "MODIS_FIRE/generated/yearly/1k/ubergrid", "MODIS_LULC/generated/yearly/dummy/ubergrid",
    "CCMP/generated/yearly/ubergrid", "boundaries/generated/ubergrid"]
rows = []
for folder in ASCII_FOLDERS:
    files = sorted(glob.glob(os.path.join(DATA, folder, "ascii", "*.txt")))
    if not files:
        print("No ascii files in", folder)
    for f in files:
        row = {"folder": folder, "file": os.path.basename(f)}
        try:
            h = ascii_grid.read_header(f)
            row.update(nrows=h["nrows"], ncols=h["ncols"], left=h["left"], bottom=h["bottom"])
            r, c, misfit = ascii_grid.offset(h, GRID)
            row.update(offset_rows=r, offset_cols=c, misfit=round(misfit, 3),
                       ok=(h["nrows"], h["ncols"], r, c) == (NROWS, NCOLS, 0, 0) and misfit < 0.1)
        except ValueError as e:
            row.update(ok=False, error=str(e))
        rows.append(row)
stage0 = pd.DataFrame(rows)
save(stage0, "stage0_grids.csv")
if len(stage0):
    print(stage0.groupby("folder").ok.agg(files="size", ok="sum").to_string())
    print("\nFiles that don't match the ubergrid:")
    print(stage0[~stage0.ok.astype(bool)].drop(columns="folder").to_string(index=False))

# %% Old data, used by stages 1 to 4 (a few minutes)
old = load_old()
print({y: len(d) for y, d in old.items()})

# %% Stage 1. Shift test: move the production land use grid and compare with the old data (no arcpy)
# shift = rows added to the numbering that starts at the first line of the file.
rows = []
for raster_year, year in LULC_YEARS.items():
    codes = old[year].index.to_numpy() - 1
    r, c = codes // NCOLS, codes % NCOLS
    for var, k in CATEGORIES.items():
        path = os.path.join(DATA, LULC, "ubergrid", "ascii", "%d_dummy%d.txt" % (raster_year, k))
        expected = ascii_grid.offset(ascii_grid.read_header(path), GRID)[0]
        a = pd.read_csv(path, sep=r"\s+", skiprows=6, header=None).to_numpy(dtype="float64")
        a[a == -9999] = np.nan
        o = old[year][var].to_numpy(dtype="float64")
        best = None
        for shift in SHIFTS:
            src = r - shift
            inside = (src >= 0) & (src < a.shape[0]) & (c < a.shape[1])
            v = np.full(len(o), np.nan)
            v[inside] = a[src[inside], c[inside]]
            both = ~np.isnan(v) & ~np.isnan(o)
            row = {"year": raster_year, "variable": var, "shift": shift, "header_offset": expected,
                   "n_both": int(both.sum()), "share_identical": (v[both] == o[both]).mean(),
                   "corr": np.corrcoef(v[both], o[both])[0, 1]}
            rows.append(row)
            if best is None or row["corr"] > best["corr"]:
                best = row
        now = [x for x in rows if x["year"] == raster_year and x["variable"] == var and x["shift"] == 0]
        print("%d %-6s best shift %d (header says %d): corr %.4f, identical %.3f | no shift: corr %.4f" % (
            raster_year, var, best["shift"], expected, best["corr"], best["share_identical"],
            now[0]["corr"] if now else np.nan))
save(rows, "stage1_shifts.csv")

# %% Stage 2. Land use: production dummy rasters -> ubergrid -> table, compared with the old data
rows, water = [], {}
for raster_year, year in LULC_YEARS.items():
    for var, k in CATEGORIES.items():
        name = "%d_dummy%d" % (raster_year, k)
        fresh(LULC, [name])
        for f in glob.glob(os.path.join(DATA, LULC, name + ".*")):
            shutil.copy(f, os.path.join(OUT, LULC))
        new = to_table(LULC, name)
        if var == "water":
            water[year] = new
        rows.append(dict(compare("%s %d" % (var, raster_year), new, old[year][var]), year=year))
save(rows, "stage2_land_use.csv")

# %% Stage 3. Density from the stage 2 water, with the formula in save_samples.do
rows = []
for year, w in water.items():
    d = old[year]
    for label, source in (("density, old water", d.water), ("density, new water", w)):
        landshare = (400 - source.reindex(d.index).astype("float64")) / 400
        density = d.gpwpop.astype("float64") / (d.area.astype("float64") * landshare.where(landshare != 0))
        rows.append(dict(compare("%s %d" % (label, year), density, d.density), year=year,
                         missing_new=int(density.isna().sum()), missing_old=int(d.density.isna().sum())))
save(rows, "stage3_density.csv")

# %% Stage 4. Fire: production 1 km raster -> 5 km sum -> ubergrid -> table, compared with the old data
# Same sum as resamplesum1kto5k.py.
import arcpy
arcpy.CheckOutExtension("Spatial")
rows = []
for year in FIRE_YEARS:
    name = "Fire%d" % year
    source = os.path.join(DATA, FIRE, "1k", name + ".tif")
    for f in (source, os.path.join(DATA, FIRE, name + ".tif")):
        print(f, "modified", datetime.datetime.fromtimestamp(os.path.getmtime(f)) if os.path.exists(f) else "not found")
    fresh(FIRE, [name])
    with arcpy.EnvManager(overwriteOutput=True, scratchWorkspace=OUT):
        arcpy.sa.Aggregate(source, 5, "SUM", "EXPAND", "DATA").save(os.path.join(OUT, FIRE, name + ".tif"))
    new = to_table(FIRE, name)
    rows.append(dict(compare("Fire %d" % year, new, old[year].Fire), year=year))
save(rows, "stage4_fire.csv")

# %% Summary
outputs = sorted(glob.glob(os.path.join(OUT, "stage*.csv")))
summary = pd.concat([pd.read_csv(f) for f in outputs if os.path.basename(f)[:6] in ("stage2", "stage3", "stage4")])
print(summary[["variable", "n_old", "n_both", "missing_new_only", "missing_old_only", "share_identical", "corr",
               "mean_new", "mean_old", "pass"]].to_string(index=False))
manifest.finish(outputs)
