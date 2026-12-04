import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent
FIXTURE = HERE / "fixtures" / "report_run"
sys.path.insert(0, str(SCRIPTS))
import generate_report as gr  # noqa: E402

HEADINGS = {
    "zh": ["执行摘要", "BD 图谱", "买方短名单", "买方长名单", "可执行的 BD 策略", "机会雷达"],
    "en": ["Executive Summary", "BD Mapping", "Buyer Shortlist", "Buyer Longlist", "Actionable BD Strategy", "Opportunity Radar"],
}


class ExtRefs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.bad = []

    def handle_starttag(self, tag, attrs):
        if tag in ("link", "script", "img", "iframe", "source", "video", "audio"):
            for k, v in attrs:
                if k in ("src", "href", "srcset") and v and re.match(r"(?i)^(https?:)?//", v.strip()):
                    self.bad.append((tag, k, v))
        if tag == "script":
            self.bad.append(("script", "present", ""))


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = {}
        for lang in ("zh", "en"):
            cls.out[lang] = gr.build_report(FIXTURE, lang, 15)

    def test_all_six_headings_both_languages(self):
        for lang, heads in HEADINGS.items():
            for h in heads:
                self.assertRegex(self.out[lang]["md"], r"(?m)^## \d+\. .*" + re.escape(h))
                self.assertRegex(self.out[lang]["html"], r"<h2 id=\"sec-\w+\">\d+\. [^<]*" + re.escape(h))

    def test_svg_wellformed_one_bubble_per_plottable(self):
        for lang in ("zh", "en"):
            root = ET.fromstring(self.out[lang]["svg"])
            bubbles = [e for e in root.iter() if e.tag.endswith("circle") and "bubble" in (e.get("class") or "").split()]
            d = self.out[lang]["data"]
            n = len([b for b in d.buyers if gr.plottable(b)])
            self.assertGreater(n, 5)
            self.assertEqual(len(bubbles), n)
            for e in bubbles:
                self.assertTrue(any(c.tag.endswith("title") and c.text for c in e))
        # nulls are not plotted and are listed
        d = self.out["en"]["data"]
        unplotted = [b["company"] for b in d.buyers if not gr.plottable(b)]
        self.assertTrue(unplotted)
        for name in unplotted:
            self.assertIn(name, self.out["en"]["md"])

    def test_html_embeds_svg_and_md_links_it(self):
        self.assertIn("<svg", self.out["en"]["html"])
        self.assertIn("![", self.out["en"]["md"])
        self.assertIn("bd_mapping.svg", self.out["en"]["md"])

    def test_no_none_or_null(self):
        for lang in ("zh", "en"):
            for k in ("md", "html", "svg"):
                self.assertIsNone(re.search(r"\bNone\b|\bnull\b", self.out[lang][k]), (lang, k))

    def test_upfront_and_total_columns_distinct(self):
        md = self.out["en"]["md"]
        self.assertIn("Upfront (USD m)", md)
        self.assertIn("Total potential (USD m)", md)
        self.assertRegex(md, r"\| 150 \|.*\| 1,000 \|")
        self.assertIn("undisclosed", md)
        self.assertNotIn("FAKE-003", md.split("Comparable deals")[1].split("##")[0])  # non-obesity excluded
        zh = self.out["zh"]["md"]
        self.assertIn("未披露", zh)
        self.assertIn("首付款", zh)
        self.assertIn("潜在总额", zh)

    def test_html_no_external_resources_and_escaped(self):
        for lang in ("zh", "en"):
            p = ExtRefs()
            p.feed(self.out[lang]["html"])
            self.assertEqual(p.bad, [])
            self.assertNotIn("<K>", self.out[lang]["html"])
            self.assertIn("ExampleCo &lt;K&gt; &amp; Sons", self.out[lang]["html"])
            self.assertNotIn("@import", self.out[lang]["html"])
            self.assertNotIn("url(http", self.out[lang]["html"])
        h = self.out["en"]["html"]
        for token in ("prefers-color-scheme", "@media print", "overflow-x:auto"):
            self.assertIn(token, h)

    def test_narrative_present_and_fallback_absent(self):
        en = self.out["en"]
        self.assertIn("Synthetic analyst summary", en["md"])
        self.assertIn("Synthetic entry point", en["md"])
        self.assertIn("<b>Synthetic analyst summary.</b>", en["html"])
        # strategy for a company without narrative uses the fallback
        self.assertIn(gr.I18N["en"]["fallback_label"], en["md"])

    def test_fallback_when_narrative_missing(self):
        with tempfile.TemporaryDirectory() as td:
            run = Path(td) / "run"
            shutil.copytree(FIXTURE, run)
            (run / "narrative.json").unlink()
            for lang in ("zh", "en"):
                res = gr.build_report(run, lang, 15)
                self.assertIn(gr.I18N[lang]["fallback_label"], res["md"])
                self.assertIn(gr.I18N[lang]["fallback_label"], res["html"])
                self.assertNotIn("Synthetic analyst summary", res["md"])
                self.assertIn("ExampleCo", res["md"].split(gr.I18N[lang]["fallback_label"])[1][:600])

    def test_minimal_run_dir(self):
        with tempfile.TemporaryDirectory() as td:
            run = Path(td) / "run"
            run.mkdir()
            for f in ("scores.json", "buyers.json"):
                shutil.copy(FIXTURE / f, run / f)
            for lang in ("zh", "en"):
                res = gr.build_report(run, lang, 5)  # clamped to 10
                self.assertEqual(len(res["data"].shortlist), 10)
                self.assertIn(gr.I18N[lang]["radar_baseline"], res["md"])
                self.assertIsNone(re.search(r"\bNone\b|\bnull\b", res["md"] + res["html"]))

    def test_unranked_listed_with_reason_and_numbered_sources(self):
        md = self.out["en"]["md"]
        self.assertIn("ExampleCo L (low data)", md)
        self.assertIn("below the ranking threshold", md)
        self.assertRegex(md, r'(?m)^1\. <a id="src-1"></a>')
        urls = re.findall(r"\]\((https://example\.com/[^)]+)\)", md.split("## 11.")[1])
        self.assertEqual(len(urls), len(set(urls)))
        self.assertEqual(self.out["en"]["data"].evidence_count(), 3)  # evidence.jsonl lines

    def test_shortlist_clamp(self):
        self.assertEqual(gr.Data(FIXTURE, 99).shortlist_n, 20)
        self.assertEqual(gr.Data(FIXTURE, 1).shortlist_n, 10)

    def test_asset_yaml_parser(self):
        a = gr.parse_asset_yaml(FIXTURE / "asset_profile.yaml")
        self.assertEqual(a["public_description"], "fixture weight-loss asset")
        self.assertEqual(a["target_mechanism"], "Unknown")

    def test_cli(self):
        with tempfile.TemporaryDirectory() as td:
            r = subprocess.run([sys.executable, str(SCRIPTS / "generate_report.py"), "--run", str(FIXTURE), "--lang", "en",
                                "--out-md", f"{td}/r.md", "--out-html", f"{td}/r.html", "--out-svg", f"{td}/m.svg"],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            for f in ("r.md", "r.html", "m.svg"):
                self.assertTrue((Path(td) / f).stat().st_size > 500)
            ET.parse(f"{td}/m.svg")
            bad = subprocess.run([sys.executable, str(SCRIPTS / "generate_report.py"), "--run", td], capture_output=True, text=True)
            self.assertEqual(bad.returncode, 2)



class TestBacktestSection(unittest.TestCase):
    """The report must render the structure that scripts/backtest.py actually writes."""

    def test_native_backtest_results_render_as_tables(self):
        import shutil, subprocess, sys, tempfile
        from pathlib import Path
        scripts = Path(__file__).resolve().parents[1]
        fx = scripts / "tests" / "fixtures"
        with tempfile.TemporaryDirectory() as td:
            run = Path(td) / "run"
            shutil.copytree(fx / "report_run", run)
            subprocess.run([sys.executable, str(scripts / "backtest.py"), "--deals", str(fx / "backtest_deals.json"),
                            "--universe", str(fx / "backtest_universe.json"), "--pipeline", str(fx / "backtest_pipeline.json"),
                            "--buyers", str(fx / "backtest_buyers.json"), "--attention", str(fx / "backtest_attention.json"),
                            "--bootstrap", "50", "--out", str(run / "backtest_results.json"), "--md", str(run / "bt.md")],
                           check=False, capture_output=True)
            self.assertTrue((run / "backtest_results.json").exists())
            for lang in ("zh", "en"):
                r = subprocess.run([sys.executable, str(scripts / "generate_report.py"), "--run", str(run), "--lang", lang],
                                   capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                md = (run / "report.md").read_text(encoding="utf-8")
                self.assertIn("Recall@", md)
                self.assertIn("MRR", md)
                self.assertNotIn('{"hits"', md)
                self.assertNotIn('"ci95"', md)

if __name__ == "__main__":
    unittest.main()
