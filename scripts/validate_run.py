#!/usr/bin/env python3
"""Validate a run directory against the data contract (references/schemas.md).

Usage:
  python3 scripts/validate_run.py --run runs/<slug>/<date> [--strict] [--json report.json] [--today YYYY-MM-DD]

Looks (each optional) for buyers.json or parts/buyers_*.json, deals.json, universe.json,
market.json, pipeline_snapshot.json, scores.json. Exit 0 if no errors, 1 if errors
(warnings fail only with --strict), 2 on usage problems.
"""
import argparse
import datetime as dt
import glob
import json
import os
import re
import sys
from collections import Counter

DIMS = ["strategy_fit", "pipeline_gap", "tech_complementarity", "deal_history",
        "intent_signal", "financial_capacity", "commercial_reach"]
SOURCE_TYPES = {"company_filing", "company_press_release", "regulator", "registry",
                "peer_reviewed", "tier1_media", "trade_media", "other"}
STRENGTHS = {"strong", "medium", "weak"}
NEED_TAGS = {"efficacy", "gi_tolerability", "muscle_preservation", "weight_maintenance",
             "oral_or_convenient_dosing", "low_cogs", "cv_metabolic_benefit", "adherence"}
POSITIONS = {"leader", "challenger", "entrant", "absent_with_intent", "absent", "exited"}
TYPES = {"big_pharma", "mid_pharma", "biotech", "regional_pharma", "generics", "newco", "consumer_health"}
TIERS = {"A", "B"}
DEAL_TYPES = {"acquisition", "license", "regional_license", "option", "collaboration", "newco"}
DEAL_AREAS = {"obesity", "diabetes", "mash", "other_metabolic"}
DATE_RE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")


class Report:
    def __init__(self):
        self.items = []  # (level, file, path, message)

    def err(self, f, p, m):
        self.items.append(("error", f, p, m))

    def warn(self, f, p, m):
        self.items.append(("warning", f, p, m))

    def of(self, level):
        return [i for i in self.items if i[0] == level]


def parse_date(s):
    """Return date (partial dates: mid-period) or None if not a valid format. 'unknown' handled by caller."""
    if not isinstance(s, str) or not DATE_RE.match(s):
        return None
    try:
        if len(s) == 10:
            return dt.date.fromisoformat(s)
        if len(s) == 7:
            return dt.date(int(s[:4]), int(s[5:7]), 15)
        return dt.date(int(s), 7, 1)
    except ValueError:
        return None


def is_url(u):
    return isinstance(u, str) and re.match(r"^https?://\S+", u) is not None


def is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


class Ctx:
    def __init__(self, rep, today):
        self.rep, self.today = rep, today
        self.ev_types = Counter()
        self.ev_total = 0
        self.ev_full_dates = 0


def check_date(ctx, f, p, val, required=False):
    """Validate a date field. Returns parsed date or None."""
    if val is None:
        if required:
            ctx.rep.err(f, p, "missing date")
        return None
    if val == "unknown":
        return None
    d = parse_date(val)
    if d is None:
        ctx.rep.err(f, p, "bad date %r (allowed: YYYY-MM-DD, YYYY-MM, YYYY, \"unknown\")" % (val,))
        return None
    start = dt.date(d.year, d.month if len(val) >= 7 else 1, d.day if len(val) == 10 else 1)
    if start > ctx.today:
        ctx.rep.warn(f, p, "date %s is in the future (today %s)" % (val, ctx.today))
    return d


CHECK_PLACEHOLDER_HOSTS = True  # tests with synthetic fixtures switch this off
PLACEHOLDER_HOSTS = {"example.com", "example.org", "example.net", "www.example.com", "localhost"}
TIER1_HOSTS = ("reuters.com", "bloomberg.com", "ft.com", "wsj.com", "statnews.com", "endpts.com", "endpoints.news",
               "fiercepharma.com", "fiercebiotech.com", "biospace.com", "biocentury.com", "nikkei.com", "caixin.com",
               "caixinglobal.com", "yicai.com", "yicaiglobal.com")


