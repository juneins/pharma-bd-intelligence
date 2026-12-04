#!/usr/bin/env python3
"""Merge raw buyer-profile parts into one clean set and build the evidence registry.

Steps: canonicalise company names against universe.json -> merge profiles that name the same
company -> walk every evidence object (ratings.*.evidence, need_tags[].evidence,
negative_factors[].evidence), normalise URLs, collapse duplicates (same company + dimension,
same normalised URL, near-identical claim) -> assign stable ids ``ev-<10 hex of sha1>`` ->
write buyers.json, evidence.jsonl and dedupe_report.json. Python 3.10+, stdlib only.
Exit codes: 0 ok, 1 usage/input error.
"""
from __future__ import annotations

import argparse
import copy
import difflib
import glob
import hashlib
import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from normalize_company_names import canonicalize, load_universe  # noqa: E402

CLAIM_SIMILARITY = 0.9
TRACKING_PARAMS = {"gclid", "fbclid", "ref"}
STRENGTH_RANK = {"weak": 1, "medium": 2, "strong": 3}
SPECIAL_KEYS = {"company", "pipeline", "recent_signals", "why_buy", "why_not", "historical_deals",
                "need_tags", "negative_factors", "ratings", "tier", "researched_on"}


# ----------------------------------------------------------------------------- evidence helpers

def normalize_url(url) -> str:
    """Lower-case scheme/host, drop fragment, utm_*/gclid/fbclid/ref params and trailing slash."""
    if not isinstance(url, str) or not url.strip():
        return ""
    url = url.strip()
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    host = (parts.hostname or "").lower()
    if parts.port:
        host = f"{host}:{parts.port}"
    if parts.username:
        host = f"{parts.username}@{host}"
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not (k.lower().startswith("utm_") or k.lower() in TRACKING_PARAMS)]
    query.sort()
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), host, path, urlencode(query), ""))


def claim_key(text) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(text or "")).casefold()).strip()


def claims_similar(a, b, threshold=CLAIM_SIMILARITY) -> bool:
    a, b = claim_key(a), claim_key(b)
    if a == b:
        return True
    sm = difflib.SequenceMatcher(None, a, b)
    return sm.real_quick_ratio() >= threshold and sm.quick_ratio() >= threshold and sm.ratio() >= threshold


def evidence_id(company, dimension, norm_url, claim) -> str:
    raw = f"{company}|{dimension}|{norm_url}|{claim}".encode("utf-8")
    return "ev-" + hashlib.sha1(raw).hexdigest()[:10]


def date_missing(d) -> bool:
    return not isinstance(d, str) or d.strip().lower() in ("", "unknown")


class Registry:
    def __init__(self):
        self.groups: dict[tuple, list] = {}
        self.n_in = 0
        self.missing_url: list[dict] = []
        self.missing_date: list[dict] = []
        self.malformed = 0

    def register(self, company, dimension, ev):
        """Return (id, is_duplicate)."""
        self.n_in += 1
        url = normalize_url(ev.get("url"))
        claim = ev.get("claim") or ""
        brief = {"company": company, "dimension": dimension, "claim": claim_key(claim)[:80]}
        if not url:
            self.missing_url.append(brief)
        if date_missing(ev.get("date")):
            self.missing_date.append(brief)
        reps = self.groups.setdefault((company, dimension), [])
        for rep in reps:
            if rep["url"] == url and claims_similar(rep["claim"], claim):
                self._enrich(rep["obj"], ev)
                return rep["id"], True
        rep = {"url": url, "claim": claim, "id": evidence_id(company, dimension, url, claim), "obj": copy.deepcopy(ev)}
        rep["obj"].pop("id", None)
        reps.append(rep)
        return rep["id"], False

    @staticmethod
    def _enrich(target, other):
        for k, v in other.items():
            if k == "id":
                continue
            if target.get(k) in (None, "", "unknown") and v not in (None, ""):
                target[k] = copy.deepcopy(v)
        if STRENGTH_RANK.get(other.get("strength"), 0) > STRENGTH_RANK.get(target.get("strength"), 0):
            target["strength"] = other["strength"]

    @property
    def n_out(self):
        return sum(len(v) for v in self.groups.values())

    def rows(self):
        out = []
        for (company, dimension), reps in self.groups.items():
            for rep in reps:
                row = dict(rep["obj"])
                row.update({"id": rep["id"], "company": company, "dimension": dimension})
                out.append(row)
        out.sort(key=lambda r: (r["company"], r["dimension"], date_missing(r.get("date")),
                                str(r.get("date") or ""), r["id"]))
        return out


def process_list(registry, company, dimension, evs):
    """Register each evidence object, stamp its id, drop repeats inside the same list."""
    kept, seen = [], set()
    for ev in evs or []:
        if not isinstance(ev, dict):
            registry.malformed += 1
            continue
        eid, _ = registry.register(company, dimension, ev)
        if eid in seen:
            continue
        seen.add(eid)
        ev["id"] = eid
        kept.append(ev)
    return kept


