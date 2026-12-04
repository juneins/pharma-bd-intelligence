"""Tests for scripts/backtest.py. All company names are synthetic fixtures."""

import datetime as dt
import io
import json
import math
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import backtest as bt  # noqa: E402

FIX = os.path.join(HERE, "fixtures")


def fx(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as fh:
        return json.load(fh)


def run(attention=True, k=2, n_boot=200, seed=7, buyers=True):
    return bt.run_backtest(
        fx("backtest_deals.json"), fx("backtest_universe.json"), fx("backtest_pipeline.json"),
        fx("backtest_buyers.json") if buyers else None,
        fx("backtest_attention.json") if attention else None,
        ["obesity"], dt.date(2019, 1, 1), dt.date(2026, 12, 31), k, n_boot, seed)


def by_id(res, deal_id):
    return next(r for r in res["per_deal"] if r["id"] == deal_id)


A_SAT = math.log(4) / math.log(11)  # activity for n_trials = 3


class TestRankingPrimitives(unittest.TestCase):
    def test_average_ranks_ties(self):
        r = bt.average_ranks({"x": 3.0, "y": 3.0, "z": 1.0, "w": 5.0})
        self.assertEqual(r, {"w": 1.0, "x": 2.5, "y": 2.5, "z": 4.0})

    def test_missing_ranks_last_and_tied(self):
        r = bt.average_ranks({"x": bt.MISSING_SCORE, "y": bt.MISSING_SCORE, "z": 0.0})
        self.assertEqual(r, {"z": 1.0, "x": 2.5, "y": 2.5})

    def test_expected_hit_and_rr_under_ties(self):
        # 1 better, 3 tied (positions 2..4), k = 2 -> 1/3 chance of landing at position 2
        self.assertAlmostEqual(bt.expected_hit(1, 3, 2), 1 / 3)
        self.assertAlmostEqual(bt.expected_rr(1, 3), (1 / 2 + 1 / 3 + 1 / 4) / 3)
        self.assertEqual(bt.expected_hit(0, 1, 1), 1.0)
        self.assertEqual(bt.expected_hit(5, 1, 3), 0.0)

    def test_all_tied_equals_random(self):
        n, k = 7, 3
        self.assertAlmostEqual(bt.expected_hit(0, n, k), k / n)
        self.assertAlmostEqual(bt.expected_rr(0, n), sum(1 / i for i in range(1, n + 1)) / n)

    def test_percentile_scores(self):
        p = bt.percentile_scores({"a": 9, "b": 5, "c": 5, "d": 1})
        self.assertEqual(p, {"a": 1.0, "b": 0.5, "c": 0.5, "d": 0.0})

    def test_gap_score(self):
        self.assertEqual(bt.gap_score(0, 0), 0.25)
        self.assertAlmostEqual(bt.gap_score(3, 0), A_SAT + 0.25)
        self.assertAlmostEqual(bt.gap_score(3, 1), A_SAT * 0.4 + 0.25)
        self.assertAlmostEqual(bt.gap_score(50, 0), 1.25)  # activity saturates at 10 trials

    def test_phase_normalisation(self):
        self.assertEqual(bt.normalise_phase("PHASE2|PHASE3"), "PHASE3")
        self.assertEqual(bt.normalise_phase("PHASE1|PHASE2"), "PHASE2")
        self.assertEqual(bt.normalise_phase("NA"), "NA")


class TestPointInTimeGuard(unittest.TestCase):
    def setUp(self):
        self.g = bt.PointInTimeGuard(dt.date(2021, 5, 1), "deal-x")

    def test_year_guard(self):
        self.assertEqual(self.g.check_year(2020), 2020)
        with self.assertRaises(bt.LookaheadError):
            self.g.check_year(2021)  # same-year aggregate could post-date the deal
        with self.assertRaises(bt.LookaheadError):
            self.g.check_year(2024)

    def test_event_guard(self):
        self.g.check_event(dt.date(2021, 4, 30), "other")
        with self.assertRaises(bt.LookaheadError):
            self.g.check_event(dt.date(2021, 5, 1), "same-day")
        with self.assertRaises(bt.LookaheadError):
            self.g.check_event(dt.date(2019, 1, 1), "deal-x")  # the deal itself

    def test_deal_preference_rejects_later_history(self):
        later = [{"id": "later", "buyer_canon": "ExampleCo A", "date_obj": dt.date(2022, 1, 1)}]
        with self.assertRaises(bt.LookaheadError):
            bt.deal_preference("ExampleCo A", later, self.g)

    def test_feature_reads_go_through_guard(self):
        bt.pipeline_features({"by_year_phase": {"2021": {"PHASE3": 9}}}, self.g)
        self.assertEqual(self.g.reads, bt.PIPELINE_WINDOW_YEARS)
        pf = bt.pipeline_features({"by_year_phase": {"2021": {"PHASE3": 9}}},
                                  bt.PointInTimeGuard(dt.date(2021, 5, 1)))
        self.assertEqual(pf["n_trials"], 0)  # same-year trials are invisible
        self.assertEqual(pf["late_stage"], 0)

    def test_attention_ignores_deal_year(self):
        g = bt.PointInTimeGuard(dt.date(2021, 5, 1))
        self.assertEqual(bt.attention_feature({"2018": 2, "2020": 1, "2021": 1000}, g), 3.0)
        self.assertIsNone(bt.attention_feature(None, g))


class TestLeaveOneOut(unittest.TestCase):
    def test_prior_history_excludes_self_and_same_day(self):
        u = bt.Universe(fx("backtest_universe.json"))
        deals = bt.prepare_deals([
            {"id": "t", "date": "2021-05-01", "buyer": "ExampleCo A", "area": "obesity"},
            {"id": "t", "date": "2020-01-01", "buyer": "ExampleCo A", "area": "obesity"},
            {"id": "same", "date": "2021-05-01", "buyer": "ExampleCo B", "area": "obesity"},
            {"id": "old", "date": "2020-01-01", "buyer": "ExampleCo C", "area": "mash"},
            {"id": "nonmet", "date": "2020-01-01", "buyer": "ExampleCo D", "area": "oncology"},
        ], u)
        hist = bt.prior_history(deals, deals[0])
        self.assertEqual([h["id"] for h in hist], ["old"])

    def test_m3_score_of_buyer_uses_only_earlier_deals(self):
        res = run()
        d2 = by_id(res, "d2-a-tinyy")
        age = (dt.date(2021, 5, 1) - dt.date(2018, 6, 1)).days / 365.25
        self.assertAlmostEqual(d2["buyer_features"]["prior_deal_score"], round(math.exp(-age / 3), 4))
        self.assertEqual(d2["buyer_features"]["n_prior_deals_as_buyer"], 1)
        d1 = by_id(res, "d1-b-e")
        self.assertEqual(d1["buyer_features"]["n_prior_deals_as_buyer"], 0)


class TestHandComputed(unittest.TestCase):
    """Fixture: d1 2020-03-01 B buys from E (E excluded); d2 2021-05-01 A buys (alias name)."""

    @classmethod
    def setUpClass(cls):
        cls.res = run(attention=True, k=2)
        cls.res_na = run(attention=False, k=2)

    def test_filters_and_exclusions(self):
        m = self.res["meta"]
        self.assertEqual(m["n_deals_evaluated"], 2)
        self.assertEqual(m["excluded_by_reason"], {"area_not_selected": 1, "buyer_not_in_universe": 1,
                                                  "date_outside_window": 1})
        self.assertEqual(m["out_of_universe_buyers"], {"Outsider Pharma": 1})
        self.assertEqual(m["universe_size"], 5)

    def test_seller_removed_from_candidates(self):
        d1 = by_id(self.res, "d1-b-e")
        self.assertEqual(d1["n_candidates"], 4)
        self.assertEqual(d1["excluded_candidates"], ["ExampleCo E"])
        self.assertEqual(by_id(self.res, "d2-a-tinyy")["n_candidates"], 5)

    def test_ranks_deal1(self):
        r = by_id(self.res, "d1-b-e")["ranks"]
        self.assertEqual(r["M0_size"], 2.0)          # A 50 > B 30 > C 10 > D 5
        self.assertEqual(r["M1_attention"], 1.0)     # B 15 > A 3 > C 2 > D missing
        self.assertEqual(r["M2_pipeline_gap"], 1.0)  # B 0.828 > A 0.481 > C = D 0.25
        self.assertEqual(r["M3_deal_preference"], 3.0)  # A > (B = C = D = 0) -> avg of 2..4
        rn = by_id(self.res_na, "d1-b-e")["ranks"]
        self.assertEqual(rn["M4_multi_signal"], 2.0)  # A .889 > B .667 > C .278 > D .167

    def test_ranks_deal2(self):
        r = by_id(self.res, "d2-a-tinyy")["ranks"]
        self.assertEqual(r["M0_size"], 1.0)            # buyers.json revenue overrides universe
        self.assertEqual(r["M1_attention"], 2.0)       # 2021 value 1000 for E must not be read
        self.assertEqual(r["M2_pipeline_gap"], 3.0)    # C (2020) 0.997 > B 0.828 > A 0.481
        self.assertEqual(r["M3_deal_preference"], 2.0)  # B's 2020 deal decays less than A's 2018

    def test_metrics_m0(self):
        mm = self.res_na["metrics"]["all_deals"]["models"]["M0_size"]
        self.assertEqual(mm["recall_at_k"]["estimate"], 1.0)
        self.assertEqual(mm["precision_at_k_lower_bound"]["estimate"], 0.5)
        self.assertEqual(mm["mrr"]["estimate"], 0.75)
        self.assertEqual(mm["mean_rank"]["estimate"], 1.5)

    def test_metrics_m3_ties(self):
        mm = self.res_na["metrics"]["all_deals"]["models"]["M3_deal_preference"]
        # d1: better 1, tied 3 -> hit 1/3, rr 13/36 ; d2: rank 2 -> hit 1, rr 1/2
        self.assertAlmostEqual(mm["recall_at_k"]["estimate"], round((1 / 3 + 1) / 2, 4))
        self.assertAlmostEqual(mm["mrr"]["estimate"], round((13 / 36 + 0.5) / 2, 4))
        self.assertAlmostEqual(mm["lift_recall_vs_M0"]["estimate"], round((1 / 3 + 1) / 2, 4))

    def test_random_analytic(self):
        rr = self.res_na["metrics"]["all_deals"]["models"]["R_random"]
        self.assertAlmostEqual(rr["recall_at_k"]["estimate"], round((2 / 4 + 2 / 5) / 2, 4))
        h4 = sum(1 / i for i in range(1, 5)) / 4
        h5 = sum(1 / i for i in range(1, 6)) / 5
        self.assertAlmostEqual(rr["mrr"]["estimate"], round((h4 + h5) / 2, 4))
        self.assertEqual(rr["mean_rank"]["estimate"], 2.75)

    def test_category_leader_breakdown(self):
        # no fixture buyer is a category leader -> same n
        self.assertEqual(self.res["metrics"]["excluding_category_leaders_as_buyers"]["n_deals"], 2)


class TestWithoutAttention(unittest.TestCase):
    def test_m1_not_evaluable(self):
        res = run(attention=False)
        m = res["meta"]
        self.assertIn("M1_attention", m["models_not_evaluable"])
        self.assertNotIn("M1_attention", m["m4_components"])
        self.assertNotIn("M4_no_attention", res["per_deal"][0]["ranks"])
        self.assertFalse(res["ablation"]["evaluable"])
        self.assertTrue(any("anonymous aggregates" in c for c in res["caveats"]))

    def test_with_attention_has_ablation(self):
        res = run(attention=True)
        self.assertTrue(res["ablation"]["evaluable"])
        self.assertIn("delta_mrr", res["ablation"])
        self.assertIn("M1_attention", res["meta"]["m4_components"])

    def test_no_size_data(self):
        res = run(attention=False, buyers=False)
        # universe still has revenue for ExampleCo A, so M0 stays evaluable with others missing
        self.assertIn("M0_size", res["meta"]["m4_components"])
        self.assertEqual(res["meta"]["revenue_coverage"]["missing"], 4)


class TestBootstrap(unittest.TestCase):
    def test_deterministic_with_seed(self):
        a = run(seed=11, n_boot=300)
        b = run(seed=11, n_boot=300)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_seed_changes_indices(self):
        self.assertEqual(bt.bootstrap_indices(5, 20, 1), bt.bootstrap_indices(5, 20, 1))
        self.assertNotEqual(bt.bootstrap_indices(5, 20, 1), bt.bootstrap_indices(5, 20, 2))

    def test_ci_brackets_estimate_for_mean(self):
        xs = [0.0, 1.0, 1.0, 0.0, 1.0, 1.0, 0.0, 1.0]
        boots = bt.bootstrap_indices(len(xs), 500, 7)
        ci = bt.stat_ci(bt.mean_fn(xs), len(xs), boots)
        self.assertLessEqual(ci["ci95"][0], ci["estimate"])
        self.assertGreaterEqual(ci["ci95"][1], ci["estimate"])


class TestCLI(unittest.TestCase):
    def _run(self, extra):
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "r.json")
            md = os.path.join(td, "r.md")
            argv = ["--deals", os.path.join(FIX, "backtest_deals.json"),
                    "--universe", os.path.join(FIX, "backtest_universe.json"),
                    "--pipeline", os.path.join(FIX, "backtest_pipeline.json"),
                    "--buyers", os.path.join(FIX, "backtest_buyers.json"),
                    "--to", "2026-12-04", "--k", "2", "--bootstrap", "50",
                    "--out", out, "--md", md] + extra
            buf = io.StringIO()
            with redirect_stdout(buf), redirect_stderr(buf):
                code = bt.main(argv)
            data = text = None
            if os.path.exists(out):
                with open(out, encoding="utf-8") as fh:
                    data = json.load(fh)
            if os.path.exists(md):
                with open(md, encoding="utf-8") as fh:
                    text = fh.read()
            return code, data, text

    def test_ok(self):
        code, data, text = self._run([])
        self.assertEqual(code, 0)
        self.assertEqual(data["meta"]["n_deals_evaluated"], 2)
        self.assertLess(text.index("Caveats"), text.index("Metrics: all"))

    def test_no_deals_exit_3(self):
        code, data, _ = self._run(["--areas", "mash"])
        self.assertEqual(code, 3)
        self.assertEqual(data["meta"]["n_deals_evaluated"], 0)

    def test_bad_area_exit_2(self):
        code, data, _ = self._run(["--areas", "oncology"])
        self.assertEqual(code, 2)
        self.assertIsNone(data)


if __name__ == "__main__":
    unittest.main()
