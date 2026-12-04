#!/usr/bin/env python3
"""Opportunity Radar: compare two run directories and report what changed.

Usage:
  python3 scripts/diff_runs.py --prev runs/<slug>/<old-date> --curr runs/<slug>/<new-date>
      --out radar.md [--json radar.json] [--rank-threshold 3] [--score-threshold 5]

Reads scores.json, buyers.json, deals.json, market.json from each directory when present.
Categories missing from the previous run are reported as "not comparable", not as changes.
Exit codes: 0 ok, 2 input error.
"""
import argparse
import json
import os
import sys

DIMS = ["strategy_fit", "pipeline_gap", "tech_complementarity", "deal_history",
        "intent_signal", "financial_capacity", "commercial_reach"]
PHASE_ORDER = ["preclinical", "phase 1", "phase 2", "phase 3", "filed", "marketed", "discontinued"]


def load_run(path):
    run = {"path": path, "files": []}
    for name, key in (("scores.json", "scores"), ("buyers.json", "buyers"),
                      ("deals.json", "deals"), ("market.json", "market")):
        fp = os.path.join(path, name)
        run[key] = None
        if os.path.isfile(fp):
            try:
                with open(fp, encoding="utf-8") as fh:
                    run[key] = json.load(fh)
                run["files"].append(name)
            except (json.JSONDecodeError, OSError) as e:
                raise SystemExit("error: cannot parse %s: %s" % (fp, e))
    return run


def by_company(items):
    return {x["company"]: x for x in (items or []) if isinstance(x, dict) and x.get("company")}


def names_of(run):
    names = set()
    if run["scores"]:
        names |= set(by_company(run["scores"].get("buyers")))
    if run["buyers"]:
        names |= set(by_company(run["buyers"]))
    return names


def dim_scores(company, run):
    """dimension -> score (None = Unknown) from scores.json, else from buyers.json ratings."""
    sc = by_company((run["scores"] or {}).get("buyers")).get(company)
    if sc:
        return {d: (sc.get("dimensions", {}).get(d) or {}).get("score") for d in DIMS}
    b = by_company(run["buyers"]).get(company)
    if b:
        return {d: ((b.get("ratings") or {}).get(d) or {}).get("score") for d in DIMS}
    return None


def fmt_s(v):
    return "Unknown" if v is None else str(v)


def num(v):
    return "n/a" if v is None else ("%g" % v)


def phase_rank(p):
    p = (p or "").strip().lower()
    return PHASE_ORDER.index(p) if p in PHASE_ORDER else -1


