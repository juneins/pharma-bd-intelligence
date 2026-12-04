import os
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SCRIPTS)
import export_pdf as ep  # noqa: E402


class TestFontHandling(unittest.TestCase):
    def test_weight_from_file_name(self):
        self.assertEqual(ep.weight_of("noto-sans-sc-latin-700-normal"), 700)
        self.assertEqual(ep.weight_of("ExampleSans-Regular"), 400)
        self.assertEqual(ep.weight_of("ExampleSans-SemiBold"), 600)
        self.assertEqual(ep.weight_of("ExampleSans-ExtraBold"), 800)
        self.assertEqual(ep.weight_of("ExampleSans-Bold"), 700)
        self.assertEqual(ep.weight_of("ExampleSans"), 400)

    def test_font_face_css_and_injection(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "fonts").mkdir()
            for n in ("x-400-normal.woff2", "x-700-normal.woff2", "x-400-italic.woff2", "notes.txt"):
                (d / "fonts" / n).write_bytes(b"0")
            css, n = ep.font_face_css(d / "fonts", "Example Sans")
            self.assertEqual(n, 2)  # italic and non-font files are ignored
            self.assertIn('font-weight:700', css)
            self.assertIn('format("woff2")', css)
            src = d / "report.html"
            src.write_text("<html><head><title>t</title></head><body>x</body></html>", encoding="utf-8")
            html, n = ep.build_html(src, "A4", True, d / "fonts", "Example Sans")
            self.assertEqual(n, 2)
            self.assertIn("@page{size:A4 landscape}", html)
            self.assertLess(html.index("@font-face"), html.index("</head>"))
            plain, n0 = ep.build_html(src, "A4", False, None, "Example Sans")
            self.assertEqual((plain, n0), (src.read_text(encoding="utf-8"), 0))

    def test_empty_font_dir_is_an_error(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                ep.font_face_css(td, "Example Sans")

    def test_missing_html_exits_1(self):
        self.assertEqual(ep.main(["--html", "/nonexistent/report.html", "--out", "/tmp/x.pdf"]), 1)

    def test_no_browser_exits_2(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "r.html"
            src.write_text("<html><head></head><body>x</body></html>", encoding="utf-8")
            self.assertEqual(ep.main(["--html", str(src), "--out", str(Path(td) / "o.pdf"), "--chrome", "/nonexistent/browser"]), 2)


if __name__ == "__main__":
    unittest.main()
