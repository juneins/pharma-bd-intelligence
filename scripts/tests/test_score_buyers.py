import copy
import csv
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
sys.path.insert(0, SCRIPTS)
import score_buyers as sb  # noqa: E402

def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def jload(path):
    return json.loads(read(path))


CFG = jload(os.path.join(SCRIPTS, "..", "config", "scoring.json"))
BUYERS = jload(os.path.join(HERE, "fixtures", "score_buyers.json"))
AS_OF = dt.date(2026, 12, 4)


def run(**kw):
    return sb.build_output(copy.deepcopy(kw.pop("buyers", BUYERS)), CFG, as_of=AS_OF, **kw)


def get(res, name):
    return next(b for b in res["buyers"] if b["company"] == name)


class RecencyMaths(unittest.TestCase):
    def test_full_date_buckets(self):
        f = lambda d: sb.recency_factor(d, CFG, AS_OF)
        self.assertEqual(f("2026-10-01"), 1.0)      # ~2 months
        self.assertEqual(f("2025-06-01"), 0.85)     # 551 days = 18.1 months
        self.assertEqual(f("2024-09-01"), 0.7)      # ~27 months
        self.assertEqual(f("2022-01-01"), 0.5)      # >36 months

    def test_partial_dates_mid_period(self):
        self.assertEqual(sb.parse_date("2026-06"), dt.date(2026, 6, 15))
        self.assertEqual(sb.parse_date("2024"), dt.date(2024, 7, 1))
        self.assertAlmostEqual(sb.age_months("2024", AS_OF), 886 / 30.4375, places=6)  # 29.1 months
        self.assertEqual(sb.recency_factor("2024", CFG, AS_OF), 0.7)
        self.assertEqual(sb.recency_factor("2026-06", CFG, AS_OF), 1.0)

    def test_unknown_and_garbage_dates(self):
        self.assertEqual(sb.recency_factor("unknown", CFG, AS_OF), 0.5)
        self.assertEqual(sb.recency_factor("not-a-date", CFG, AS_OF), 0.5)
        self.assertEqual(sb.recency_factor(None, CFG, AS_OF), 0.5)

    def test_future_date_not_negative(self):
        self.assertEqual(sb.age_months("2027-01-01", AS_OF), 0.0)
        self.assertEqual(sb.recency_factor("2027-01-01", CFG, AS_OF), 1.0)

    def test_tier_weight_times_recency(self):
        ev = {"source_type": "tier1_media", "date": "2025-06-01"}
        self.assertAlmostEqual(sb.evidence_strength(ev, CFG, AS_OF), 0.8 * 0.85)


class OpportunityMaths(unittest.TestCase):
    def test_alpha_renormalisation(self):
        # known weights .85; sum w*r/5 = .72 -> 100*.72/.85 = 84.7059
        a = get(run(), "ExampleCo Alpha")
        self.assertEqual(a["opportunity_score"], 84.71)
        self.assertEqual(a["coverage"], 0.85)
        self.assertEqual(a["unknown_dimensions"], ["tech_complementarity"])
        self.assertEqual(a["penalty_points"], 0)
        d = a["dimensions"]
        self.assertEqual(d["strategy_fit"]["weight"], round(0.20 / 0.85, 4))
        self.assertEqual(d["strategy_fit"]["contribution"], round(100 * 0.20 / 0.85 * 4 / 5, 2))
        self.assertEqual(d["tech_complementarity"]["score"], None)
        self.assertEqual(d["deal_history"]["n_evidence"], 2)
        total = sum(v["contribution"] for v in d.values())
        self.assertAlmostEqual(total, 84.71, places=1)
        self.assertAlmostEqual(sum(v["weight"] for v in d.values()), 1.0, places=3)

    def test_alpha_evidence_confidence(self):
        # all dims best=1.0 except deal_history best=0.8*0.85=0.68 (tier1 18 months beats 'other' fresh 0.4)
        # 100*(0.85 - 0.15*(1-0.68)) = 80.2 ; tech unknown contributes 0
        a = get(run(), "ExampleCo Alpha")
        self.assertEqual(a["evidence_confidence"], 80.2)
        self.assertEqual(a["confidence_label"], "High")

    def test_beta_penalty_cap(self):
        # all known (tech unknown): pre-penalty 100, penalty min(20, 4*6)=20 -> 80
        b = get(run(), "ExampleCo Beta")
        self.assertEqual(b["penalty_points"], 20)
        self.assertEqual(b["opportunity_score"], 80.0)
        self.assertIn("has_severity3_negative", b["flags"])

    def test_penalty_below_cap(self):
        buyers = copy.deepcopy(BUYERS)
        beta = next(b for b in buyers if b["company"] == "ExampleCo Beta")
        beta["negative_factors"] = [beta["negative_factors"][0]]  # severity 3 -> 12 points
        b = get(run(buyers=buyers), "ExampleCo Beta")
        self.assertEqual(b["penalty_points"], 12)
        self.assertEqual(b["opportunity_score"], 88.0)

    def test_map_coordinates(self):
        a = get(run(), "ExampleCo Alpha")["map"]
        # x: (.4*4+.4*5)/(.8) = 4.5 -> 90.0 (tech unknown dropped); y: (.7*4+.3*3)/1=3.7 -> 74.0
        self.assertEqual(a["x_fit"], 90.0)
        self.assertEqual(a["y_intent"], 74.0)
        self.assertEqual(a["bubble"], 5)
        d = get(run(), "ExampleCo Delta")["map"]
        self.assertEqual(d["bubble"], None)

    def test_map_none_when_no_component_known(self):
        buyers = [{"company": "ExampleCo Void", "ratings": {}}]
        r = run(buyers=buyers)["buyers"][0]
        self.assertIsNone(r["map"]["x_fit"])
        self.assertIsNone(r["map"]["y_intent"])
        self.assertIsNone(r["opportunity_score"])
        self.assertIsNone(r["rank"])
        self.assertEqual(r["coverage"], 0)


