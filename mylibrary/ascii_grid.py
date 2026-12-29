# ---------------------------------------------------------------------------
# ascii_grid.py
# Places an Arc ASCII grid on the ubergrid using its header, so a raster that
# covers only part of the ubergrid still gets the right uber_codes.
#
# Standard library only. Import as a top-level module (the mylibrary package
# imports arcpy).
# ---------------------------------------------------------------------------

import os

HEADER_KEYS = ("ncols", "nrows", "xllcorner", "yllcorner", "cellsize", "nodata_value")
NODATA = "-9999"


def read_settings(path):
    """Ubergrid settings from data/projections/generated/settings.txt."""
    with open(path) as f:
        lines = [l.strip() for l in f if l.strip()]
    s = dict(zip(lines[0::2], lines[1::2]))
    return {"top": float(s["TOP"]), "left": float(s["LEFT"]), "cellsize": float(s["CELLSIZEX"]),
            "ncols": int(s["COLUMNCOUNT"]), "nrows": int(s["ROWCOUNT"])}


def read_header(path):
    """Header of an ASCII grid, with lower-case keys."""
    h = {}
    with open(path) as f:
        for _ in HEADER_KEYS:
            parts = f.readline().split()
            if len(parts) != 2 or parts[0].lower() not in HEADER_KEYS:
                raise ValueError("Unexpected header line in %s: %s" % (path, " ".join(parts)[:80]))
            h[parts[0].lower()] = parts[1]
    return {"ncols": int(h["ncols"]), "nrows": int(h["nrows"]),
            "left": float(h["xllcorner"]), "bottom": float(h["yllcorner"]),
            "cellsize": float(h["cellsize"]), "nodata": h["nodata_value"]}


def offset(header, grid):
    """Rows and columns between the ubergrid's top left corner and the raster's.

    Returns (rows, cols, misfit). misfit is the distance to the nearest whole
    cell, as a share of a cell.
    """
    cell = grid["cellsize"]
    if abs(header["cellsize"] - cell) * max(header["ncols"], header["nrows"]) > 0.1 * cell:
        raise ValueError("Cell size %s differs from the ubergrid's %s" % (header["cellsize"], cell))
    top = header["bottom"] + header["nrows"] * header["cellsize"]
    rows = (grid["top"] - top) / cell
    cols = (header["left"] - grid["left"]) / cell
    misfit = max(abs(rows - round(rows)), abs(cols - round(cols)))
    return round(rows), round(cols), misfit


def ascii_to_table(asciipath, tablepath, grid):
    """Write one "uber_code value" line per ubergrid cell, in order.

    Cells the raster does not cover are written as -9999. Returns offset().
    """
    header = read_header(asciipath)
    row0, col0, misfit = offset(header, grid)
    nrows, ncols = grid["nrows"], grid["ncols"]
    empty = [NODATA] * ncols

    # The table is renamed into place only when complete.
    partial = tablepath + ".partial"
    with open(asciipath) as src, open(partial, "w") as out:
        for _ in HEADER_KEYS:
            next(src)

        def write(row, values):
            first = row * ncols + 1
            out.write("".join("%d %s\n" % (first + j, v) for j, v in enumerate(values)))

        for row in range(max(0, min(row0, nrows))):
            write(row, empty)
        for i in range(header["nrows"]):
            values = next(src, "").split()
            if len(values) != header["ncols"]:
                raise ValueError("%s: row %d has %d values, expected %d"
                                 % (asciipath, i + 1, len(values), header["ncols"]))
            row = row0 + i
            if 0 <= row < nrows:
                values = [NODATA] * max(0, col0) + values[max(0, -col0):]
                write(row, (values + empty)[:ncols])
        for row in range(max(0, row0 + header["nrows"]), nrows):
            write(row, empty)
    os.replace(partial, tablepath)
    return row0, col0, misfit