def diff(prev, curr, rank_thr, score_thr):
    R = {"meta": {"prev": prev["path"], "curr": curr["path"], "prev_files": prev["files"],
                  "curr_files": curr["files"], "rank_threshold": rank_thr, "score_threshold": score_thr},
         "not_comparable": {}}
    pn, cn = names_of(prev), names_of(curr)
    comparable_buyers = bool(prev["scores"] or prev["buyers"])
    R["new_buyers"] = sorted(cn - pn) if comparable_buyers else []
    R["removed_buyers"] = sorted(pn - cn) if comparable_buyers else []
    if not comparable_buyers:
        R["not_comparable"]["buyers"] = "previous run has neither scores.json nor buyers.json"
    common = sorted(pn & cn)

    # rank / score moves
    moves = []
    if prev["scores"] and curr["scores"]:
        ps, cs = by_company(prev["scores"]["buyers"]), by_company(curr["scores"]["buyers"])
        for c in common:
            if c not in ps or c not in cs:
                continue
            a, b = ps[c], cs[c]
            ra, rb = a.get("rank"), b.get("rank")
            oa, ob = a.get("opportunity_score"), b.get("opportunity_score")
            rank_delta = (ra - rb) if (ra is not None and rb is not None) else None  # positive = moved up
            score_delta = round(ob - oa, 2) if (oa is not None and ob is not None) else None
            status_change = (ra is None) != (rb is None)
            big_rank = rank_delta is not None and abs(rank_delta) >= rank_thr
            big_score = score_delta is not None and abs(score_delta) >= score_thr
            if big_rank or big_score or status_change:
                da, db = dim_scores(c, prev) or {}, dim_scores(c, curr) or {}
                changes = []
                for d in DIMS:
                    x, y = da.get(d), db.get(d)
                    if x != y:
                        changes.append({"dimension": d, "prev": x, "curr": y,
                                        "delta": (y - x) if (x is not None and y is not None) else None})
                moves.append({"company": c, "prev_rank": ra, "curr_rank": rb, "rank_change": rank_delta,
                              "prev_score": oa, "curr_score": ob, "score_change": score_delta,
                              "ranking_status_changed": status_change, "dimension_changes": changes})
        moves.sort(key=lambda m: (-(abs(m["rank_change"]) if m["rank_change"] is not None else 0), m["company"]))
        R["rank_moves"] = moves
    else:
        R["rank_moves"] = []
        R["not_comparable"]["rank_moves"] = "scores.json missing in %s" % (
            "prev" if not prev["scores"] else "curr")

    # confidence label changes
    cl = []
    if prev["scores"] and curr["scores"]:
        ps, cs = by_company(prev["scores"]["buyers"]), by_company(curr["scores"]["buyers"])
        for c in common:
            if c in ps and c in cs and ps[c].get("confidence_label") != cs[c].get("confidence_label"):
                cl.append({"company": c, "prev": ps[c].get("confidence_label"), "curr": cs[c].get("confidence_label"),
                           "prev_confidence": ps[c].get("evidence_confidence"),
                           "curr_confidence": cs[c].get("evidence_confidence")})
    R["confidence_changes"] = cl
    if not (prev["scores"] and curr["scores"]):
        R["not_comparable"]["confidence_changes"] = "scores.json missing in prev or curr"

    # buyers.json based categories
    pos, pipe, sigs, negs = [], [], [], []
    if prev["buyers"] and curr["buyers"]:
        pb, cb = by_company(prev["buyers"]), by_company(curr["buyers"])
        for c in common:
            if c not in pb or c not in cb:
                continue
            a, b = pb[c], cb[c]
            if a.get("obesity_position") != b.get("obesity_position"):
                pos.append({"company": c, "prev": a.get("obesity_position"), "curr": b.get("obesity_position")})
            pa = {(p.get("asset") or "").strip().lower(): p for p in a.get("pipeline") or [] if isinstance(p, dict)}
            pc = {(p.get("asset") or "").strip().lower(): p for p in b.get("pipeline") or [] if isinstance(p, dict)}
            ch = {"new_assets": [], "removed_assets": [], "phase_changes": [], "newly_discontinued": []}
            for k in sorted(pc):
                cur = pc[k]
                old = pa.get(k)
                disc = (cur.get("phase") or "").lower() == "discontinued"
                if old is None:
                    entry = {"asset": cur.get("asset"), "phase": cur.get("phase"), "mechanism": cur.get("mechanism")}
                    (ch["newly_discontinued"] if disc else ch["new_assets"]).append(
                        dict(entry, note="new in this run, already discontinued") if disc else entry)
                elif (old.get("phase") or "").lower() != (cur.get("phase") or "").lower():
                    if disc:
                        ch["newly_discontinued"].append({"asset": cur.get("asset"), "prev_phase": old.get("phase"),
                                                         "phase": cur.get("phase")})
                    else:
                        ch["phase_changes"].append({"asset": cur.get("asset"), "prev_phase": old.get("phase"),
                                                    "curr_phase": cur.get("phase"),
                                                    "direction": "advanced" if phase_rank(cur.get("phase")) > phase_rank(old.get("phase")) else "changed"})
            for k in sorted(pa):
                if k not in pc:
                    ch["removed_assets"].append({"asset": pa[k].get("asset"), "phase": pa[k].get("phase")})
            if any(ch.values()):
                pipe.append(dict(ch, company=c))
            ps_ = {(s.get("date"), s.get("url")) for s in a.get("recent_signals") or [] if isinstance(s, dict)}
            for s in b.get("recent_signals") or []:
                if isinstance(s, dict) and (s.get("date"), s.get("url")) not in ps_:
                    sigs.append({"company": c, "date": s.get("date"), "signal": s.get("signal"),
                                 "strength": s.get("strength"), "url": s.get("url")})
            pn_ = {(n.get("factor") or "").strip().lower(): n for n in a.get("negative_factors") or [] if isinstance(n, dict)}
            for n in b.get("negative_factors") or []:
                if not isinstance(n, dict):
                    continue
                k = (n.get("factor") or "").strip().lower()
                if k not in pn_:
                    negs.append({"company": c, "factor": n.get("factor"), "severity": n.get("severity"), "change": "new"})
                elif pn_[k].get("severity") != n.get("severity"):
                    negs.append({"company": c, "factor": n.get("factor"), "severity": n.get("severity"),
                                 "prev_severity": pn_[k].get("severity"), "change": "severity_changed"})
        sigs.sort(key=lambda x: (x["company"], str(x["date"]), str(x["url"])))
        negs.sort(key=lambda x: (x["company"], str(x["factor"])))
    else:
        for k in ("obesity_position_changes", "pipeline_changes", "new_signals", "new_negative_factors"):
            R["not_comparable"][k] = "buyers.json missing in %s" % ("prev" if not prev["buyers"] else "curr")
    R["obesity_position_changes"], R["pipeline_changes"] = pos, pipe
    R["new_signals"], R["new_negative_factors"] = sigs, negs

    # deals
    nd = []
    if prev["deals"] is not None and curr["deals"] is not None:
        old_ids = {d.get("id") for d in prev["deals"] if isinstance(d, dict)}
        for d in curr["deals"]:
            if isinstance(d, dict) and d.get("id") not in old_ids:
                nd.append({k: d.get(k) for k in ("id", "date", "buyer", "seller", "asset", "deal_type", "territory",
                                                 "upfront_usd_m", "equity_usd_m", "near_term_usd_m", "milestones_usd_m",
                                                 "total_potential_usd_m", "area")})
        nd.sort(key=lambda x: (str(x["date"]), str(x["id"])))
    else:
        R["not_comparable"]["new_deals"] = "deals.json missing in %s" % ("prev" if prev["deals"] is None else "curr")
    R["new_deals"] = nd

    # competitive landscape
    land = {"added": [], "removed": [], "phase_changed": []}
    pm, cm = prev["market"], curr["market"]
    if pm is not None and cm is not None:
        key = lambda x: ((x.get("asset") or "").strip().lower(), (x.get("company") or "").strip().lower())
        po = {key(x): x for x in pm.get("competitive_landscape") or [] if isinstance(x, dict)}
        co = {key(x): x for x in cm.get("competitive_landscape") or [] if isinstance(x, dict)}
        for k in sorted(co):
            if k not in po:
                land["added"].append({"asset": co[k].get("asset"), "company": co[k].get("company"), "phase": co[k].get("phase")})
            elif (po[k].get("phase") or "") != (co[k].get("phase") or ""):
                land["phase_changed"].append({"asset": co[k].get("asset"), "company": co[k].get("company"),
                                              "prev_phase": po[k].get("phase"), "curr_phase": co[k].get("phase")})
        for k in sorted(po):
            if k not in co:
                land["removed"].append({"asset": po[k].get("asset"), "company": po[k].get("company"), "phase": po[k].get("phase")})
    else:
        R["not_comparable"]["competitive_landscape"] = "market.json missing in %s" % ("prev" if pm is None else "curr")
    R["competitive_landscape"] = land
    return R


