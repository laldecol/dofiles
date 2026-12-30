# ---------------------------------------------------------------------------
# test_fire_wind.py
# Looks for the steps that reproduce the old Fire data, and compares the wind
# with the old data. Old data: analyze_me_land_mod5.dta (Fire) and
# analyze_me_flux.dta (wind) in dtas_backup_aug26.
# Run in VS Code with the ArcGIS Pro Python, whole or cell by cell (# %%).
# Run the Setup cell first. Production is only read, everything is written to OUT.
# ---------------------------------------------------------------------------

# %% Setup
import datetime, glob, os, sys, time
import numpy as np
import pandas as pd
import arcpy

DATA = "S:/particulates/data_processing/data"
OUT = "S:/particulates/data_processing/data_test/fire_wind"
OLD = DATA + "/dtas_backup_aug26"
FIRE_YEAR = 2000            # any of 2000, 2005, 2010, 2015
TILES = ["H20_V10", "H28_V07", "H12_V10", "H25_V06", "H20_V04"]   # MODIS tiles to recount in stage 2
WIND_YEARS = [2000, 2015]

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "mylibrary"))
import ascii_grid, run_manifest

DAILY = os.path.join(DATA, "MODIS_FIRE/source/daily", str(FIRE_YEAR))
YEARLY = os.path.join(DATA, "MODIS_FIRE/generated/yearly/1k")
GRID = ascii_grid.read_settings(DATA + "/projections/generated/settings.txt")
NCOLS, NROWS, CELL = GRID["ncols"], GRID["nrows"], GRID["cellsize"]
os.makedirs(OUT, exist_ok=True)
pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 30)


def grid_of(path):
    """Left, top, cell width, cell height, columns and rows of a raster."""
    d = arcpy.Describe(path)
    return d.extent.XMin, d.extent.YMax, d.meanCellWidth, d.meanCellHeight, d.width, d.height


def read_rows(path, grid, first, n):
    """Rows first to first + n - 1 of a raster, with NoData as 0."""
    # Just inside the corner pixel, so rounding can't move the block by a row
    corner = arcpy.Point(grid[0] + 0.1 * grid[2], grid[1] - (first + n - 0.1) * grid[3])
    return arcpy.RasterToNumPyArray(path, corner, grid[4], n, nodata_to_value=0)


def save(rows, name):
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, name), index=False)
    print("Saved", os.path.join(OUT, name))
    return df


def match(new, old):
    """Share identical among cells with fires in either series, and correlation."""
    any_fire = (new > 0) | (old > 0)
    share = (new[any_fire] == old[any_fire]).mean() if any_fire.any() else np.nan
    corr = np.corrcoef(new, old)[0, 1] if new.std() > 0 and old.std() > 0 else np.nan
    return share, corr


manifest = run_manifest.start(OUT, inputs=[OLD + "/analyze_me_land_mod5.dta", OLD + "/analyze_me_flux.dta", DAILY],
                              hash_files=False, issue="laldecol/dofiles#47",
                              script=os.path.join(HERE, "test_fire_wind.py"),
                              expected="a recoding and 5 km grid that reproduce the old Fire, and the wind row shift")

# Old Fire, and the centre of each of its ubergrid cells
keep = []
for chunk in pd.read_stata(OLD + "/analyze_me_land_mod5.dta", columns=["uber_code", "year", "Fire"], chunksize=500000):
    keep.append(chunk[(chunk.year == FIRE_YEAR) & chunk.Fire.notna()])