class RankingAndFlags(unittest.TestCase):
    def test_order_and_ranks(self):
        res = run()
        names = [b["company"] for b in res["buyers"]]
        self.assertEqual(names, ["ExampleCo Alpha", "ExampleCo Beta", "ExampleCo Gamma", "ExampleCo Delta"])
        self.assertEqual([b["rank"] for b in res["buyers"]], [1, 2, 3, None])
        self.assertEqual(res["meta"]["counts"], {"buyers": 4, "ranked": 3, "unranked": 1})

    def test_insufficient_coverage_and_score_without_evidence(self):
        d = get(run(), "ExampleCo Delta")
        self.assertIn("insufficient_coverage", d["flags"])
        self.assertIn("score_without_evidence", d["flags"])
        self.assertEqual(d["flag_details"]["score_without_evidence"], ["intent_signal"])
        self.assertEqual(d["coverage"], 0.2)
        self.assertIn("intent_signal", d["unknown_dimensions"])
        self.assertEqual(d["dimensions"]["intent_signal"]["score"], None)
        self.assertEqual(d["opportunity_score"], 60.0)  # strategy_fit 3 only: 100*.2*.6/.2

    def test_weak_signals_flag(self):
        g = get(run(), "ExampleCo Gamma")
        self.assertIn("weak_signals_only_but_intent_above_2", g["flags"])
        self.assertNotIn("weak_signals_only_but_intent_above_2", get(run(), "ExampleCo Alpha")["flags"])

    def test_clean_buyer_has_no_flags(self):
        self.assertEqual(get(run(), "ExampleCo Alpha")["flags"], [])

    def test_tie_break_confidence_then_name(self):
        def mk(name, date):
            ev = {"claim": "c", "url": "https://example.org/x", "source_type": "company_press_release", "date": date}
            return {"company": name, "ratings": {d: {"score": 3, "evidence": [ev]} for d in CFG["weights"] if d != "tech_complementarity"}}
        buyers = [mk("ExampleCo Zed", "2026-10-01"), mk("ExampleCo Old", "2022-01-01"), mk("ExampleCo Abe", "2026-10-01")]
        res = run(buyers=buyers)
        self.assertEqual([b["company"] for b in res["buyers"]], ["ExampleCo Abe", "ExampleCo Zed", "ExampleCo Old"])
        self.assertEqual(len({b["opportunity_score"] for b in res["buyers"]}), 1)
        self.assertGreater(res["buyers"][0]["evidence_confidence"], res["buyers"][2]["evidence_confidence"])