def url_host(u):
    m = re.match(r"^https?://([^/:?#]+)", u or "", re.I)
    return m.group(1).lower() if m else None


def check_evidence(ctx, f, p, ev, need_strength=False):
    """Validate one evidence object; returns (ok_dict) info for intent checks."""
    if not isinstance(ev, dict):
        ctx.rep.err(f, p, "evidence must be an object")
        return None
    for k in ("url", "claim", "source_type"):
        if not ev.get(k):
            ctx.rep.err(f, p, "evidence missing %s" % k)
    if ev.get("url") and not is_url(ev["url"]):
        ctx.rep.err(f, p, "evidence url must start with http:// or https:// (got %r)" % (ev["url"],))
    st = ev.get("source_type")
    if st and st not in SOURCE_TYPES:
        ctx.rep.err(f, p, "invalid source_type %r" % (st,))
    host = url_host(ev.get("url"))
    if CHECK_PLACEHOLDER_HOSTS and host and (host in PLACEHOLDER_HOSTS or host.endswith(".example") or host.endswith(".test")):
        ctx.rep.warn(f, p, "placeholder URL host %r: not a real source" % host)
    if st == "tier1_media" and host and not any(host == h or host.endswith("." + h) for h in TIER1_HOSTS):
        ctx.rep.warn(f, p, "source_type tier1_media but host %r is not on the tier-1 list (use trade_media, or company_press_release for a verbatim release)" % host)
    sg = ev.get("strength")
    if sg is not None and sg not in STRENGTHS:
        ctx.rep.err(f, p, "invalid strength %r" % (sg,))
    if need_strength and sg is None:
        ctx.rep.warn(f, p, "intent_signal evidence has no strength")
    d = check_date(ctx, f, p + ".date", ev.get("date")) if "date" in ev else None
    if "date" not in ev:
        ctx.rep.warn(f, p, "evidence has no date (use \"unknown\" if none shown)")
    q = ev.get("quote")
    if isinstance(q, str) and len(q.split()) >= 15:
        ctx.rep.warn(f, p + ".quote", "quote has %d words (limit: under 15)" % len(q.split()))
    ctx.ev_total += 1
    ctx.ev_types[st if isinstance(st, str) else "(missing)"] += 1
    if isinstance(ev.get("date"), str) and re.match(r"^\d{4}-\d{2}-\d{2}$", ev["date"]) and parse_date(ev["date"]):
        ctx.ev_full_dates += 1
    return ev


def months_between(d, today):
    return (today - d).days / 30.4375


