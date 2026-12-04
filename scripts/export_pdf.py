#!/usr/bin/env python3
"""Export the HTML report to PDF with a locally installed Chrome/Chromium/Edge.

Usage:
  python scripts/export_pdf.py --html report.html --out report.pdf
      [--landscape] [--paper A4|Letter] [--font-dir DIR --font-family NAME] [--chrome PATH]

Standard library only. The report's own print stylesheet sets the page size, margins, font sizes
and page numbers; this script only drives the browser.

Fonts. The PDF uses whatever fonts the browser resolves from the report's font stack (PingFang SC
on macOS, Microsoft YaHei on Windows). On Linux servers the usual CJK fonts are OpenType/CFF
collections, which Chromium embeds as Type 3 fonts: text looks heavier and copies out as garbage.
To avoid that, pass --font-dir with TrueType-flavoured files (.ttf, .woff2, .woff) of one family,
for example Noto Sans SC, and --font-family with its name. Weights are read from file names
("-400-", "-700-", "Regular", "Medium", "Bold"...). The fonts are referenced by a temporary copy of
the HTML and embedded in the PDF; the original HTML is not modified.

Exit codes: 0 ok; 1 bad arguments or input; 2 no browser found or the browser failed (fallback:
open the HTML in any browser and use Print > Save as PDF).
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BROWSER_NAMES = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "msedge", "microsoft-edge"]
BROWSER_PATHS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]
WEIGHT_WORDS = [("thin", 100), ("extralight", 200), ("light", 300), ("regular", 400), ("normal", 400), ("medium", 500),
                ("semibold", 600), ("demibold", 600), ("extrabold", 800), ("bold", 700), ("black", 900)]
FORMATS = {".woff2": "woff2", ".woff": "woff", ".ttf": "truetype", ".otf": "opentype"}


def find_browser(explicit=None):
    if explicit:
        return explicit if Path(explicit).exists() or shutil.which(explicit) else None
    for n in BROWSER_NAMES:
        p = shutil.which(n)
        if p:
            return p
    for p in BROWSER_PATHS:
        if Path(p).exists():
            return p
    return None


def weight_of(name):
    low = name.lower()
    m = re.search(r"(?:^|[-_ ])([1-9]00)(?:[-_ .]|$)", low)
    if m:
        return int(m.group(1))
    compact = re.sub(r"[-_ ]", "", low)
    for word, w in WEIGHT_WORDS:
        if word in compact:
            return w
    return 400


def font_face_css(font_dir, family):
    """@font-face rules for every font file in font_dir. Several files may share a weight
    (script subsets); the browser picks glyphs from whichever file has them."""
    files = sorted(f for f in Path(font_dir).iterdir() if f.suffix.lower() in FORMATS and "italic" not in f.name.lower())
    if not files:
        raise ValueError("no .ttf/.otf/.woff/.woff2 files in %s" % font_dir)
    rules = []
    for f in files:
        rules.append('@font-face{font-family:"%s";font-style:normal;font-weight:%d;src:url("%s") format("%s")}'
                     % (family, weight_of(f.stem), f.resolve().as_uri(), FORMATS[f.suffix.lower()]))
    rules.append('body,.bdmap,.bdmap text,table,h1,h2,h3,h4{font-family:"%s",sans-serif !important}' % family)
    return "\n".join(rules), len(files)


def build_html(src, paper, landscape, font_dir, font_family):
    html = Path(src).read_text(encoding="utf-8")
    extra = []
    if landscape or paper != "A4":
        extra.append("@page{size:%s%s}" % (paper, " landscape" if landscape else ""))
    n_fonts = 0
    if font_dir:
        css, n_fonts = font_face_css(font_dir, font_family)
        extra.append(css)
    if extra:
        block = "<style>\n" + "\n".join(extra) + "\n</style>"
        html = html.replace("</head>", block + "\n</head>", 1) if "</head>" in html else block + html
    return html, n_fonts


def main(argv=None):
    ap = argparse.ArgumentParser(description="Export the HTML report to PDF using a local Chrome/Chromium/Edge.")
    ap.add_argument("--html", required=True, help="report.html written by generate_report.py")
    ap.add_argument("--out", required=True, help="output PDF path")
    ap.add_argument("--paper", default="A4", choices=["A4", "Letter"])
    ap.add_argument("--landscape", action="store_true", help="landscape pages (more room for wide tables)")
    ap.add_argument("--font-dir", help="directory of font files of ONE family to embed (see module docstring)")
    ap.add_argument("--font-family", default="Report Sans", help="family name for the files in --font-dir")
    ap.add_argument("--chrome", help="path to the browser executable (default: auto-detect)")
    ap.add_argument("--timeout", type=int, default=180)
    a = ap.parse_args(argv)

    src = Path(a.html)
    if not src.is_file():
        print("error: %s not found" % src, file=sys.stderr)
        return 1
    if a.font_dir and not Path(a.font_dir).is_dir():
        print("error: --font-dir %s is not a directory" % a.font_dir, file=sys.stderr)
        return 1
    browser = find_browser(a.chrome)
    if not browser:
        print("error: no Chrome, Chromium or Edge found. Install one, pass --chrome PATH, or open the HTML in any "
              "browser and use Print > Save as PDF (the report has a print stylesheet).", file=sys.stderr)
        return 2
    try:
        html, n_fonts = build_html(src, a.paper, a.landscape, a.font_dir, a.font_family)
    except ValueError as e:
        print("error: %s" % e, file=sys.stderr)
        return 1
    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "report_print.html"
        tmp.write_text(html, encoding="utf-8")
        for extra in src.parent.glob("*.svg"):  # keep relative image links working
            shutil.copy(extra, Path(td) / extra.name)
        cmd = [browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--virtual-time-budget=8000",
               "--user-data-dir=" + str(Path(td) / "profile"), "--print-to-pdf=" + str(out), tmp.as_uri()]
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            cmd.insert(1, "--no-sandbox")  # Chromium refuses to start as root otherwise
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=a.timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            print("error: browser failed: %s" % e, file=sys.stderr)
            return 2
    if r.returncode != 0 or not out.is_file() or out.stat().st_size < 1000:
        print("error: the browser did not produce a PDF (exit %s). %s" % (r.returncode, (r.stderr or "").strip()[-400:]), file=sys.stderr)
        return 2
    print("wrote %s (%d KB)%s" % (out, out.stat().st_size // 1024, "; embedded font files: %d" % n_fonts if n_fonts else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
