import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import deduplicate_evidence as d  # noqa: E402
import normalize_company_names as n  # noqa: E402

UNIVERSE = [
    {"company": "ExampleCo A", "aliases": ["ExampleCo A Pharma"], "ctgov_sponsor_names": ["ExampleCo A Inc."]},
    {"company": "ExampleCo B", "aliases": [], "ctgov_sponsor_names": []},
    {"company": "ExampleCo C", "aliases": [], "ctgov_sponsor_names": []},
]


def jload(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def jdump(obj, path):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)


def rbytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def ev(claim="示例公司公布了口服减重药物的合作意向", url="https://www.Example.com/news/1/?utm_source=x#top", date="2025-06-01", **kw):
    o = {"claim": claim, "url": url, "title": "T", "source_type": "company_press_release", "date": date}
    o.update(kw)
    return o


def rating(score, *evs, rationale="r"):
    return {"score": score, "rationale": rationale, "evidence": list(evs)}


def profile(company, tier="A", **kw):
    p = {"company": company, "tier": tier, "pipeline": [], "why_buy": [], "why_not": [], "need_tags": [],
         "recent_signals": [], "negative_factors": [], "historical_deals": [], "ratings": {}}
    p.update(kw)
    return p


class TestUrl(unittest.TestCase):
    def test_normalisation(self):
        f = d.normalize_url
        self.assertEqual(f("HTTPS://WWW.Example.COM/a/b/?utm_source=x&utm_medium=y&id=3&gclid=1&fbclid=2&ref=z#frag"),
                         "https://www.example.com/a/b?id=3")
        self.assertEqual(f("https://example.com/"), "https://example.com")
        self.assertEqual(f("https://example.com/a/"), f("https://example.com/a#x"))
        self.assertEqual(f("https://example.com/a?b=2&a=1"), f("https://example.com/a?a=1&b=2"))
        self.assertEqual(f("https://example.com/Path"), "https://example.com/Path")  # path case preserved
        self.assertEqual(f(None), "")
        self.assertEqual(f("  "), "")

    def test_claim_similarity_and_id(self):
        self.assertTrue(d.claims_similar("Company X signed a licence for asset Y today", "Company X signed a licence for asset Y today."))
        self.assertFalse(d.claims_similar("Company X signed a licence", "Company X exited obesity"))
        a = d.evidence_id("ExampleCo A", "intent_signal", "https://e.com/x", "claim")
        self.assertRegex(a, r"^ev-[0-9a-f]{10}$")
        self.assertEqual(a, d.evidence_id("ExampleCo A", "intent_signal", "https://e.com/x", "claim"))
        self.assertNotEqual(a, d.evidence_id("ExampleCo B", "intent_signal", "https://e.com/x", "claim"))


class TestRegistry(unittest.TestCase):
    def test_dupes_same_dimension_only(self):
        r = d.Registry()
        id1, dup1 = r.register("ExampleCo A", "intent_signal", ev())
        id2, dup2 = r.register("ExampleCo A", "intent_signal", ev(url="https://www.example.com/news/1", claim="示例公司公布了口服减重药物的合作意向。"))
        id3, dup3 = r.register("ExampleCo A", "strategy_fit", ev())
        id4, dup4 = r.register("ExampleCo A", "intent_signal", ev(url="https://www.example.com/news/2"))
        id5, dup5 = r.register("ExampleCo A", "intent_signal", ev(claim="完全不同的一条结论，涉及管线失败后的缺口"))
        self.assertEqual((dup1, dup2, dup3, dup4, dup5), (False, True, False, False, False))
        self.assertEqual(id1, id2)
        self.assertNotEqual(id1, id3)
        self.assertEqual((r.n_in, r.n_out), (5, 4))

    def test_missing_url_and_date_counted(self):
        r = d.Registry()
        r.register("ExampleCo A", "x", ev(url=None))
        r.register("ExampleCo A", "x", ev(url="https://e.com/1", date="unknown"))
        r.register("ExampleCo A", "x", {"claim": "c", "url": "https://e.com/2"})
        self.assertEqual(len(r.missing_url), 1)
        self.assertEqual(len(r.missing_date), 2)

    def test_enrich_keeps_stronger_strength(self):
        r = d.Registry()
        r.register("ExampleCo A", "intent_signal", ev(strength="weak"))
        r.register("ExampleCo A", "intent_signal", ev(strength="strong", quote="短引文"))
        row = r.rows()[0]
        self.assertEqual(row["strength"], "strong")
        self.assertEqual(row["quote"], "短引文")