class ScenarioAndWeights(unittest.TestCase):
    def test_scenario_overlap_two(self):
        # Gamma wants both scenario attributes (2 of 2) -> rating 5; all known: .54 + .15 = 69.0;
        # without scenario 63.53
        self.assertEqual(get(run(), "ExampleCo Gamma")["opportunity_score"], 63.53)
        g = get(run(scenario=["oral_or_convenient_dosing", "muscle_preservation"]), "ExampleCo Gamma")
        t = g["dimensions"]["tech_complementarity"]
        self.assertEqual(t["score"], 5)
        self.assertEqual(t["source"], "scenario")
        self.assertEqual(t["n_evidence"], 2)
        self.assertEqual(g["opportunity_score"], 69.0)
        # one of two scenario attributes matched -> rating 4 -> .54 + .15*.8 = 66.0
        h = get(run(scenario=["oral_or_convenient_dosing", "efficacy"]), "ExampleCo Gamma")
        self.assertEqual(h["dimensions"]["tech_complementarity"]["score"], 4)
        self.assertEqual(h["opportunity_score"], 66.0)
        self.assertEqual(g["coverage"], 1.0)
        self.assertEqual(g["unknown_dimensions"], [])

    def test_scenario_all_three_matched_is_five(self):
        g = get(run(scenario=["oral_or_convenient_dosing", "muscle_preservation", "low_cogs"]), "ExampleCo Gamma")
        self.assertEqual(g["dimensions"]["tech_complementarity"]["score"], 5)
        self.assertEqual(g["opportunity_score"], 69.0)

    def test_tag_without_evidence_does_not_count(self):
        g = get(run(scenario=["adherence"]), "ExampleCo Gamma")
        self.assertEqual(g["dimensions"]["tech_complementarity"]["score"], 1)  # stated needs miss the scenario

    def test_scenario_zero_overlap(self):
        # Alpha has no evidenced need_tags: its needs are Unknown, so the scenario leaves
        # tech_complementarity Unknown and the score equals the base case.
        a = get(run(scenario=["efficacy"]), "ExampleCo Alpha")
        base = get(run(), "ExampleCo Alpha")
        self.assertIsNone(a["dimensions"]["tech_complementarity"]["score"])
        self.assertEqual(a["opportunity_score"], base["opportunity_score"])
        self.assertEqual(a["dimensions"]["tech_complementarity"]["n_evidence"], 0)
        # Gamma has evidenced needs that miss the scenario: that is a known poor fit (rating 1).
        g = get(run(scenario=["adherence"]), "ExampleCo Gamma")
        self.assertEqual(g["dimensions"]["tech_complementarity"]["score"], 1)

    def test_scenario_confidence_uses_need_tag_evidence(self):
        g_no = get(run(), "ExampleCo Gamma")["evidence_confidence"]
        g_sc = get(run(scenario=["oral_or_convenient_dosing", "muscle_preservation"]), "ExampleCo Gamma")["evidence_confidence"]
        self.assertAlmostEqual(g_sc - g_no, 15.0, places=1)  # tech weight .15 x best 1.0

    def test_scenario_meta_and_bad_tag(self):
        res = run(scenario=["muscle_preservation", "oral_or_convenient_dosing"])
        self.assertEqual(res["meta"]["scenario"], ["muscle_preservation", "oral_or_convenient_dosing"])
        with self.assertRaises(sb.InputError):
            run(scenario=["not_a_tag"])

    def test_inline_weights_renormalised(self):
        res = run(inline={"strategy_fit": 0.4})
        w = res["meta"]["weights"]
        self.assertAlmostEqual(sum(w.values()), 1.0, places=5)
        self.assertAlmostEqual(w["strategy_fit"], 0.4 / 1.2, places=5)
        self.assertAlmostEqual(w["pipeline_gap"], 0.2 / 1.2, places=5)

    def test_preset(self):
        res = run(preset="asset_acquisition")
        self.assertEqual(res["meta"]["preset"], "asset_acquisition")
        self.assertEqual(res["meta"]["weights"]["commercial_reach"], 0.0)
        self.assertEqual(res["meta"]["weights"]["financial_capacity"], 0.2)
        with self.assertRaises(sb.InputError):
            run(preset="nope")

    def test_parse_inline(self):
        self.assertEqual(sb.parse_inline_weights("strategy_fit=0.25, pipeline_gap=0.1", CFG), {"strategy_fit": 0.25, "pipeline_gap": 0.1})
        with self.assertRaises(sb.InputError):
            sb.parse_inline_weights("bogus=1", CFG)
        with self.assertRaises(sb.InputError):
            sb.parse_inline_weights("strategy_fit", CFG)

    def test_meta_contents(self):
        m = run()["meta"]
        self.assertEqual(m["config_version"], "1.0")
        self.assertEqual(m["as_of"], "2026-12-04")
        self.assertEqual(m["disclaimer"], "Scores are relative opportunity rankings, not calibrated deal probabilities.")


