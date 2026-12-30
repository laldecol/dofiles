# ---------------------------------------------------------------------------
# fire_grid.py
# Sums yearly MODIS fire tiles into 5 km cells, on the grid of the old Fire data.
# Standard library and numpy only.
#
# The grid: 1 km pixels with the cell size of the first tile (H00_V08), starting
# at the lower left corner of all tiles, summed in 5 x 5 blocks from that corner.
# A grid is a tuple (left, top, cell width, cell height, columns, rows).
# ---------------------------------------------------------------------------

import math
import numpy as np

BLOCK = 5


def read_remap(path):
    """Recoding file ("8 : 1" per line) as two lookup arrays: new value, and is it listed."""
    value, listed = np.zeros(256, dtype="uint8"), np.zeros(256, dtype=bool)
    with open(path) as f:
        for line in f:
            if line.strip():
                old, new = line.split(":")
                value[int(old)], listed[int(old)] = int(new), True
    return value, listed


def regrid(a, grid, target):
    """Nearest pixel of a at each pixel centre of the target grid, 0 outside a."""
    cols = np.floor((target[0] + (np.arange(target[4]) + 0.5) * target[2] - grid[0]) / grid[2]).astype("int64")
    rows = np.floor((grid[1] - target[1] + (np.arange(target[5]) + 0.5) * target[3]) / grid[3]).astype("int64")
    c, r = (cols >= 0) & (cols < a.shape[1]), (rows >= 0) & (rows < a.shape[0])
    out = np.zeros((target[5], target[4]), dtype=a.dtype)
    out[np.ix_(r, c)] = a[np.ix_(rows[r], cols[c])]
    return out


def _pixels(start, size, first, step, n):
    """1 km pixels whose centre is in a tile, and the tile pixel at each centre."""
    k = np.arange(max(0, int((first - start) / size) - 1), int((first + n * step - start) / size) + 2)
    pixel = np.floor((start + (k + 0.5) * size - first) / step).astype("int64")
    inside = (pixel >= 0) & (pixel < n)
    return k[inside], pixel[inside]


class Sum5k:
    """5 km sums of the tiles in grids (a dict of tile name: grid)."""

    def __init__(self, grids):
        self.cell = grids[min(grids)][2]
        self.left = min(g[0] for g in grids.values())
        self.bottom = min(g[1] - g[3] * g[5] for g in grids.values())
        right = max(g[0] + g[2] * g[4] for g in grids.values())
        top = max(g[1] for g in grids.values())
        self.size = BLOCK * self.cell
        shape = [math.ceil((length - 1e-9) / self.size) for length in (top - self.bottom, right - self.left)]
        self.total = np.zeros(shape, dtype="int32")     # first row is the bottom one
        self.valid = np.zeros(shape, dtype=bool)

    def add(self, a, has_data, grid):
        """Add one tile: its values and where they are not NoData."""
        left, top, dx, dy, ncols, nrows = grid
        cols, tile_cols = _pixels(self.left, self.cell, left, dx, ncols)
        rows, tile_rows = _pixels(self.bottom, self.cell, top - dy * nrows, dy, nrows)
        at = np.ix_(nrows - 1 - tile_rows, tile_cols)
        block_rows, r = np.unique(rows // BLOCK, return_index=True)
        block_cols, c = np.unique(cols // BLOCK, return_index=True)
        ok = has_data[at]
        blocks = np.ix_(block_rows, block_cols)
        self.total[blocks] += np.add.reduceat(np.add.reduceat(np.where(ok, a[at], 0).astype("int32"), r, axis=0), c, axis=1)
        self.valid[blocks] |= np.logical_or.reduceat(np.logical_or.reduceat(ok, r, axis=0), c, axis=1)

    def result(self, nodata=-9999):
        """Sums with the top row first, nodata where no tile has data."""
        return np.where(self.valid, self.total, nodata).astype("int32")[::-1]
