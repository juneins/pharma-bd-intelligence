#!/usr/bin/env python3
"""Map free-form company / sponsor names onto the canonical names in universe.json.

Importable module and CLI. Matching order (first hit wins):

1. ``exact``    - case-insensitive, Unicode NFKC match on company / aliases / ctgov_sponsor_names
2. ``stripped`` - match after removing legal suffixes (Inc, Ltd, AG, Pharmaceuticals, ...) and punctuation
3. ``fuzzy``    - difflib ratio on the stripped keys, conservative threshold (default 0.92),
                  and only if exactly one company is clearly the best candidate
Anything else is returned as ``(None, "none", best_score)``. Names are never guessed: an ambiguous
key (two companies share it) returns ``(None, "ambiguous", 1.0)``.

Python 3.10+, standard library only.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import unicodedata
from pathlib import Path

DEFAULT_THRESHOLD = 0.92

# Latin suffix words, removed from the END of a name, repeatedly. Matched on tokens after
# punctuation removal, so "S.A." -> "sa", "A/S" -> "as", "K.K." -> "kk".
LATIN_SUFFIXES = {
    "inc", "incorporated", "llc", "ltd", "limited", "co", "corp", "corporation", "company",
    "ag", "as", "sa", "se", "plc", "gmbh", "kk", "nv", "bv", "spa", "ab", "oyj",
    "pharmaceuticals", "pharmaceutical", "pharma", "group", "holdings", "holding",
    "industries", "and",
}
# CJK suffixes are stripped from the end of the space-free key, longest first.
CJK_SUFFIXES = ("股份有限公司", "有限责任公司", "有限公司", "集团", "株式会社")
# Bare names that are genuinely ambiguous between two real companies; never matched by
# stripping/fuzzy (an exact alias in the universe still wins).
AMBIGUOUS_BARE = {"merck"}


def nfkc_fold(text: str) -> str:
    """NFKC + casefold + collapsed whitespace."""
    text = unicodedata.normalize("NFKC", str(text)).casefold()
    return re.sub(r"\s+", " ", text).strip()


def basic_key(text: str) -> str:
    """Punctuation-free key: '&' -> 'and', dots/slashes/apostrophes dropped, other punctuation -> space."""
    t = nfkc_fold(text).replace("&", " and ")
    t = re.sub(r"[./'’`]", "", t)
    t = re.sub(r"[^\w\s]|_", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def strip_key(text: str) -> str:
    """Basic key with legal/generic suffix words removed. Falls back to the basic key if
    stripping would leave nothing."""
    base = basic_key(text)
    key = base
    if key.startswith("the "):
        key = key[4:]
    changed = True
    while changed and key:
        changed = False
        for suf in CJK_SUFFIXES:
            joined = key.replace(" ", "")
            if joined.endswith(suf) and joined != suf:
                key = joined[: -len(suf)]
                changed = True
        tokens = key.split(" ")
        if len(tokens) > 1 and tokens[-1] in LATIN_SUFFIXES:
            key = " ".join(tokens[:-1])
            changed = True
    return key or base


class Universe:
    """Lookup indices built from universe.json."""

    def __init__(self, entries: list[dict]):
        self.entries = entries
        self.companies: list[str] = []
        self.exact: dict[str, set[str]] = {}
        self.stripped: dict[str, set[str]] = {}
        for e in entries:
            name = e.get("company")
            if not name:
                continue
            if name not in self.companies:
                self.companies.append(name)
            names = [name] + list(e.get("aliases") or []) + list(e.get("ctgov_sponsor_names") or [])
            for n in names:
                if not isinstance(n, str) or not n.strip():
                    continue
                self.exact.setdefault(nfkc_fold(n), set()).add(name)
                self.stripped.setdefault(strip_key(n), set()).add(name)

    def __len__(self) -> int:
        return len(self.companies)


def load_universe(path) -> Universe:
    """Load universe.json (a list of entries, or {"companies": [...]})."""
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, dict):
        data = data.get("companies", [])
    if not isinstance(data, list):
        raise ValueError("universe must be a JSON array of company objects")
    return Universe(data)


def canonicalize(name, universe: Universe, threshold: float = DEFAULT_THRESHOLD):
    """Return ``(canonical_or_None, method, score)``.

    method is one of exact | stripped | fuzzy | ambiguous | none. score is 1.0 for exact and
    stripped matches, the difflib ratio for fuzzy, and the best (rejected) ratio for none.
    """
    if not isinstance(name, str) or not name.strip():
        return None, "none", 0.0
    folded = nfkc_fold(name)
    hit = universe.exact.get(folded)
    if hit:
        return (next(iter(hit)), "exact", 1.0) if len(hit) == 1 else (None, "ambiguous", 1.0)

    if basic_key(name) in AMBIGUOUS_BARE:
        return None, "none", 0.0
    skey = strip_key(name)
    hit = universe.stripped.get(skey)
    if hit:
        return (next(iter(hit)), "stripped", 1.0) if len(hit) == 1 else (None, "ambiguous", 1.0)

    # Fuzzy: compare stripped keys, best company must be unique and clearly ahead.
    best: dict[str, float] = {}
    for ukey, comps in universe.stripped.items():
        if len(ukey) < 5 or len(skey) < 5 or ukey[0] != skey[0]:
            continue
        r = difflib.SequenceMatcher(None, skey, ukey).ratio()
        for c in comps:
            if r > best.get(c, 0.0):
                best[c] = r
    if not best:
        return None, "none", 0.0
    ranked = sorted(best.items(), key=lambda kv: (-kv[1], kv[0]))
    top_c, top_r = ranked[0]
    if top_r < threshold:
        return None, "none", round(top_r, 4)
    if len(ranked) > 1 and top_r - ranked[1][1] < 0.02:
        return None, "ambiguous", round(top_r, 4)
    return top_c, "fuzzy", round(top_r, 4)


# ----------------------------------------------------------------------------- CLI

def _read_names(args) -> list[str]:
    names: list[str] = []
    if args.names:
        with open(args.names, encoding="utf-8") as fh:
            names += [ln.strip() for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]
    if args.json:
        with open(args.json, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            for v in data.values():
                if isinstance(v, list):
                    data = v
                    break
        for item in data if isinstance(data, list) else []:
            if isinstance(item, dict):
                v = item.get(args.field)
                if isinstance(v, str):
                    names.append(v)
            elif isinstance(item, str):
                names.append(item)
    return names


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="normalize_company_names.py",
        description="Map company/sponsor names to canonical names in universe.json. "
                    "Unmatched names are reported, never guessed. Exit code is 0 even when names are unmatched.")
    ap.add_argument("--universe", required=True, help="universe.json")
    ap.add_argument("--names", help="text file, one name per line")
    ap.add_argument("--json", help="JSON file: array of strings or of objects (use --field)")
    ap.add_argument("--field", default="company", help="field to read from --json objects (default: company)")
    ap.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD, help="fuzzy threshold (default 0.92)")
    ap.add_argument("--out", help="optional path to write the mapping as JSON")
    args = ap.parse_args(argv)
    if not args.names and not args.json:
        ap.error("give --names and/or --json")
    try:
        universe = load_universe(args.universe)
        names = _read_names(args)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    rows, unmatched = [], []
    for n in names:
        canon, method, score = canonicalize(n, universe, args.threshold)
        rows.append({"input": n, "canonical": canon, "method": method, "score": score})
        if canon is None:
            unmatched.append(n)
    width = max([len(r["input"]) for r in rows] + [5])
    print(f"{'INPUT'.ljust(width)}  {'CANONICAL':<32} METHOD     SCORE")
    for r in rows:
        print(f"{r['input'].ljust(width)}  {(r['canonical'] or '-'):<32} {r['method']:<10} {r['score']:.2f}")
    print(f"\n{len(rows) - len(unmatched)}/{len(rows)} matched; {len(unmatched)} unmatched")
    if unmatched:
        print("UNMATCHED (not guessed):")
        for n in sorted(set(unmatched)):
            print(f"  - {n}")
    if args.out:
        Path(args.out).write_text(json.dumps(rows, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