class CLI(unittest.TestCase):
    def test_cli_roundtrip_and_csv(self):
        with tempfile.TemporaryDirectory() as td:
            out, cs = os.path.join(td, "s.json"), os.path.join(td, "s.csv")
            p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "score_buyers.py"), "--buyers",
                                os.path.join(HERE, "fixtures", "score_buyers.json"), "--out", out, "--csv", cs,
                                "--as-of", "2026-12-04", "--scenario", "oral_or_convenient_dosing,muscle_preservation",
                                "--weights", "strategy_fit=0.3"], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            data = jload(out)
            self.assertEqual(data["buyers"][0]["rank"], 1)
            self.assertAlmostEqual(sum(data["meta"]["weights"].values()), 1.0, places=5)
            rows = list(csv.DictReader(read(cs).splitlines()))
            self.assertEqual(len(rows), 4)
            self.assertEqual(rows[-1]["rank"], "")
            first = read(out)
            subprocess.run([sys.executable, os.path.join(SCRIPTS, "score_buyers.py"), "--buyers",
                            os.path.join(HERE, "fixtures", "score_buyers.json"), "--out", out, "--as-of", "2026-12-04",
                            "--scenario", "oral_or_convenient_dosing,muscle_preservation", "--weights", "strategy_fit=0.3"])
            self.assertEqual(first, read(out))  # deterministic

    def test_cli_errors(self):
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "score_buyers.py"), "--buyers", "/nonexistent.json", "--out", "/tmp/x.json"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)



class TestGenericBasisCap(unittest.TestCase):
    """Buyers whose evidence is only about generics are capped when the asset is innovative."""

    def _buyer(self):
        ev = [{"claim": "c", "url": "https://example.com/a", "title": "t", "source_type": "company_press_release", "date": "2026-06-01", "strength": "medium"}]
        r = lambda s: {"score": s, "rationale": "r", "evidence": ev}
        return {"company": "ExampleCo Generics", "evidence_basis": "generic_or_biosimilar",
                "ratings": {"strategy_fit": r(4), "pipeline_gap": r(5), "tech_complementarity": {"score": None, "evidence": []},
                            "deal_history": r(4), "intent_signal": r(4), "financial_capacity": r(3), "commercial_reach": r(3)},
                "negative_factors": []}

    def _cfg(self, kind):
        import json, pathlib
        cfg = json.loads((pathlib.Path(__file__).resolve().parents[2] / "config" / "scoring.json").read_text(encoding="utf-8"))
        cfg["_asset_kind"] = kind
        return cfg

    def test_caps_apply_for_innovative_asset(self):
        import datetime, importlib
        sb = importlib.import_module("score_buyers")
        cfg = self._cfg("innovative")
        out = sb.score_buyer(self._buyer(), cfg, sb.final_weights(cfg), None, datetime.date(2026, 12, 4))
        d = out["dimensions"]
        self.assertEqual((d["strategy_fit"]["score"], d["pipeline_gap"]["score"], d["deal_history"]["score"], d["intent_signal"]["score"]), (3, 3, 3, 2))
        self.assertEqual(d["pipeline_gap"]["capped_from"], 5)
        self.assertIn("capped_generic_basis", out["flags"])
        # (0.20*3 + 0.20*3 + 0.15*3 + 0.15*2 + 0.10*3 + 0.05*3) / 5 / 0.85 * 100 = 56.47
        self.assertAlmostEqual(out["opportunity_score"], 56.47, places=2)

    def test_no_caps_for_generic_asset(self):
        import datetime, importlib
        sb = importlib.import_module("score_buyers")
        cfg = self._cfg("generic")
        out = sb.score_buyer(self._buyer(), cfg, sb.final_weights(cfg), None, datetime.date(2026, 12, 4))
        self.assertEqual(out["dimensions"]["pipeline_gap"]["score"], 5)
        self.assertNotIn("capped_generic_basis", out["flags"])

if __name__ == "__main__":
    unittest.main()
