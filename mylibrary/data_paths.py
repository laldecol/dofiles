# ---------------------------------------------------------------------------
# data_paths.py
# Resolves data folders for pipeline stages, so a stage can write to a sandbox
# instead of S:\particulates\data_processing\data.
#
# The sandbox is set with the PARTICULATES_DATA_ROOT environment variable (or
# set_root()). Without it, every path resolves to production as before.
# Folders under a "source" directory always resolve to production (read-only).
#
# Standard library only; import as a top-level module (the mylibrary package
# imports arcpy):
#     sys.path.insert(0, r"...\dofiles\mylibrary"); import data_paths
# ---------------------------------------------------------------------------

import os

ENV_VAR = "PARTICULATES_DATA_ROOT"
DOFILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROD_DATA = os.path.normpath(os.path.join(DOFILES, "..", "..", "data"))
_PREFIX = os.path.normpath("../../../data")


def _same_or_inside(path, parent):
    path = os.path.normcase(os.path.abspath(path))
    parent = os.path.normcase(os.path.abspath(parent))
    return path == parent or path.startswith(parent + os.sep)


def data_root():
    """Sandbox root if set, else the production data folder."""
    root = os.environ.get(ENV_VAR, "").strip()
    return os.path.normpath(os.path.abspath(root)) if root else PROD_DATA


def is_sandbox():
    return data_root() != PROD_DATA


def set_root(root):
    """Point this process and its child processes at a sandbox root."""
    if not root:
        return
    if _same_or_inside(root, PROD_DATA):
        raise ValueError("Sandbox root must be outside the production data folder: %s" % root)
    os.makedirs(root, exist_ok=True)
    os.environ[ENV_VAR] = os.path.abspath(root)


def resolve(path):
    """Map a data path to an absolute path in the active root.

    Accepts the pipeline's usual form ("..\\..\\..\\data\\MODIS_AOD\\generated\\yearly")
    or a path relative to the data folder ("MODIS_AOD\\generated\\yearly").
    Absolute paths are returned unchanged.
    """
    p = os.path.normpath(path.replace("\\", os.sep).replace("/", os.sep))
    if os.path.isabs(p):
        return p
    if p == _PREFIX or p.startswith(_PREFIX + os.sep):
        p = p[len(_PREFIX):].lstrip(os.sep)
    root = PROD_DATA if "source" in p.split(os.sep) else data_root()
    return os.path.join(root, p)


def temp_dir(stage):
    """Folder for a stage's worker logs and scratch files: <data root>/temp/<stage>.

    Keeps temporary files out of the dofiles repo. In a sandbox run this is
    inside the sandbox, otherwise inside the production data folder.
    """
    d = os.path.join(data_root(), "temp", stage)
    os.makedirs(d, exist_ok=True)
    return d