def stamp_profile(registry, profile):
    company = profile["company"]
    ratings = profile.get("ratings")
    if isinstance(ratings, dict):
        for dim in sorted(ratings):
            r = ratings[dim]
            if isinstance(r, dict) and "evidence" in r:
                r["evidence"] = process_list(registry, company, dim, r.get("evidence"))
    for tag in profile.get("need_tags") or []:
        if isinstance(tag, dict) and "evidence" in tag:
            tag["evidence"] = process_list(registry, company, "need_tags", tag.get("evidence"))
    for nf in profile.get("negative_factors") or []:
        if isinstance(nf, dict) and "evidence" in nf:
            nf["evidence"] = process_list(registry, company, "negative_factors", nf.get("evidence"))


# ----------------------------------------------------------------------------- merging

def count_evidence(profile) -> int:
    n = 0
    for r in (profile.get("ratings") or {}).values():
        n += len((r or {}).get("evidence") or []) if isinstance(r, dict) else 0
    for t in profile.get("need_tags") or []:
        n += len(t.get("evidence") or []) if isinstance(t, dict) else 0
    for f in profile.get("negative_factors") or []:
        n += len(f.get("evidence") or []) if isinstance(f, dict) else 0
    return n


def _jkey(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False)


def _union(a, b, keyfn=_jkey):
    out, seen = [], set()
    for item in list(a or []) + list(b or []):
        k = keyfn(item)
        if k not in seen:
            seen.add(k)
            out.append(item)
    return out


def _merge_rating(company, dim, ra, rb, conflicts):
    if ra is None:
        return copy.deepcopy(rb)
    if rb is None:
        return copy.deepcopy(ra)
    sa, sb = ra.get("score"), rb.get("score")
    if sa is None and sb is None:
        out = copy.deepcopy(ra)
        out["evidence"] = _union(ra.get("evidence"), rb.get("evidence"))
        return out
    if sa is None or sb is None:
        return copy.deepcopy(ra if sa is not None else rb)
    if sa == sb:
        out = copy.deepcopy(ra)
        out["evidence"] = _union(ra.get("evidence"), rb.get("evidence"))
        return out
    na, nb = len(ra.get("evidence") or []), len(rb.get("evidence") or [])
    keep, drop = (rb, ra) if nb > na else (ra, rb)
    conflicts.append({"company": company, "dimension": dim, "kept_score": keep["score"],
                      "dropped_score": drop["score"], "kept_evidence": len(keep.get("evidence") or []),
                      "dropped_evidence": len(drop.get("evidence") or []),
                      "dropped_rationale": drop.get("rationale")})
    return copy.deepcopy(keep)


def merge_profiles(a, b, conflicts):
    """Merge two profiles of the same company. ``a`` is the primary (see pick_primary)."""
    out = copy.deepcopy(a)
    for k, v in b.items():
        if k not in SPECIAL_KEYS and out.get(k) in (None, "", [], {}) and v not in (None, "", [], {}):
            out[k] = copy.deepcopy(v)
    out["tier"] = "A" if "A" in (a.get("tier"), b.get("tier")) else (a.get("tier") or b.get("tier"))
    dates = [d for d in (a.get("researched_on"), b.get("researched_on")) if d]
    if dates:
        out["researched_on"] = max(dates)
    out["pipeline"] = _union(a.get("pipeline"), b.get("pipeline"),
                             lambda p: (claim_key(p.get("asset")), claim_key(p.get("phase"))) if isinstance(p, dict) else _jkey(p))
    sigs = _union(a.get("recent_signals"), b.get("recent_signals"),
                  lambda s: (s.get("date"), claim_key(s.get("signal"))) if isinstance(s, dict) else _jkey(s))
    out["recent_signals"] = sorted(sigs, key=lambda s: str(s.get("date", "")) if isinstance(s, dict) else "", reverse=True)
    for k in ("why_buy", "why_not", "historical_deals"):
        out[k] = _union(a.get(k), b.get(k))
    tags: dict[str, dict] = {}
    for t in list(a.get("need_tags") or []) + list(b.get("need_tags") or []):
        if not isinstance(t, dict):
            continue
        cur = tags.get(t.get("tag"))
        if cur is None:
            tags[t.get("tag")] = copy.deepcopy(t)
        else:
            cur["evidence"] = _union(cur.get("evidence"), t.get("evidence"))
    out["need_tags"] = [tags[k] for k in sorted(tags, key=str)]
    negs: dict[str, dict] = {}
    for f in list(a.get("negative_factors") or []) + list(b.get("negative_factors") or []):
        if not isinstance(f, dict):
            continue
        k = claim_key(f.get("factor"))
        cur = negs.get(k)
        if cur is None:
            negs[k] = copy.deepcopy(f)
        else:
            cur["severity"] = max(cur.get("severity") or 0, f.get("severity") or 0) or None
            cur["evidence"] = _union(cur.get("evidence"), f.get("evidence"))
    out["negative_factors"] = [negs[k] for k in sorted(negs)]
    ra, rb = a.get("ratings") or {}, b.get("ratings") or {}
    out["ratings"] = {dim: _merge_rating(out["company"], dim, ra.get(dim), rb.get(dim), conflicts)
                      for dim in sorted(set(ra) | set(rb))}
    return out


