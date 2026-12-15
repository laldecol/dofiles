# ---------------------------------------------------------------------------
# inspect_daily_inputs.py
# Were the daily AOD files changed since the 2021 run (dofiles#47)? Lists
# every folder under MODIS_AOD/source with file counts, extensions, size and
# modified-date range, and per year the count and dates of the 3K Terra daily
# tifs. Prints only, writes nothing. Standard library only, run from VS Code.
# ---------------------------------------------------------------------------

import collections, datetime, os, re

SOURCE = r"S:\particulates\data_processing\data\MODIS_AOD\source"
OLD_RUN = datetime.datetime(2021, 7, 12)  # date of the old analyze_me_land_mod5.dta


def day(ts):
    return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")


# %% 1. Every folder under source
for folder, dirs, files in os.walk(SOURCE):
    if not files:
        continue
    stats = [os.stat(os.path.join(folder, f)) for f in files]
    exts = collections.Counter(os.path.splitext(f)[1].lower() for f in files)
    mt = [s.st_mtime for s in stats]
    print(folder)
    print("   %d files %s, %.1f GB, modified %s to %s" % (
        len(files), dict(exts), sum(s.st_size for s in stats) / 1e9, day(min(mt)), day(max(mt))))
    print("   e.g. " + ", ".join(sorted(files)[:3]))

# %% 2. 3K Terra daily tifs by year
daily = os.path.join(SOURCE, "daily")
by_year = collections.defaultdict(list)
for f in os.listdir(daily):
    m = re.match(r"3K_Terra_(\d{4})_\d\d_\d\d\.tif$", f)
    if m:
        by_year[m.group(1)].append(os.stat(os.path.join(daily, f)))
print("\nyear  days  modified from - to         newer than the 2021 run   created from - to")
for y in sorted(by_year):
    st = by_year[y]
    mt = [s.st_mtime for s in st]
    ct = [s.st_ctime for s in st]
    newer = sum(t > OLD_RUN.timestamp() for t in mt)
    print("%s  %4d  %s - %s   %4d                      %s - %s" % (
        y, len(st), day(min(mt)), day(max(mt)), newer, day(min(ct)), day(max(ct))))
# Days modified after the 2021 run were rewritten since then and may differ
# from what the old Terra was built from.
