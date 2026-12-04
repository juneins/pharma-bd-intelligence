import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
sys.path.insert(0, SCRIPTS)
import datetime as dt  # noqa: E402
import validate_run as vr  # noqa: E402

vr.CHECK_PLACEHOLDER_HOSTS = False  # fixtures use example.org on purpose

VALID = os.path.join(HERE, "fixtures", "valid_run")
TODAY = dt.date(2026, 12, 4)


def jload(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


class Base(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp()
        self.run_dir = os.path.join(self.td, "run")
        shutil.copytree(VALID, self.run_dir)

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)

    def mutate(self, name, fn):
        p = os.path.join(self.run_dir, name)
        d = jload(p)
        fn(d)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False)

    def check(self):
        rep, stats = vr.validate_run(self.run_dir, TODAY)
        self.stats = stats
        return ([m for _, _, _, m in rep.of("error")], [m for _, _, _, m in rep.of("warning")])

    def assertErr(self, text):
        e, _ = self.check()
        self.assertTrue(any(text in m for m in e), "no error containing %r in %r" % (text, e))

    def assertWarn(self, text):
        e, w = self.check()
        self.assertTrue(any(text in m for m in w), "no warning containing %r in %r" % (text, w))
        self.assertEqual(e, [], e)

    def b0(self, fn):
        self.mutate("buyers.json", lambda d: fn(d[0]))


class Clean(Base):
    def test_valid_fixture_clean(self):
        e, w = self.check()
        self.assertEqual((e, w), ([], []))

    def test_stats(self):
        self.check()
        self.assertEqual(self.stats["dimension_known_share"]["strategy_fit"], 1.0)
        self.assertEqual(self.stats["dimension_known_share"]["tech_complementarity"], 0.0)
        self.assertEqual(self.stats["evidence_by_source_type"], {"company_press_release": 12})
        self.assertEqual(self.stats["evidence_full_date_share"], 1.0)

    def test_stats_partial_dates_and_types(self):
        def f(b):
            b["ratings"]["strategy_fit"]["evidence"][0]["date"] = "2026-05"
            b["ratings"]["strategy_fit"]["evidence"][0]["source_type"] = "tier1_media"
        self.b0(f)
        self.check()
        self.assertEqual(self.stats["evidence_by_source_type"]["tier1_media"], 1)
        self.assertAlmostEqual(self.stats["evidence_full_date_share"], 11 / 12, places=3)

    def test_empty_run_dir_ok(self):
        d = tempfile.mkdtemp()
        try:
            rep, _ = vr.validate_run(d, TODAY)
            self.assertEqual(rep.items, [])
        finally:
            shutil.rmtree(d)

    def test_parts_used_when_no_buyers_json(self):
        os.makedirs(os.path.join(self.run_dir, "parts"))
        shutil.move(os.path.join(self.run_dir, "buyers.json"), os.path.join(self.run_dir, "parts", "buyers_g1.json"))
        e, w = self.check()
        self.assertEqual((e, w), ([], []))
        self.assertIn("parts/buyers_g1.json", self.stats["files_checked"])


