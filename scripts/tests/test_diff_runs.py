import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
sys.path.insert(0, SCRIPTS)
import diff_runs as dr  # noqa: E402

FX = os.path.join(HERE, "fixtures", "diff")
PREV, CURR, SPARSE = (os.path.join(FX, x) for x in ("prev", "curr", "prev_sparse"))


def radar(prev, curr, thr=3, sthr=5.0):
    return dr.diff(dr.load_run(prev), dr.load_run(curr), thr, sthr)


def find(items, company):
    return next(x for x in items if x["company"] == company)


class Categories(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.R = radar(PREV, CURR)

    def test_new_removed_buyers(self):
        self.assertEqual(self.R["new_buyers"], ["ExampleCo G"])
        self.assertEqual(self.R["removed_buyers"], ["ExampleCo F"])

    def test_rank_moves_threshold(self):
        names = [m["company"] for m in self.R["rank_moves"]]
        self.assertEqual(names, ["ExampleCo E"])  # A moved 1 place and -1 point, below thresholds
        e = self.R["rank_moves"][0]
        self.assertEqual((e["prev_rank"], e["curr_rank"], e["rank_change"]), (5, 1, 4))
        self.assertEqual(e["score_change"], 35)

    def test_dimension_changes_reported(self):
        ch = {c["dimension"]: c for c in self.R["rank_moves"][0]["dimension_changes"]}
        self.assertEqual(ch["strategy_fit"]["delta"], 2)
        self.assertEqual((ch["intent_signal"]["prev"], ch["intent_signal"]["curr"], ch["intent_signal"]["delta"]), (3, None, None))

    def test_lower_threshold_catches_more(self):
        R = radar(PREV, CURR, thr=1, sthr=100)
        self.assertEqual({m["company"] for m in R["rank_moves"]}, {"ExampleCo A", "ExampleCo B", "ExampleCo C", "ExampleCo D", "ExampleCo E"})

    def test_obesity_position(self):
        self.assertEqual(self.R["obesity_position_changes"], [{"company": "ExampleCo A", "prev": "entrant", "curr": "challenger"}])

    def test_pipeline(self):
        a = find(self.R["pipeline_changes"], "ExampleCo A")
        self.assertEqual([x["asset"] for x in a["new_assets"]], ["AX-4"])
        self.assertEqual([(x["asset"], x["prev_phase"], x["curr_phase"]) for x in a["phase_changes"]], [("AX-1", "Phase 2", "Phase 3")])
        self.assertEqual([(x["asset"], x["prev_phase"]) for x in a["newly_discontinued"]], [("AX-2", "Phase 1")])
        self.assertEqual([x["asset"] for x in a["removed_assets"]], ["AX-3"])
        self.assertEqual(len(self.R["pipeline_changes"]), 1)

    def test_signals_and_negatives(self):
        self.assertEqual([(s["company"], s["date"]) for s in self.R["new_signals"]], [("ExampleCo A", "2026-11-01")])
        self.assertEqual([(n["company"], n["factor"], n["severity"]) for n in self.R["new_negative_factors"]],
                         [("ExampleCo A", "brand new factor", 3)])

    def test_new_deals(self):
        self.assertEqual([d["id"] for d in self.R["new_deals"]], ["2026-11-exampleco-e-seller2"])
        self.assertEqual(self.R["new_deals"][0]["upfront_usd_m"], 250)
        self.assertEqual(self.R["new_deals"][0]["total_potential_usd_m"], 900)

    def test_landscape(self):
        L = self.R["competitive_landscape"]
        self.assertEqual([x["asset"] for x in L["added"]], ["Fake-3"])
        self.assertEqual([x["asset"] for x in L["removed"]], ["Fake-2"])
        self.assertEqual([(x["asset"], x["prev_phase"], x["curr_phase"]) for x in L["phase_changed"]], [("Fake-1", "Phase 2", "Phase 3")])

    def test_confidence_labels(self):
        self.assertEqual([(c["company"], c["prev"], c["curr"]) for c in self.R["confidence_changes"]],
                         [("ExampleCo E", "Medium", "High")])
        self.assertEqual(self.R["not_comparable"], {})


class Markdown(unittest.TestCase):
    def test_sections_and_content(self):
        md = dr.to_markdown(radar(PREV, CURR))
        for h in ("New and removed buyers", "Rank and score moves", "Obesity position changes", "Pipeline changes",
                  "New recent signals", "New or changed negative factors", "New deals", "Competitive landscape changes",
                  "Confidence label changes"):
            self.assertIn("## " + h, md)
        self.assertIn("ExampleCo E", md)
        self.assertIn("rank 5 -> 1 (+4)", md)
        self.assertIn("strategy_fit: 2 -> 4 (+2)", md)
        self.assertIn("intent_signal: 3 -> Unknown", md)
        self.assertIn("not calibrated deal probabilities", md)

    def test_none_when_identical(self):
        R = radar(CURR, CURR)
        md = dr.to_markdown(R)
        sections = md.split("## ")[1:]
        self.assertEqual(len(sections), 9)
        for s in sections:
            self.assertEqual(s.strip().splitlines()[-1], "none", s)

    def test_threshold_not_met_gives_none(self):
        md = dr.to_markdown(radar(PREV, CURR, thr=10, sthr=100))
        sec = md.split("## Rank and score moves")[1].split("## ")[0]
        self.assertIn("none", sec)


class SparsePrev(unittest.TestCase):
    def test_prev_with_only_buyers(self):
        R = radar(SPARSE, CURR)
        self.assertEqual(R["new_buyers"], ["ExampleCo G"])
        self.assertEqual(R["removed_buyers"], ["ExampleCo F"])
        self.assertEqual(R["obesity_position_changes"][0]["company"], "ExampleCo A")
        nc = R["not_comparable"]
        for k in ("rank_moves", "new_deals", "competitive_landscape", "confidence_changes"):
            self.assertIn(k, nc)
        self.assertEqual(R["new_deals"], [])
        md = dr.to_markdown(R)
        self.assertIn("Not comparable", md)

    def test_empty_prev_dir(self):
        with tempfile.TemporaryDirectory() as td:
            R = radar(td, CURR)
            self.assertIn("buyers", R["not_comparable"])
            self.assertEqual(R["new_buyers"], [])
            dr.to_markdown(R)


class Cli(unittest.TestCase):
    def test_cli(self):
        with tempfile.TemporaryDirectory() as td:
            md, js = os.path.join(td, "radar.md"), os.path.join(td, "radar.json")
            p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "diff_runs.py"), "--prev", PREV, "--curr", CURR,
                                "--out", md, "--json", js, "--rank-threshold", "3"], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            with open(md, encoding="utf-8") as fh:
                self.assertIn("# Opportunity Radar", fh.read())
            with open(js, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["new_buyers"], ["ExampleCo G"])

    def test_missing_dir(self):
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "diff_runs.py"), "--prev", "/nope_x", "--curr", CURR, "--out", "/tmp/x.md"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main()
