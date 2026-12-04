import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import normalize_company_names as n  # noqa: E402

ENTRIES = [
    {"company": "Merck & Co", "aliases": ["Merck Sharp & Dohme", "默沙东"], "ctgov_sponsor_names": ["Merck Sharp & Dohme LLC"]},
    {"company": "Merck KGaA", "aliases": ["EMD Serono"], "ctgov_sponsor_names": []},
    {"company": "Sun Pharma", "aliases": [], "ctgov_sponsor_names": []},
    {"company": "Sumitomo Pharma", "aliases": [], "ctgov_sponsor_names": []},
    {"company": "Hansoh Pharma", "aliases": ["翰森制药"], "ctgov_sponsor_names": []},
    {"company": "Hanmi Pharmaceutical", "aliases": [], "ctgov_sponsor_names": []},
    {"company": "Novo Nordisk", "aliases": ["Novo Nordisk A/S"], "ctgov_sponsor_names": ["Novo Nordisk A/S"]},
    {"company": "Eli Lilly", "aliases": ["Eli Lilly and Company", "Lilly"], "ctgov_sponsor_names": []},
    {"company": "Jiangsu Hengrui Pharmaceuticals", "aliases": ["恒瑞医药"], "ctgov_sponsor_names": []},
    {"company": "Vertex Pharmaceuticals", "aliases": [], "ctgov_sponsor_names": []},
    {"company": "Johnson & Johnson", "aliases": [], "ctgov_sponsor_names": []},
]
U = n.Universe(ENTRIES)


def canon(name, **kw):
    return n.canonicalize(name, U, **kw)


class TestCanonicalize(unittest.TestCase):
    def test_exact_case_and_nfkc(self):
        self.assertEqual(canon("novo nordisk")[:2], ("Novo Nordisk", "exact"))
        # full-width letters normalise under NFKC
        self.assertEqual(canon("Ｎｏｖｏ Ｎｏｒｄｉｓｋ")[:2], ("Novo Nordisk", "exact"))
        self.assertEqual(canon("Lilly")[:2], ("Eli Lilly", "exact"))
        self.assertEqual(canon("默沙东")[:2], ("Merck & Co", "exact"))

    def test_stripped_suffixes(self):
        cases = {
            "Novo Nordisk A/S, Inc.": "Novo Nordisk",
            "Vertex Pharmaceuticals Incorporated": "Vertex Pharmaceuticals",
            "Vertex": "Vertex Pharmaceuticals",
            "Hansoh Pharmaceutical Group Co., Ltd.": "Hansoh Pharma",
            "Hansoh Pharma": "Hansoh Pharma",
            "江苏恒瑞医药股份有限公司": None,  # prefix 江苏 is not an alias: must not be guessed
            "恒瑞医药股份有限公司": "Jiangsu Hengrui Pharmaceuticals",
            "翰森制药集团有限公司": "Hansoh Pharma",
            "Eli Lilly & Company": "Eli Lilly",
            "The Johnson & Johnson Corporation": "Johnson & Johnson",
            "Merck & Co., Inc.": "Merck & Co",
            "Merck Sharp & Dohme LLC": "Merck & Co",
        }
        for raw, want in cases.items():
            got, method, _ = canon(raw)
            self.assertEqual(got, want, raw)

    def test_confusable_names_are_not_merged(self):
        self.assertEqual(canon("Merck KGaA")[0], "Merck KGaA")
        self.assertEqual(canon("Merck & Co")[0], "Merck & Co")
        self.assertEqual(canon("Merck KGaA, Darmstadt, Germany")[0], None)
        self.assertEqual(canon("Merck")[0], None)  # bare Merck is ambiguous
        self.assertEqual(canon("Sun Pharmaceutical Industries Ltd")[0], "Sun Pharma")
        self.assertEqual(canon("Sumitomo Pharma Co., Ltd.")[0], "Sumitomo Pharma")
        self.assertEqual(canon("Sun Pharma")[0], "Sun Pharma")
        self.assertEqual(canon("Hansoh")[0], "Hansoh Pharma")
        self.assertEqual(canon("Hanmi")[0], "Hanmi Pharmaceutical")
        self.assertNotEqual(canon("Hansoh")[0], "Hanmi Pharmaceutical")
        # fuzzy must not cross between near-neighbours even at a lenient threshold
        for raw in ("Hanso", "Hanmy"):
            got = canon(raw, threshold=0.92)[0]
            self.assertIn(got, (None,) + (("Hansoh Pharma",) if raw == "Hanso" else ("Hanmi Pharmaceutical",)))
        self.assertIsNone(canon("Sumit")[0])

    def test_fuzzy_conservative(self):
        got, method, score = canon("Novo Nordissk")  # doubled letter typo
        self.assertEqual((got, method), ("Novo Nordisk", "fuzzy"))
        self.assertGreaterEqual(score, 0.92)
        self.assertEqual(canon("Novo Nordissk", threshold=0.99)[0], None)
        self.assertEqual(canon("Totally Unrelated Biotech")[:2], (None, "none"))
        self.assertEqual(canon("")[:2], (None, "none"))
        self.assertEqual(canon(None)[:2], (None, "none"))

    def test_ambiguous_key_not_guessed(self):
        u = n.Universe([{"company": "Alpha Pharma"}, {"company": "Alpha Pharmaceuticals"}])
        self.assertEqual(n.canonicalize("Alpha", u)[:2], (None, "ambiguous"))
        self.assertEqual(n.canonicalize("Alpha Pharma", u)[:2], ("Alpha Pharma", "exact"))


class TestCli(unittest.TestCase):
    def test_cli_table_and_exit_code(self):
        with tempfile.TemporaryDirectory() as d:
            up = os.path.join(d, "u.json")
            with open(up, "w", encoding="utf-8") as fh:
                json.dump(ENTRIES, fh, ensure_ascii=False)
            names = os.path.join(d, "names.txt")
            with open(names, "w", encoding="utf-8") as fh:
                fh.write("Novo Nordisk A/S\nUnknown Bio Ltd\n")
            js = os.path.join(d, "rows.json")
            with open(js, "w", encoding="utf-8") as fh:
                json.dump([{"company": "Sun Pharmaceutical Industries Ltd"}, {"company": "Nope Inc"}], fh)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = n.main(["--universe", up, "--names", names, "--json", js])
            out = buf.getvalue()
            self.assertEqual(rc, 0)
            self.assertIn("Novo Nordisk", out)
            self.assertIn("Sun Pharma", out)
            self.assertIn("UNMATCHED", out)
            self.assertIn("Unknown Bio Ltd", out)
            self.assertIn("Nope Inc", out)

    def test_real_universe_if_present(self):
        p = "/home/claude/build/run/universe.json"
        if not os.path.exists(p):
            self.skipTest("run universe not present")
        u = n.load_universe(p)
        for company in u.companies:
            self.assertEqual(n.canonicalize(company, u)[0], company, company)


if __name__ == "__main__":
    unittest.main()