class BuyerErrors(Base):
    def test_unparseable_json(self):
        with open(os.path.join(self.run_dir, "deals.json"), "w") as fh:
            fh.write("{not json")
        self.assertErr("unparseable JSON")

    def test_unknown_dimension(self):
        self.b0(lambda b: b["ratings"].update({"made_up_dim": {"score": None, "evidence": []}}))
        self.assertErr("unknown rating dimension")

    def test_score_not_int_range(self):
        for bad in (6, -1, 3.5, "4", True):
            with self.subTest(bad=bad):
                self.b0(lambda b, bad=bad: b["ratings"]["strategy_fit"].update({"score": bad}))
                self.assertErr("score must be integer 0-5")
                shutil.rmtree(self.run_dir)
                shutil.copytree(VALID, self.run_dir)

    def test_score_without_evidence(self):
        self.b0(lambda b: b["ratings"]["strategy_fit"].update({"evidence": []}))
        self.assertErr("has no evidence")

    def test_evidence_missing_fields(self):
        for key in ("url", "claim", "source_type"):
            with self.subTest(key=key):
                self.b0(lambda b, key=key: b["ratings"]["strategy_fit"]["evidence"][0].pop(key))
                self.assertErr("missing " + key)
                shutil.rmtree(self.run_dir)
                shutil.copytree(VALID, self.run_dir)

    def test_bad_url(self):
        self.b0(lambda b: b["ratings"]["strategy_fit"]["evidence"][0].update({"url": "ftp://x.org/a"}))
        self.assertErr("http:// or https://")

    def test_enum_errors(self):
        cases = [
            (lambda b: b["ratings"]["strategy_fit"]["evidence"][0].update({"source_type": "blog"}), "invalid source_type"),
            (lambda b: b["ratings"]["strategy_fit"]["evidence"][0].update({"strength": "huge"}), "invalid strength"),
            (lambda b: b["need_tags"][0].update({"tag": "cheap"}), "invalid need tag"),
            (lambda b: b.update({"obesity_position": "king"}), "invalid obesity_position"),
            (lambda b: b.update({"type": "mega"}), "invalid type"),
        ]
        for fn, text in cases:
            with self.subTest(text=text):
                self.b0(fn)
                self.assertErr(text)
                shutil.rmtree(self.run_dir)
                shutil.copytree(VALID, self.run_dir)

    def test_bad_dates(self):
        for bad in ("2026/10/01", "10-2026", "2026-13-01", "2026-02-30", "yesterday"):
            with self.subTest(bad=bad):
                self.b0(lambda b, bad=bad: b["ratings"]["strategy_fit"]["evidence"][0].update({"date": bad}))
                self.assertErr("bad date")
                shutil.rmtree(self.run_dir)
                shutil.copytree(VALID, self.run_dir)

    def test_allowed_dates(self):
        for ok in ("2026-10-01", "2026-10", "2026", "unknown"):
            with self.subTest(ok=ok):
                self.b0(lambda b, ok=ok: b["ratings"]["strategy_fit"]["evidence"][0].update({"date": ok}))
                e, _ = self.check()
                self.assertEqual(e, [])

    def test_severity(self):
        self.b0(lambda b: b["negative_factors"][0].update({"severity": 4}))
        self.assertErr("severity must be 1, 2 or 3")

    def test_signal_bad_date(self):
        self.b0(lambda b: b["recent_signals"][0].update({"date": "bad"}))
        self.assertErr("bad date")


class BuyerWarnings(Base):
    def test_not_in_universe(self):
        self.b0(lambda b: b.update({"company": "ExampleCo Stranger"}))
        self.assertWarn("not found in universe")

    def test_intent_weak_only(self):
        self.b0(lambda b: b["ratings"]["intent_signal"]["evidence"][0].update({"strength": "weak"}))
        self.assertWarn("only by weak evidence")

    def test_intent_weak_score_two_ok(self):
        def f(b):
            b["ratings"]["intent_signal"].update({"score": 2})
            b["ratings"]["intent_signal"]["evidence"][0]["strength"] = "weak"
        self.b0(f)
        e, w = self.check()
        self.assertEqual((e, w), ([], []))

    def test_future_date(self):
        self.b0(lambda b: b["ratings"]["strategy_fit"]["evidence"][0].update({"date": "2027-03-01"}))
        self.assertWarn("in the future")

    def test_long_quote(self):
        self.b0(lambda b: b["ratings"]["strategy_fit"]["evidence"][0].update({"quote": " ".join(["word"] * 15)}))
        self.assertWarn("quote has 15 words")

    def test_short_quote_ok(self):
        self.b0(lambda b: b["ratings"]["strategy_fit"]["evidence"][0].update({"quote": " ".join(["word"] * 14)}))
        self.assertEqual(self.check(), ([], []))

    def test_contact_channel_no_url(self):
        self.b0(lambda b: b.update({"contact_channel": {"label": "x", "url": "partnering@example.org"}}))
        self.assertWarn("contact_channel")

    def test_contact_channel_null_ok(self):
        self.b0(lambda b: b.update({"contact_channel": None}))
        self.assertEqual(self.check(), ([], []))

    def test_intent_old_evidence(self):
        self.b0(lambda b: b["ratings"]["intent_signal"]["evidence"][0].update({"date": "2022-01-01"}))
        self.assertWarn("older than 36 months")

    def test_intent_old_plus_recent_ok(self):
        def f(b):
            ev = copy.deepcopy(b["ratings"]["intent_signal"]["evidence"][0])
            ev["date"] = "2022-01-01"
            b["ratings"]["intent_signal"]["evidence"].append(ev)
        self.b0(f)
        self.assertEqual(self.check(), ([], []))