def check_buyers(ctx, f, buyers, universe_names):
    rep = ctx.rep
    stats = {d: [0, 0] for d in DIMS}  # known, total
    if not isinstance(buyers, list):
        rep.err(f, "$", "buyers must be a JSON array")
        return stats
    for i, b in enumerate(buyers):
        name = b.get("company") if isinstance(b, dict) else None
        bp = "%s[%d:%s]" % (f, i, name)
        if not isinstance(b, dict):
            rep.err(f, bp, "buyer must be an object")
            continue
        if not name:
            rep.err(f, bp, "missing company")
        elif universe_names is not None and name not in universe_names:
            rep.warn(f, bp, "company not found in universe.json")
        if "type" in b and b["type"] not in TYPES:
            rep.err(f, bp + ".type", "invalid type %r" % (b["type"],))
        if b.get("evidence_basis") not in (None, "innovative", "generic_or_biosimilar", "brand_distribution", "mixed"):
            rep.err(f, bp + ".evidence_basis", "invalid evidence_basis %r" % (b.get("evidence_basis"),))
        if b.get("obesity_position") is not None and b["obesity_position"] not in POSITIONS:
            rep.err(f, bp + ".obesity_position", "invalid obesity_position %r" % (b["obesity_position"],))
        if "tier" in b and b["tier"] not in TIERS:
            rep.err(f, bp + ".tier", "invalid tier %r" % (b["tier"],))
        ratings = b.get("ratings")
        if not isinstance(ratings, dict):
            rep.err(f, bp + ".ratings", "ratings missing or not an object")
            ratings = {}
        for dim, r in ratings.items():
            rp = "%s.ratings.%s" % (bp, dim)
            if dim not in DIMS:
                rep.err(f, rp, "unknown rating dimension")
                continue
            if not isinstance(r, dict):
                rep.err(f, rp, "rating must be an object")
                continue
            sc = r.get("score")
            evs = r.get("evidence") or []
            if not isinstance(evs, list):
                rep.err(f, rp + ".evidence", "evidence must be an array")
                evs = []
            stats[dim][1] += 1
            if sc is not None:
                if not is_int(sc) or not 0 <= sc <= 5:
                    rep.err(f, rp + ".score", "score must be integer 0-5 or null (got %r)" % (sc,))
                elif not evs:
                    rep.err(f, rp, "non-null score %r has no evidence" % (sc,))
                if is_int(sc) and 0 <= sc <= 5 and evs:
                    stats[dim][0] += 1
            infos = [check_evidence(ctx, f, "%s.evidence[%d]" % (rp, j), e, need_strength=(dim == "intent_signal"))
                     for j, e in enumerate(evs)]
            infos = [e for e in infos if e]
            if dim == "intent_signal" and is_int(sc) and sc > 0 and infos:
                if sc > 2 and all(e.get("strength") == "weak" for e in infos):
                    rep.warn(f, rp, "intent_signal %d supported only by weak evidence (max 2 allowed)" % sc)
                dated = [parse_date(e.get("date")) for e in infos]
                if all(d is not None and months_between(d, ctx.today) > 36 for d in dated):
                    rep.warn(f, rp, "intent_signal supported only by evidence older than 36 months")
        # One event should not carry a whole profile: warn when a single URL is the only
        # support for three or more rated dimensions.
        sole = {}
        for dim, r in (b.get("ratings") or {}).items():
            if isinstance(r, dict) and r.get("score") is not None:
                urls = {e.get("url") for e in (r.get("evidence") or []) if isinstance(e, dict) and e.get("url")}
                if len(urls) == 1:
                    sole.setdefault(next(iter(urls)), []).append(dim)
        for u, dims in sorted(sole.items()):
            if len(dims) >= 3:
                rep.warn(f, bp + ".ratings", "one source is the only evidence for %d dimensions (%s): %s" % (len(dims), ", ".join(sorted(dims)), u))
        for j, nt in enumerate(b.get("need_tags") or []):
            np_ = "%s.need_tags[%d]" % (bp, j)
            if not isinstance(nt, dict):
                rep.err(f, np_, "need tag must be an object")
                continue
            if nt.get("tag") not in NEED_TAGS:
                rep.err(f, np_, "invalid need tag %r" % (nt.get("tag"),))
            evs = nt.get("evidence") or []
            if not evs:
                rep.warn(f, np_, "need tag without evidence is ignored by scoring")
            for k, e in enumerate(evs):
                check_evidence(ctx, f, "%s.evidence[%d]" % (np_, k), e)
        for j, nf in enumerate(b.get("negative_factors") or []):
            np_ = "%s.negative_factors[%d]" % (bp, j)
            if not isinstance(nf, dict):
                rep.err(f, np_, "negative factor must be an object")
                continue
            if not is_int(nf.get("severity")) or nf["severity"] not in (1, 2, 3):
                rep.err(f, np_ + ".severity", "severity must be 1, 2 or 3 (got %r)" % (nf.get("severity"),))
            for k, e in enumerate(nf.get("evidence") or []):
                check_evidence(ctx, f, "%s.evidence[%d]" % (np_, k), e)
        for j, sg in enumerate(b.get("recent_signals") or []):
            sp = "%s.recent_signals[%d]" % (bp, j)
            if not isinstance(sg, dict):
                rep.err(f, sp, "signal must be an object")
                continue
            check_date(ctx, f, sp + ".date", sg.get("date"), required=True)
            if sg.get("strength") not in STRENGTHS:
                rep.err(f, sp + ".strength", "invalid strength %r" % (sg.get("strength"),))
            if not is_url(sg.get("url")):
                rep.warn(f, sp + ".url", "signal url missing or not http(s)")
        for j, p in enumerate(b.get("pipeline") or []):
            if isinstance(p, dict) and p.get("url") and not is_url(p["url"]):
                rep.warn(f, "%s.pipeline[%d].url" % (bp, j), "pipeline url is not http(s)")
        cc = b.get("contact_channel")
        if cc is not None and (not isinstance(cc, dict) or not is_url(cc.get("url"))):
            rep.warn(f, bp + ".contact_channel", "contact_channel without an http(s) URL (use null if none found)")
    return stats