# ---------------------------------------------------------------- markdown
def money(v):
    return "undisclosed" if v is None else "USD %gm" % v


def md_section(title, key, R, lines_fn, empty=None):
    out = ["## " + title, ""]
    nc = R["not_comparable"].get(key)
    if nc:
        out.append("Not comparable: %s." % nc)
    else:
        lines = lines_fn()
        out.extend(lines if lines else ["none"])
    out.append("")
    return out


def to_markdown(R):
    m = R["meta"]
    o = ["# Opportunity Radar", "",
         "- Previous run: `%s` (files: %s)" % (m["prev"], ", ".join(m["prev_files"]) or "none"),
         "- Current run: `%s` (files: %s)" % (m["curr"], ", ".join(m["curr_files"]) or "none"),
         "- Rank threshold: %d places; score threshold: %g points" % (m["rank_threshold"], m["score_threshold"]),
         "- Scores are relative opportunity rankings, not calibrated deal probabilities.", ""]

    def new_removed():
        l = []
        if R["new_buyers"]:
            l.append("- New: " + ", ".join(R["new_buyers"]))
        if R["removed_buyers"]:
            l.append("- Removed: " + ", ".join(R["removed_buyers"]))
        return l
    o += md_section("New and removed buyers", "buyers", R, new_removed)

    def moves():
        l = []
        for x in R["rank_moves"]:
            rk = "rank %s -> %s" % (num(x["prev_rank"]) if x["prev_rank"] is not None else "unranked",
                                    num(x["curr_rank"]) if x["curr_rank"] is not None else "unranked")
            if x["rank_change"]:
                rk += " (%s%d)" % ("+" if x["rank_change"] > 0 else "", x["rank_change"])
            sc = "score %s -> %s" % (num(x["prev_score"]), num(x["curr_score"]))
            if x["score_change"] is not None:
                sc += " (%+g)" % x["score_change"]
            l.append("- **%s**: %s; %s" % (x["company"], rk, sc))
            for d in x["dimension_changes"]:
                dl = "" if d["delta"] is None else " (%+d)" % d["delta"]
                l.append("  - %s: %s -> %s%s" % (d["dimension"], fmt_s(d["prev"]), fmt_s(d["curr"]), dl))
        return l
    o += md_section("Rank and score moves", "rank_moves", R, moves)

    o += md_section("Obesity position changes", "obesity_position_changes", R,
                    lambda: ["- **%s**: %s -> %s" % (x["company"], x["prev"], x["curr"]) for x in R["obesity_position_changes"]])

    def pipe():
        l = []
        for x in R["pipeline_changes"]:
            l.append("- **%s**" % x["company"])
            for a in x["new_assets"]:
                l.append("  - new asset: %s (%s)" % (a["asset"], a["phase"]))
            for a in x["phase_changes"]:
                l.append("  - phase change: %s %s -> %s" % (a["asset"], a["prev_phase"], a["curr_phase"]))
            for a in x["newly_discontinued"]:
                l.append("  - newly discontinued: %s%s" % (a["asset"], " (was %s)" % a["prev_phase"] if a.get("prev_phase") else " (new in this run)"))
            for a in x["removed_assets"]:
                l.append("  - removed from pipeline list: %s (%s)" % (a["asset"], a["phase"]))
        return l
    o += md_section("Pipeline changes", "pipeline_changes", R, pipe)

    o += md_section("New recent signals", "new_signals", R,
                    lambda: ["- **%s** %s [%s]: %s <%s>" % (x["company"], x["date"], x["strength"], x["signal"], x["url"]) for x in R["new_signals"]])
    o += md_section("New or changed negative factors", "new_negative_factors", R,
                    lambda: ["- **%s**: %s (severity %s%s)" % (x["company"], x["factor"], x["severity"],
                             ", was %s" % x["prev_severity"] if x["change"] == "severity_changed" else "") for x in R["new_negative_factors"]])
    o += md_section("New deals", "new_deals", R,
                    lambda: ["- %s %s: %s <- %s, %s, %s, %s; upfront %s, total potential %s" % (
                        x["date"], x["id"], x["buyer"], x["seller"], x["asset"], x["deal_type"], x["territory"],
                        money(x["upfront_usd_m"]), money(x["total_potential_usd_m"])) for x in R["new_deals"]])

    def land():
        L, l = R["competitive_landscape"], []
        for a in L["added"]:
            l.append("- added: %s (%s), %s" % (a["asset"], a["company"], a["phase"]))
        for a in L["removed"]:
            l.append("- removed: %s (%s), %s" % (a["asset"], a["company"], a["phase"]))
        for a in L["phase_changed"]:
            l.append("- phase change: %s (%s) %s -> %s" % (a["asset"], a["company"], a["prev_phase"], a["curr_phase"]))
        return l
    o += md_section("Competitive landscape changes", "competitive_landscape", R, land)
    o += md_section("Confidence label changes", "confidence_changes", R,
                    lambda: ["- **%s**: %s (%s) -> %s (%s)" % (x["company"], x["prev"], num(x["prev_confidence"]),
                                                              x["curr"], num(x["curr_confidence"])) for x in R["confidence_changes"]])
    return "\n".join(o).rstrip() + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Opportunity Radar: diff two run directories.")
    ap.add_argument("--prev", required=True, help="previous run directory")
    ap.add_argument("--curr", required=True, help="current run directory")
    ap.add_argument("--out", required=True, help="radar markdown output")
    ap.add_argument("--json", help="radar JSON output")
    ap.add_argument("--rank-threshold", type=int, default=3, help="minimum rank move to report (default 3)")
    ap.add_argument("--score-threshold", type=float, default=5.0, help="minimum opportunity-score move in points to report (default 5)")
    a = ap.parse_args(argv)
    for d in (a.prev, a.curr):
        if not os.path.isdir(d):
            print("error: run directory not found: %s" % d, file=sys.stderr)
            return 2
    R = diff(load_run(a.prev), load_run(a.curr), a.rank_threshold, a.score_threshold)
    with open(a.out, "w", encoding="utf-8") as fh:
        fh.write(to_markdown(R))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(R, fh, ensure_ascii=False, indent=2, sort_keys=True)
            fh.write("\n")
    print("radar written to %s" % a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