old = pd.concat(keep).sort_values("uber_code")
code = old.uber_code.to_numpy(dtype="int64") - 1
old_fire = old.Fire.to_numpy(dtype="float64")
lon = GRID["left"] + (code % NCOLS + 0.5) * CELL
lat = GRID["top"] - (code // NCOLS + 0.5) * CELL
print(len(old), "pixels with old Fire in", FIRE_YEAR)

# %% Stage 1. Date and grid of every 1 km Fire and Data raster
rows = []
for f in sorted(glob.glob(os.path.join(YEARLY, "*.tif"))):
    left, top, dx, dy, width, height = grid_of(f)
    rows.append(dict(file=os.path.basename(f), left=left, top=top, cell=dx, cell_y=dy, ncols=width, nrows=height,
                     modified=datetime.datetime.fromtimestamp(os.path.getmtime(f)).strftime("%Y-%m-%d")))
print(save(rows, "stage1_rasters.csv").to_string(index=False))

# %% Stage 2a. Recount fires from the daily rasters of a few tiles (minutes per tile, kept in OUT)
names = os.listdir(DAILY)
counts = {}
for tile in TILES:
    kept = os.path.join(OUT, "counts_%d_%s.npz" % (FIRE_YEAR, tile))
    files = sorted(n for n in names if "_%s_B" % tile in n and n.endswith(".tif"))
    if not files:
        print("No daily rasters for", tile)
        continue
    if os.path.exists(kept) and int(np.load(kept)["days"]) == len(files):
        counts[tile] = dict(np.load(kept))
        continue
    t0 = time.time()
    g = grid_of(os.path.join(DAILY, files[0]))
    high = np.zeros((g[5], g[4]), dtype="int32")    # FireMask 8-9
    low = high.copy()                               # FireMask 7
    valid = high.copy()                             # FireMask 3-9
    for n in files:
        a = arcpy.RasterToNumPyArray(os.path.join(DAILY, n), nodata_to_value=0)
        if a.shape != high.shape:
            raise RuntimeError("%s is %s, expected %s" % (n, a.shape, high.shape))
        high += (a == 8) | (a == 9)
        low += a == 7
        valid += (a >= 3) & (a <= 9)
    counts[tile] = dict(high=high, low=low, valid=valid, grid=np.array(g), days=np.array(len(files)))
    np.savez_compressed(kept, **counts[tile])
    print("%s: %d days, cell %.6f, fires 8-9: %d, class 7: %d (%.0f s)" % (
        tile, len(files), g[2], high.sum(), low.sum(), time.time() - t0), flush=True)

# %% Stage 2b. Which recoding and which 5 km grid reproduce the old Fire in those tiles
# Tries cell sizes and origins for the old 1 km raster, sums its 5 x 5 blocks, and
# gives each ubergrid cell the block that contains its centre.
RECODINGS = {"8-9 (old table)": lambda k: k["high"], "7-9 (fire_remap.txt)": lambda k: k["high"] + k["low"]}

sizes = {"1/120": 1 / 120, "30.000047 seconds": 30.000047779492313 / 3600,
         "current 1 km raster": grid_of(os.path.join(YEARLY, "Fire%d.tif" % FIRE_YEAR))[2]}
one_per_tile = {}
for n in names:
    if n.endswith(".tif") and "_H" in n and "_V" in n:
        one_per_tile.setdefault("H" + n.split("_H")[1][:6], n)
for t, n in sorted(one_per_tile.items()):
    size = grid_of(os.path.join(DAILY, n))[2]
    if all(abs(size - z) > 1e-8 for z in sizes.values()):    # tiles share sizes, keep one of each
        sizes["tile " + t] = size
print({k: round(v, 8) for k, v in sizes.items()})


def lines(centre, start, size, first, step, sign):
    """Tile rows (or columns) of the 5 pixels of the block that contains each centre."""
    block = np.floor(sign * (centre - start) / (5 * size))
    pixel = start + sign * (5 * block[:, None] + np.arange(5) + 0.5) * size
    return np.floor(sign * (pixel - first) / step).astype("int64")


def search(k, xs, ys, target, size, x0s, y0s):
    """Best origin for a 1 km cell size: (share identical, corr, x0, y0, mean) by recoding."""
    left, top, dx, dy = k["grid"][:4]
    cols = [lines(xs, x, size, left, dx, 1) for x in x0s]
    rws = [lines(ys, y, size, top, dy, -1) for y in y0s]
    best = {}
    for name, recode in RECODINGS.items():
        fires = recode(k)
        for x, cc in zip(x0s, cols):
            for y, rr in zip(y0s, rws):
                new = fires[rr[:, :, None], cc[:, None, :]].sum(axis=(1, 2)).astype("float64")
                share, corr = match(new, target)
                if name not in best or share > best[name][0]:
                    best[name] = (share, corr, x, y, new.mean())
    return best


results, tested = [], []
for tile, k in counts.items():
    left, top, dx, dy, width, height = k["grid"]
    # Old cells whose surroundings are inside the tile's own data
    cc = np.floor((lon - left) / dx).astype("int64")
    rr = np.floor((top - lat) / dy).astype("int64")
    inside = np.flatnonzero((cc >= 10) & (cc < width - 10) & (rr >= 10) & (rr < height - 10))
    empty = np.zeros((int(height) + 1, int(width) + 1), dtype="int64")
    empty[1:, 1:] = (k["valid"] == 0).cumsum(axis=0).cumsum(axis=1)
    r0, c0 = rr[inside] - 9, cc[inside] - 9
    inside = inside[(empty[r0 + 19, c0 + 19] - empty[r0, c0 + 19] - empty[r0 + 19, c0] + empty[r0, c0]) == 0]
    if not (old_fire[inside] > 0).any():
        print(tile, "has no old pixels with fires, skipped")
        continue
    xs, ys, target = lon[inside], lat[inside], old_fire[inside]

    # Is the current 1 km raster the 7-9 recount?
    path = os.path.join(YEARLY, "Fire%d.tif" % FIRE_YEAR)
    g = grid_of(path)
    row0 = max(0, int((g[1] - top) / g[3]))
    now = read_rows(path, g, row0, min(g[5], int((g[1] - (top - height * dy)) / g[3])) - row0)
    pr, pc = np.floor((g[1] - ys) / g[3]).astype("int64"), np.floor((xs - g[0]) / g[2]).astype("int64")
    here = now[pr - row0, pc]
    tr = np.floor((top - (g[1] - (pr + 0.5) * g[3])) / dy).astype("int64")    # tile pixel at the centre of each 1 km pixel
    tc = np.floor((g[0] + (pc + 0.5) * g[2] - left) / dx).astype("int64")
    for name, recode in RECODINGS.items():
        share, _ = match(recode(k)[tr, tc], here)
        print("%s: current 1 km raster vs recount %s: identical %.3f" % (tile, name, share))

    def try_size(label, size):
        coarse = search(k, xs, ys, target, size, left + np.arange(10) * size / 2, top - np.arange(10) * size / 2)
        for name, (_, _, x, y, _) in coarse.items():
            fine = search(k, xs, ys, target, size, x + np.arange(-5, 6) * size / 10, y + np.arange(-5, 6) * size / 10)[name]
            share, corr, x, y, mean = fine
            results.append(dict(tile=tile, recoding=name, cell_from=label, cell=size, share_identical=share, corr=corr,
                                ratio=mean / target.mean(), x0=(x + 180) % (5 * size), y0=(90 - y) % (5 * size),
                                n=len(target), n_fires=int((target > 0).sum())))
        return max(r["share_identical"] for r in results if r["tile"] == tile)

    # A 5 x 5 block has to fit in the 10 tile pixels kept around each cell. Only polar tiles are coarser
    fits = {label: size for label, size in sizes.items() if 5 * size <= 9 * min(dx, dy)}
    print("%s: trying %d cell sizes, too coarse: %s" % (tile, len(fits), sorted(set(sizes) - set(fits))), flush=True)
    top_share = max(try_size(label, size) for label, size in fits.items())
    if top_share < 0.8 and not tested:
        print(tile, "no listed cell size fits, trying others (a few minutes)", flush=True)
        for size in np.arange(0.0082, 0.0094, 0.00001):
            try_size("scan", size)
        tested.append(tile)
    print("%s done" % tile, flush=True)

if results:
    fit = save(results, "stage2_fire_grid.csv").sort_values(["tile", "share_identical"], ascending=[True, False])
    print("Best fits by tile. x0, y0 = start of the 5 km blocks, in degrees from 180W and 90N:")
    print(fit.groupby(["tile", "recoding"], sort=False).head(2).round(5).to_string(index=False))

# %% Stage 3. Wind: row shift that matches the old data (a few minutes)
# shift = rows added to the numbering that starts at the first line of the file.
names = ["%swnd_%d" % (d, y) for y in WIND_YEARS for d in "uv"]
wind = pd.concat(pd.read_stata(OLD + "/analyze_me_flux.dta", columns=["uber_code"] + names, chunksize=1000000))
code = wind.uber_code.to_numpy(dtype="int64") - 1
r, c = code // NCOLS, code % NCOLS
rows = []
for name in names:
    path = os.path.join(DATA, "CCMP/generated/yearly/ubergrid/ascii", name + ".txt")
    expected = ascii_grid.offset(ascii_grid.read_header(path), GRID)[0]
    a = pd.read_csv(path, sep=r"\s+", skiprows=6, header=None).to_numpy(dtype="float64")
    a[a == -9999] = np.nan
    o = wind[name].to_numpy(dtype="float64")

    def at(shift, step=1):
        rs, cs = r[::step] - shift, c[::step]
        ok = (rs >= 0) & (rs < a.shape[0]) & (cs < a.shape[1])
        v = np.full(len(rs), np.nan)
        v[ok] = a[rs[ok], cs[ok]]
        return v, o[::step]

    def score(shift, step=1):
        v, w = at(shift, step)
        both = ~np.isnan(v) & ~np.isnan(w)
        if both.sum() < 2:
            return dict(corr=np.nan, share_identical=np.nan, n_both=int(both.sum()))
        return dict(corr=np.corrcoef(v[both], w[both])[0, 1], n_both=int(both.sum()),
                    share_identical=np.isclose(v[both], w[both], rtol=1e-4, atol=1e-6).mean(),
                    mean_new=v[both].mean(), mean_old=w[both].mean(),
                    new_only=int((~np.isnan(v) & np.isnan(w)).sum()), old_only=int((np.isnan(v) & ~np.isnan(w)).sum()))

    quick = {shift: score(shift, 11)["corr"] for shift in range(-90, 91)}
    best = max(quick, key=lambda x: -2 if np.isnan(quick[x]) else quick[x])
    for label, shift in (("best", best), ("header", expected), ("production", 0)):
        rows.append(dict(variable=name, case=label, shift=shift, **score(shift)))
    print(name, "best shift %d, header says %d" % (best, expected), flush=True)
print(save(rows, "stage3_wind.csv").round(4).to_string(index=False))

# %% Finish
manifest.finish(sorted(glob.glob(os.path.join(OUT, "stage*.csv"))))