def pick_primary(profiles):
    """Prefer tier A, then more evidence, then input order."""
    order = sorted(range(len(profiles)),
                   key=lambda i: (0 if profiles[i].get("tier") == "A" else 1, -count_evidence(profiles[i]), i))
    return [profiles[i] for i in order]


# ----------------------------------------------------------------------------- pipeline

def expand_inputs(patterns):
    files = []
    for p in patterns:
        hits = sorted(glob.glob(p))
        if not hits:
            raise FileNotFoundError(f"no file matches {p!r}")
        files += hits
    return sorted(dict.fromkeys(files))


def load_profiles(files):
    profiles = []
    for f in files:
        with open(f, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict) and isinstance(data.get("buyers"), list):
            data = data["buyers"]
        if not isinstance(data, list):
            raise ValueError(f"{f}: expected a JSON array of buyer profiles")
        profiles += [p for p in data if isinstance(p, dict)]
    return profiles


def deduplicate(profiles, universe, threshold=0.92):
    report = {"profiles_in": len(profiles), "renamed": [], "unmatched_companies": [],
              "merged_companies": [], "rating_conflicts": []}
    groups: dict[str, list] = {}
    for p in profiles:
        raw = p.get("company")
        canon = canonicalize(raw, universe, threshold)[0] if universe is not None else None
        if canon:
            if canon != raw:
                report["renamed"].append({"from": raw, "to": canon})
            key, p = canon, {**p, "company": canon}
        else:
            if raw not in report["unmatched_companies"]:
                report["unmatched_companies"].append(raw)
            key = "~unmatched~" + claim_key(raw)
        groups.setdefault(key, []).append(p)

    merged = []
    for key in sorted(groups, key=lambda k: (groups[k][0].get("company") or "")):
        members = pick_primary(groups[key])
        prof = members[0]
        for other in members[1:]:
            prof = merge_profiles(prof, other, report["rating_conflicts"])
        if len(members) > 1:
            report["merged_companies"].append({"company": prof.get("company"), "profiles": len(members)})
        merged.append(prof)

    registry = Registry()
    for prof in merged:
        stamp_profile(registry, prof)
    merged.sort(key=lambda p: str(p.get("company")))
    report.update({
        "profiles_out": len(merged),
        "evidence_in": registry.n_in,
        "evidence_out": registry.n_out,
        "duplicates_removed": registry.n_in - registry.n_out,
        "evidence_missing_url": len(registry.missing_url),
        "evidence_missing_date": len(registry.missing_date),
        "evidence_malformed": registry.malformed,
        "missing_url_items": registry.missing_url,
        "missing_date_items": registry.missing_date,
        "universe_companies_without_profile": sorted(
            set(universe.companies) - {p["company"] for p in merged}) if universe is not None else None,
    })
    report["unmatched_companies"].sort(key=str)
    return merged, registry.rows(), report


def dump(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="deduplicate_evidence.py",
        description="Merge buyer profile parts, normalise company names, deduplicate and id evidence objects.")
    ap.add_argument("--parts", nargs="+", required=True, help="files or globs, e.g. run/parts/buyers_*.json")
    ap.add_argument("--universe", required=True, help="universe.json")
    ap.add_argument("--out-buyers", required=True, help="buyers.json")
    ap.add_argument("--out-evidence", required=True, help="evidence.jsonl")
    ap.add_argument("--report", required=True, help="dedupe_report.json")
    ap.add_argument("--threshold", type=float, default=0.92, help="fuzzy company-name threshold (default 0.92)")
    args = ap.parse_args(argv)
    try:
        universe = load_universe(args.universe)
        files = expand_inputs(args.parts)
        profiles = load_profiles(files)
    except (OSError, ValueError) as exc:  # JSONDecodeError is a ValueError
        print(f"error: {exc}", file=sys.stderr)
        return 1
    buyers, rows, report = deduplicate(profiles, universe, args.threshold)
    report["input_files"] = files
    dump(args.out_buyers, buyers)
    p = Path(args.out_evidence)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    dump(args.report, report)
    print(f"profiles {report['profiles_in']} -> {report['profiles_out']}; evidence {report['evidence_in']} -> "
          f"{report['evidence_out']} ({report['duplicates_removed']} duplicates); missing url "
          f"{report['evidence_missing_url']}, missing date {report['evidence_missing_date']}; "
          f"unmatched companies {len(report['unmatched_companies'])}", file=sys.stderr)
    for name in report["unmatched_companies"]:
        print(f"  unmatched company (kept, flagged): {name}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
