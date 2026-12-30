# ---------------------------------------------------------------------------
# run_rebuild_tests.py
# Runs the tests to pass before rebuilding the data, one after the other.
# Run in VS Code with the ArcGIS Pro Python. Production is only read.
# ---------------------------------------------------------------------------

import os, subprocess, sys, time

TESTS = ["test_lulc_fire.py",   # land use and density, 2005, 2010 and 2012
         "test_fire_5k.py"]     # Fire on every tile, 2000 and 2015

HERE = os.path.dirname(os.path.abspath(__file__))
results = []
for test in TESTS:
    print("\n===== %s, started %s =====" % (test, time.strftime("%H:%M")), flush=True)
    code = subprocess.call([sys.executable, "-u", os.path.join(HERE, test)], cwd=HERE)
    results.append("%s: %s" % (test, "ran to the end" if code == 0 else "stopped with an error"))
print("\n===== Finished %s =====\n%s" % (time.strftime("%H:%M"), "\n".join(results)))