class TestMerge(unittest.TestCase):
    def test_merge_prefers_tier_a_and_records_conflict(self):
        shared = ev()
        a = profile("ExampleCo A", tier="A", strategy_summary="摘要A",
                    pipeline=[{"asset": "X-1", "phase": "Phase 1"}],
                    why_buy=["理由1"], recent_signals=[{"date": "2025-01-01", "signal": "s1"}],
                    need_tags=[{"tag": "efficacy", "evidence": [shared]}],
                    negative_factors=[{"factor": "自研竞品", "severity": 1, "evidence": []}],
                    ratings={"strategy_fit": rating(4, shared), "intent_signal": rating(3, ev(url="https://e.com/a"))})
        b = profile("ExampleCo A Pharma", tier="B", strategy_summary="摘要B", contact_channel={"label": "L", "url": "https://e.com"},
                    pipeline=[{"asset": "x-1", "phase": "Phase 1"}, {"asset": "X-2", "phase": "Phase 2"}],
                    why_buy=["理由1", "理由2"], recent_signals=[{"date": "2025-03-01", "signal": "s2"}],
                    need_tags=[{"tag": "efficacy", "evidence": [ev(url="https://e.com/b")]}, {"tag": "low_cogs", "evidence": []}],
                    negative_factors=[{"factor": "自研竞品", "severity": 3, "evidence": []}],
                    ratings={"strategy_fit": rating(2, ev(url="https://e.com/c"), ev(url="https://e.com/d")),
                             "intent_signal": rating(3, ev(url="https://e.com/e")),
                             "pipeline_gap": rating(None)})
        # Order reversed on input: the tier-A profile must still win.
        merged, rows, rep = d.deduplicate([b, a], n.Universe(UNIVERSE))
        self.assertEqual(len(merged), 1)
        m = merged[0]
        self.assertEqual(m["company"], "ExampleCo A")
        self.assertEqual(m["tier"], "A")
        self.assertEqual(m["strategy_summary"], "摘要A")
        self.assertEqual(m["contact_channel"]["url"], "https://e.com")
        self.assertEqual([p["asset"] for p in m["pipeline"]], ["X-1", "X-2"])
        self.assertEqual(m["why_buy"], ["理由1", "理由2"])
        self.assertEqual([s["date"] for s in m["recent_signals"]], ["2025-03-01", "2025-01-01"])
        self.assertEqual({t["tag"] for t in m["need_tags"]}, {"efficacy", "low_cogs"})
        eff = next(t for t in m["need_tags"] if t["tag"] == "efficacy")
        self.assertEqual(len(eff["evidence"]), 2)
        self.assertEqual(m["negative_factors"][0]["severity"], 3)
        # strategy_fit: B's rating had more evidence -> kept, conflict recorded
        self.assertEqual(m["ratings"]["strategy_fit"]["score"], 2)
        self.assertEqual(rep["rating_conflicts"][0]["dimension"], "strategy_fit")
        self.assertEqual((rep["rating_conflicts"][0]["kept_score"], rep["rating_conflicts"][0]["dropped_score"]), (2, 4))
        # equal scores: evidence unioned, no conflict
        self.assertEqual(len(m["ratings"]["intent_signal"]["evidence"]), 2)
        self.assertEqual(len(rep["rating_conflicts"]), 1)
        self.assertIn("pipeline_gap", m["ratings"])
        self.assertEqual(rep["merged_companies"], [{"company": "ExampleCo A", "profiles": 2}])
        self.assertEqual(rep["renamed"], [{"from": "ExampleCo A Pharma", "to": "ExampleCo A"}])
        # every evidence object in buyers has an id present in the registry rows
        ids = {r["id"] for r in rows}
        for r in m["ratings"].values():
            for e in r["evidence"]:
                self.assertIn(e["id"], ids)

    def test_unmatched_company_kept_and_flagged(self):
        merged, _, rep = d.deduplicate([profile("Mystery Bio Ltd"), profile("Mystery Bio Ltd"), profile("ExampleCo B")], n.Universe(UNIVERSE))
        self.assertEqual(rep["unmatched_companies"], ["Mystery Bio Ltd"])
        self.assertEqual(rep["profiles_in"], 3)
        self.assertEqual(rep["profiles_out"], 2)
        self.assertEqual(rep["universe_companies_without_profile"], ["ExampleCo A", "ExampleCo C"])

    def test_no_input_mutation_surprises_and_idempotent(self):
        p = profile("ExampleCo B", ratings={"strategy_fit": rating(3, ev(), ev(url="https://www.example.com/news/1"))})
        merged, rows, rep = d.deduplicate([copy.deepcopy(p)], n.Universe(UNIVERSE))
        self.assertEqual(len(merged[0]["ratings"]["strategy_fit"]["evidence"]), 1)  # in-list duplicate dropped
        self.assertEqual((rep["evidence_in"], rep["evidence_out"], rep["duplicates_removed"]), (2, 1, 1))
        merged2, rows2, rep2 = d.deduplicate(copy.deepcopy(merged), n.Universe(UNIVERSE))
        self.assertEqual(merged, merged2)
        self.assertEqual(rows, rows2)


