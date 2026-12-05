# TEMPORARY diagnostic, removed before review: shows the runner's real bq layout.
import os, shutil, unittest
from pathlib import Path


class Probe(unittest.TestCase):
    def test_probe(self):
        binary = shutil.which("bq")
        print("\nPROBE bq:", binary)
        if binary and os.name == "nt":
            path = Path(binary)
            print("PROBE bootstrapping exists:", (path.parent / "bootstrapping" / "bq.py").exists())
            print("PROBE bundled:", list((path.parent.parent / "platform").glob("bundledpython*")))
            print("PROBE cmd tail:\n" + "\n".join(path.read_text(errors="replace").splitlines()[-40:]))