def check_deals(ctx, f, deals, universe_names):
    rep = ctx.rep
    if not isinstance(deals, list):
        rep.err(f, "$", "deals must be a JSON array")
        return
    seen = set()
    for i, d in enumerate(deals):
        if not isinstance(d, dict):
            rep.err(f, "%s[%d]" % (f, i), "deal must be an object")
            continue
        did = d.get("id")
        dp = "%s[%d:%s]" % (f, i, did)
        if not did:
            rep.err(f, dp, "missing id")
        elif did in seen:
            rep.err(f, dp, "duplicate deal id %r" % did)
        seen.add(did)
        check_date(ctx, f, dp + ".date", d.get("date"), required=True)
        if d.get("date") == "unknown":
            rep.err(f, dp + ".date", "deal date may not be \"unknown\"")
        up, tot = d.get("upfront_usd_m"), d.get("total_potential_usd_m")
        for k in ("upfront_usd_m", "equity_usd_m", "near_term_usd_m", "milestones_usd_m", "total_potential_usd_m"):
            if d.get(k) is not None and not is_num(d[k]):
                rep.err(f, dp + "." + k, "%s must be a number or null" % k)
        if is_num(up) and is_num(tot) and up > tot:
            rep.err(f, dp, "upfront_usd_m (%s) exceeds total_potential_usd_m (%s)" % (up, tot))
        if "deal_type" in d and d["deal_type"] not in DEAL_TYPES:
            rep.err(f, dp + ".deal_type", "invalid deal_type %r" % (d["deal_type"],))
        if "area" in d and d["area"] not in DEAL_AREAS:
            rep.err(f, dp + ".area", "invalid area %r" % (d["area"],))
        srcs = d.get("sources")
        if not isinstance(srcs, list) or not srcs:
            rep.err(f, dp + ".sources", "deal has no sources")
        else:
            for j, s in enumerate(srcs):
                sp = "%s.sources[%d]" % (dp, j)
                if not isinstance(s, dict) or not is_url(s.get("url")):
                    rep.err(f, sp, "source url missing or not http(s)")
                    continue
                if s.get("source_type") not in SOURCE_TYPES:
                    rep.err(f, sp, "invalid source_type %r" % (s.get("source_type"),))
                if "date" in s:
                    check_date(ctx, f, sp + ".date", s["date"])
                ctx.ev_total += 1
                ctx.ev_types[s.get("source_type")] += 1
                if isinstance(s.get("date"), str) and re.match(r"^\d{4}-\d{2}-\d{2}$", s["date"]) and parse_date(s["date"]):
                    ctx.ev_full_dates += 1
        for j, ps in enumerate(d.get("pre_deal_signals") or []):
            if isinstance(ps, dict):
                check_date(ctx, f, "%s.pre_deal_signals[%d].date" % (dp, j), ps.get("date"))
        if universe_names is not None and d.get("buyer") and d["buyer"] not in universe_names:
            rep.warn(f, dp + ".buyer", "buyer %r not found in universe.json" % d["buyer"])