class TestCli(unittest.TestCase):
    def test_cli_end_to_end(self):
        with tempfile.TemporaryDirectory() as t:
            u = os.path.join(t, "u.json")
            jdump(UNIVERSE, u)
            os.makedirs(os.path.join(t, "parts"))
            p1 = profile("ExampleCo B", ratings={"intent_signal": rating(4, ev(date="2025-09-01", strength="strong"), ev(url="https://e.com/old", date="2024-01-01"))},
                         need_tags=[{"tag": "efficacy", "evidence": [ev(url=None, date=None)]}],
                         negative_factors=[{"factor": "f", "severity": 2, "evidence": [ev(url="https://e.com/n")]}])
            p2 = profile("ExampleCo A", ratings={"strategy_fit": rating(None)})
            p3 = profile("Unknown Co", tier="B")
            jdump([p1, p3], os.path.join(t, "parts", "buyers_g1.json"))
            jdump([p2], os.path.join(t, "parts", "buyers_g2.json"))
            ob, oe, orp = (os.path.join(t, x) for x in ("buyers.json", "evidence.jsonl", "rep.json"))
            argv = ["--parts", os.path.join(t, "parts", "buyers_*.json"), "--universe", u,
                    "--out-buyers", ob, "--out-evidence", oe, "--report", orp]
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(d.main(argv), 0)
            buyers = jload(ob)
            self.assertEqual([b["company"] for b in buyers], ["ExampleCo A", "ExampleCo B", "Unknown Co"])
            lines = [json.loads(x) for x in rbytes(oe).decode("utf-8").splitlines()]
            self.assertEqual(len(lines), 4)
            keys = [(r["company"], r["dimension"]) for r in lines]
            self.assertEqual(keys, sorted(keys))
            intent = [r for r in lines if r["dimension"] == "intent_signal"]
            self.assertEqual([r["date"] for r in intent], ["2024-01-01", "2025-09-01"])
            self.assertTrue(all(r["id"].startswith("ev-") and len(r["id"]) == 13 for r in lines))
            rep = jload(orp)
            self.assertEqual((rep["profiles_in"], rep["profiles_out"]), (3, 3))
            self.assertEqual((rep["evidence_in"], rep["evidence_out"]), (4, 4))
            self.assertEqual(rep["evidence_missing_url"], 1)
            self.assertEqual(rep["evidence_missing_date"], 1)
            self.assertEqual(rep["unmatched_companies"], ["Unknown Co"])
            # byte-identical on re-run (deterministic)
            first = rbytes(ob), rbytes(oe)
            with contextlib.redirect_stderr(io.StringIO()):
                d.main(argv)
            self.assertEqual(first, (rbytes(ob), rbytes(oe)))

    def test_missing_input_exit_1(self):
        with tempfile.TemporaryDirectory() as t:
            u = os.path.join(t, "u.json")
            jdump(UNIVERSE, u)
            with contextlib.redirect_stderr(io.StringIO()):
                rc = d.main(["--parts", os.path.join(t, "nope_*.json"), "--universe", u,
                             "--out-buyers", "a", "--out-evidence", "b", "--report", "c"])
            self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
