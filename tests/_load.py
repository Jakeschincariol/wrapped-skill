"""Load a tool from a skill folder (the folder names have hyphens)."""

import importlib.util
import os
import shutil
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "fixtures")
WRAPPED = os.path.join(FIX, "wrapped")
TZ = "-05:00"


def load(folder, name):
    path = os.path.join(ROOT, folder, name + ".py")
    spec = importlib.util.spec_from_file_location("wrapped_" + name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def workdir(testcase):
    """A temp copy of tests/fixtures/wrapped (removed after the test). Returns its path."""
    tmp = tempfile.mkdtemp(prefix="wrapped-test-")
    dst = os.path.join(tmp, "wrapped")
    shutil.copytree(WRAPPED, dst)
    testcase.addCleanup(shutil.rmtree, tmp, True)
    return dst