def check_market(ctx, f, m):
    rep = ctx.rep
    if not isinstance(m, dict):
        rep.err(f, "$", "market.json must be an object")
        return
    for j, e in enumerate((m.get("benchmark") or {}).get("facts") or []):
        check_evidence(ctx, f, "benchmark.facts[%d]" % j, e)
    for j, s in enumerate(m.get("demand_signals") or []):
        for k, e in enumerate((s or {}).get("evidence") or []):
            check_evidence(ctx, f, "demand_signals[%d].evidence[%d]" % (j, k), e)
    for j, s in enumerate(m.get("differentiation") or []):
        if s.get("tag") not in NEED_TAGS:
            rep.err(f, "differentiation[%d].tag" % j, "invalid need tag %r" % (s.get("tag"),))
        for k, e in enumerate(s.get("evidence") or []):
            check_evidence(ctx, f, "differentiation[%d].evidence[%d]" % (j, k), e)
    for j, c in enumerate(m.get("competitive_landscape") or []):
        if not is_url((c or {}).get("url")):
            rep.warn(f, "competitive_landscape[%d].url" % j, "url missing or not http(s)")


def check_universe(ctx, f, u):
    names = set()
    if isinstance(u, dict) and isinstance(u.get("companies"), list):
        u = u["companies"]
    if not isinstance(u, list):
        ctx.rep.err(f, "$", "universe must be a JSON array")
        return None
    for i, c in enumerate(u):
        if not isinstance(c, dict) or not c.get("company"):
            ctx.rep.err(f, "%s[%d]" % (f, i), "universe entry needs a company name")
            continue
        if c["company"] in names:
            ctx.rep.err(f, "%s[%d]" % (f, i), "duplicate company %r" % c["company"])
        names.add(c["company"])
    return names


def check_snapshot(ctx, f, s):
    if not isinstance(s, dict) or not isinstance(s.get("companies"), dict):
        ctx.rep.err(f, "$", "pipeline_snapshot.json needs a 'companies' object")


def check_scores(ctx, f, s):
    rep = ctx.rep
    if not isinstance(s, dict) or not isinstance(s.get("buyers"), list) or not isinstance(s.get("meta"), dict):
        rep.err(f, "$", "scores.json needs 'meta' object and 'buyers' array")
        return
    for i, b in enumerate(s["buyers"]):
        bp = "%s[%d:%s]" % (f, i, b.get("company"))
        o = b.get("opportunity_score")
        if o is not None and not (is_num(o) and 0 <= o <= 100):
            rep.err(f, bp, "opportunity_score out of range 0-100: %r" % (o,))
        c = b.get("coverage")
        if not (is_num(c) and 0 <= c <= 1.0000001):
            rep.err(f, bp, "coverage out of range 0-1: %r" % (c,))
        for dim in (b.get("dimensions") or {}):
            if dim not in DIMS:
                rep.err(f, bp, "unknown dimension %r in scores" % dim)


def load(rep, path, name):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), True
    except json.JSONDecodeError as e:
        rep.err(name, "$", "unparseable JSON: %s" % e)
    except (OSError, UnicodeDecodeError) as e:
        rep.err(name, "$", "cannot read file: %s" % e)
    return None, False


def validate_run(run, today):
    rep = Report()
    ctx = Ctx(rep, today)
    found = []
    stats = {"dimension_known_share": {}, "evidence_by_source_type": {}, "evidence_full_date_share": None,
             "evidence_total": 0, "files_checked": found}
    universe_names = None
    p = os.path.join(run, "universe.json")
    if os.path.isfile(p):
        found.append("universe.json")
        data, ok = load(rep, p, "universe.json")
        if ok:
            universe_names = check_universe(ctx, "universe.json", data)
    buyer_files = []
    if os.path.isfile(os.path.join(run, "buyers.json")):
        buyer_files = ["buyers.json"]
    else:
        buyer_files = sorted(os.path.relpath(x, run).replace(os.sep, "/")
                             for x in glob.glob(os.path.join(run, "parts", "buyers_*.json")))
    dim_stats = {d: [0, 0] for d in DIMS}
    for bf in buyer_files:
        found.append(bf)
        data, ok = load(rep, os.path.join(run, bf), bf)
        if ok:
            st = check_buyers(ctx, bf, data, universe_names)
            for d in DIMS:
                dim_stats[d][0] += st[d][0]
                dim_stats[d][1] += st[d][1]
    for name, fn in (("deals.json", lambda f, d: check_deals(ctx, f, d, universe_names)),
                     ("market.json", lambda f, d: check_market(ctx, f, d)),
                     ("pipeline_snapshot.json", lambda f, d: check_snapshot(ctx, f, d)),
                     ("scores.json", lambda f, d: check_scores(ctx, f, d))):
        fp = os.path.join(run, name)
        if os.path.isfile(fp):
            found.append(name)
            data, ok = load(rep, fp, name)
            if ok:
                fn(name, data)
    stats["dimension_known_share"] = {d: (round(k / t, 3) if t else None) for d, (k, t) in dim_stats.items()}
    stats["dimension_counts"] = {d: {"known": k, "rated_entries": t} for d, (k, t) in dim_stats.items()}
    stats["evidence_by_source_type"] = dict(sorted(ctx.ev_types.items()))
    stats["evidence_total"] = ctx.ev_total
    stats["evidence_full_date_share"] = round(ctx.ev_full_dates / ctx.ev_total, 3) if ctx.ev_total else None
    return rep, stats