class DealChecks(Base):
    def d0(self, fn):
        self.mutate("deals.json", lambda d: fn(d[0]))

    def test_upfront_exceeds_total(self):
        self.d0(lambda d: d.update({"upfront_usd_m": 900}))
        self.assertErr("exceeds total_potential_usd_m")

    def test_missing_sources(self):
        self.d0(lambda d: d.pop("sources"))
        self.assertErr("no sources")

    def test_empty_sources(self):
        self.d0(lambda d: d.update({"sources": []}))
        self.assertErr("no sources")

    def test_duplicate_ids(self):
        self.mutate("deals.json", lambda d: d.append(copy.deepcopy(d[0])))
        self.assertErr("duplicate deal id")

    def test_bad_date(self):
        self.d0(lambda d: d.update({"date": "Jan 2026"}))
        self.assertErr("bad date")

    def test_buyer_not_in_universe(self):
        self.d0(lambda d: d.update({"buyer": "ExampleCo Stranger"}))
        self.assertWarn("not found in universe")

    def test_null_upfront_ok(self):
        self.d0(lambda d: d.update({"upfront_usd_m": None}))
        self.assertEqual(self.check(), ([], []))

    def test_bad_enums(self):
        self.d0(lambda d: d.update({"deal_type": "merger"}))
        self.assertErr("invalid deal_type")


class Cli(Base):
    def run_cli(self, *extra):
        return subprocess.run([sys.executable, os.path.join(SCRIPTS, "validate_run.py"), "--run", self.run_dir,
                               "--today", "2026-12-04", *extra], capture_output=True, text=True)

    def test_exit_0_and_json(self):
        out = os.path.join(self.td, "r.json")
        p = self.run_cli("--json", out)
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("RESULT: OK", p.stdout)
        self.assertTrue(jload(out)["ok"])

    def test_exit_1_on_error(self):
        self.b0(lambda b: b["negative_factors"][0].update({"severity": 9}))
        p = self.run_cli()
        self.assertEqual(p.returncode, 1)
        self.assertIn("RESULT: FAIL", p.stdout)

    def test_warnings_do_not_fail_unless_strict(self):
        self.b0(lambda b: b.update({"company": "ExampleCo Stranger"}))
        self.assertEqual(self.run_cli().returncode, 0)
        self.assertEqual(self.run_cli("--strict").returncode, 1)

    def test_missing_dir(self):
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "validate_run.py"), "--run", "/nonexistent_dir_x"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)



class NewSourceChecks(unittest.TestCase):
    def _rep(self, ev):
        rep = vr.Report()
        ctx = vr.Ctx(rep, TODAY)
        vr.check_evidence(ctx, "f", "p", ev)
        return rep

    def test_placeholder_host_warns_when_enabled(self):
        vr.CHECK_PLACEHOLDER_HOSTS = True
        try:
            rep = self._rep({"claim": "c", "url": "https://example.com/x", "source_type": "other", "date": "2026-01-01"})
            self.assertTrue(any("placeholder" in str(w) for w in rep.of("warning")))
        finally:
            vr.CHECK_PLACEHOLDER_HOSTS = False

    def test_tier1_label_on_unlisted_host_warns(self):
        rep = self._rep({"claim": "c", "url": "https://finance.yahoo.com/news/x", "source_type": "tier1_media", "date": "2026-01-01"})
        self.assertTrue(any("tier-1" in str(w) for w in rep.of("warning")))
        rep = self._rep({"claim": "c", "url": "https://www.reuters.com/x", "source_type": "tier1_media", "date": "2026-01-01"})
        self.assertFalse(any("tier-1" in str(w) for w in rep.of("warning")))

if __name__ == "__main__":
    unittest.main()
