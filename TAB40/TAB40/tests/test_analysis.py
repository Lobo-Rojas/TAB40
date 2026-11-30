import subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "analysis"))
import g_by_valence as g


def row(pid, cond, it, E, valence=None):
    return {"pid": pid, "trial": 1, "cond": cond, "it": it, "E": E, "rec": {"evidence_valence": valence}}


class GByValenceTests(unittest.TestCase):
    def synthetic(self):
        rows = []
        for i in range(12):
            pid = f"B{i + 1:02d}"
            rows += [row(pid, "C1", "initial", 1), row(pid, "C1", "followup", 1)]                  # reflection: no change
            if i % 2 == 0:                                                                          # supports: E rises 1 -> 2
                rows += [row(pid, "C2", "initial", 1), row(pid, "C2", "followup", 2, "supports")]
            else:                                                                                   # refutes: oracle-based E falls 2 -> 1
                rows += [row(pid, "C2", "initial", 2), row(pid, "C2", "followup", 1, "refutes")]
        return rows

    def test_pooled_g_hides_the_split_that_the_script_recovers(self):
        res = g.g_by_valence(self.synthetic(), seed=1, n_boot=500)
        self.assertEqual(res["n_supports"], 6); self.assertEqual(res["n_refutes"], 6)
        self.assertAlmostEqual(res["G_supports"][0], 1.0)       # evidence raises E when it supports the gold schema
        self.assertAlmostEqual(res["G_refutes"][0], -1.0)       # and lowers oracle-based E when it refutes it
        self.assertGreater(res["G_supports"][1], 0)             # CI excludes zero in both directions
        self.assertLess(res["G_refutes"][2], 0)


class PowerScriptTests(unittest.TestCase):
    def test_power_script_runs_and_is_monotone(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "p.csv"
            p = subprocess.run([sys.executable, str(ROOT / "analysis" / "power_analysis.py"), "--sims", "300", "--out", str(out)], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            import csv
            vb = [r for r in csv.DictReader(out.open()) if r["analysis"] == "V_B"]
            high = [float(r["P_high"]) for r in vb]
            self.assertEqual(high, sorted(high))                # more true bridging, more 'high' verdicts


if __name__ == "__main__":
    unittest.main()