def print_report(rep, stats, run, strict):
    out = ["Validation report for %s" % run, "Files checked: %s" % (", ".join(stats["files_checked"]) or "(none found)")]
    for level in ("error", "warning"):
        items = rep.of(level)
        out.append("")
        out.append("%sS (%d)" % (level.upper(), len(items)))
        for _, f, pth, m in items:
            out.append("  [%s] %s: %s" % (f, pth, m))
        if not items:
            out.append("  none")
    out.append("")
    out.append("Coverage statistics")
    out.append("  Share of buyers with a known score, per dimension:")
    for d in DIMS:
        v = stats["dimension_known_share"].get(d)
        c = stats["dimension_counts"][d]
        out.append("    %-22s %s (%d of %d)" % (d, "n/a" if v is None else "%.0f%%" % (100 * v), c["known"], c["rated_entries"]))
    out.append("  Evidence objects by source_type (total %d):" % stats["evidence_total"])
    for k, v in stats["evidence_by_source_type"].items():
        out.append("    %-24s %d" % (k, v))
    sh = stats["evidence_full_date_share"]
    out.append("  Evidence with full YYYY-MM-DD dates: %s" % ("n/a" if sh is None else "%.0f%%" % (100 * sh)))
    n_err = len(rep.of("error")) + (len(rep.of("warning")) if strict else 0)
    out.append("")
    out.append("RESULT: %s" % ("FAIL" if n_err else "OK"))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate a run directory against the data contract.")
    ap.add_argument("--run", required=True, help="run directory")
    ap.add_argument("--strict", action="store_true", help="treat warnings as errors")
    ap.add_argument("--json", help="write machine-readable report to this path")
    ap.add_argument("--today", help="override today's date (YYYY-MM-DD), mainly for tests")
    a = ap.parse_args(argv)
    if not os.path.isdir(a.run):
        print("error: run directory not found: %s" % a.run, file=sys.stderr)
        return 2
    try:
        today = dt.date.fromisoformat(a.today) if a.today else dt.date.today()
    except ValueError:
        print("error: --today must be YYYY-MM-DD", file=sys.stderr)
        return 2
    rep, stats = validate_run(a.run, today)
    text = print_report(rep, stats, a.run, a.strict)
    try:
        print(text)
    except UnicodeEncodeError:
        print(text.encode("ascii", "replace").decode())
    n_err = len(rep.of("error")) + (len(rep.of("warning")) if a.strict else 0)
    if a.json:
        doc = {"run": a.run, "strict": a.strict, "ok": n_err == 0,
               "errors": [{"file": f, "path": p, "message": m} for _, f, p, m in rep.of("error")],
               "warnings": [{"file": f, "path": p, "message": m} for _, f, p, m in rep.of("warning")],
               "stats": stats}
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=2, sort_keys=True)
            fh.write("\n")
    return 1 if n_err else 0


if __name__ == "__main__":
    sys.exit(main())
