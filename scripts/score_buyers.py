#!/usr/bin/env python3
"""Buyer Scoring Model: transparent, configurable opportunity ranking.

Usage:
  python3 scripts/score_buyers.py --buyers run/buyers.json --out run/scores.json
      [--config config/scoring.json] [--preset NAME] [--weights "a=0.2,b=0.1"]
      [--scenario "oral_or_convenient_dosing,muscle_preservation"]
      [--as-of YYYY-MM-DD] [--csv run/scores.csv]

Formula (references/schemas.md section 9):
  opportunity = 100 * sum(w_d * r_d / 5 for known d) / sum(w_d for known d) - penalty
  penalty     = min(cap, points_per_severity * sum(severity))
  coverage    = sum(w_d for known d)           (weights renormalised to sum 1)
Scores are relative opportunity rankings, not calibrated deal probabilities.
Exit codes: 0 ok, 2 input/config error.
"""
import argparse
import csv
import datetime as dt
import json
import sys
from pathlib import Path

DISCLAIMER = "Scores are relative opportunity rankings, not calibrated deal probabilities."
DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "scoring.json"


class InputError(Exception):
    pass


# ---------------------------------------------------------------- dates
def parse_date(s):
    """Return a date for YYYY-MM-DD, YYYY-MM (mid-month, 15th), YYYY (1 July); None otherwise."""
    if not isinstance(s, str):
        return None
    s = s.strip()
    try:
        if len(s) == 10:
            return dt.date.fromisoformat(s)
        if len(s) == 7 and s[4] == "-":
            return dt.date(int(s[:4]), int(s[5:7]), 15)
        if len(s) == 4 and s.isdigit():
            return dt.date(int(s), 7, 1)
    except ValueError:
        return None
    return None


def age_months(date_str, as_of):
    d = parse_date(date_str)
    if d is None:
        return None
    return max(0.0, (as_of - d).days / 30.4375)


def recency_factor(date_str, cfg, as_of):
    age = age_months(date_str, as_of)
    if age is None:
        return float(cfg["unknown_date_factor"])
    for step in sorted(cfg["recency_factor"], key=lambda x: x["max_age_months"]):
        if age <= step["max_age_months"]:
            return float(step["factor"])
    return float(cfg["recency_factor"][-1]["factor"])


def evidence_strength(ev, cfg, as_of):
    tier = cfg["source_tier_weight"].get(ev.get("source_type"), cfg["source_tier_weight"].get("other", 0.4))
    return float(tier) * recency_factor(ev.get("date"), cfg, as_of)


def ev_list(x):
    return [e for e in (x or []) if isinstance(e, dict)]


# ---------------------------------------------------------------- weights
def final_weights(cfg, preset=None, inline=None):
    w = dict(cfg["weights"])
    if preset:
        presets = cfg.get("presets", {})
        if preset not in presets:
            raise InputError("unknown preset %r (available: %s)" % (preset, ", ".join(sorted(presets))))
        w.update(presets[preset]["weights"])
    if inline:
        w.update(inline)
    for k, v in w.items():
        if v < 0:
            raise InputError("negative weight for %s" % k)
    total = sum(w.values())
    if total <= 0:
        raise InputError("weights sum to zero")
    return {k: v / total for k, v in w.items()}


def parse_inline_weights(text, cfg):
    out = {}
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise InputError("bad --weights item %r (want name=value)" % part)
        k, v = part.split("=", 1)
        k = k.strip()
        if k not in cfg["weights"]:
            raise InputError("unknown dimension in --weights: %r" % k)
        try:
            out[k] = float(v)
        except ValueError:
            raise InputError("bad weight value %r for %s" % (v, k))
    return out


# ---------------------------------------------------------------- scoring
def scenario_rating(overlap, n_scenario, cfg):
    """Rating from the share of scenario tags the buyer has publicly said it wants."""
    frac = (overlap / n_scenario) if n_scenario else 0.0
    for step in sorted(cfg["scenario_fraction_to_rating"], key=lambda x: -x["min_fraction"]):
        if frac >= step["min_fraction"] - 1e-12:
            return step["rating"]
    return None


def evaluate_dimension(dim, rating, buyer, scenario, cfg, as_of):
    """Return dict: score (None if unknown), n_evidence, best, source, wo_evidence."""
    rating = rating if isinstance(rating, dict) else {}
    if dim == "tech_complementarity" and scenario:
        evidenced = {}
        for nt in buyer.get("need_tags") or []:
            if isinstance(nt, dict) and ev_list(nt.get("evidence")):
                evidenced.setdefault(nt.get("tag"), []).extend(ev_list(nt["evidence"]))
        hit = sorted(set(scenario) & set(evidenced))
        if not evidenced:
            # No evidenced needs at all: we do not know what this buyer wants, which is Unknown,
            # not a poor fit. Only a buyer with stated needs that miss the scenario scores low.
            return {"score": None, "n_evidence": 0, "best": 0.0, "source": "scenario",
                    "wo_evidence": False, "overlap": []}
        evs = [e for t in hit for e in evidenced[t]] or [e for es in evidenced.values() for e in es]
        return {"score": scenario_rating(len(hit), len(set(scenario)), cfg), "n_evidence": len(evs),
                "best": max([evidence_strength(e, cfg, as_of) for e in evs], default=0.0),
                "source": "scenario", "wo_evidence": False, "overlap": hit}
    score = rating.get("score")
    evs = ev_list(rating.get("evidence"))
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        score = None
    wo = False
    if score is not None and not evs:
        score, wo = None, True
    best = max([evidence_strength(e, cfg, as_of) for e in evs], default=0.0) if score is not None else 0.0
    return {"score": score, "n_evidence": len(evs), "best": best, "source": "profile", "wo_evidence": wo}


def label_for(conf, cfg):
    for step in sorted(cfg["confidence_labels"], key=lambda x: -x["min"]):
        if conf >= step["min"]:
            return step["label"]
    return cfg["confidence_labels"][-1]["label"]


def weighted_mean_known(components, scores):
    num = den = 0.0
    for dim, w in components.items():
        s = scores.get(dim)
        if s is not None:
            num += w * s
            den += w
    return None if den == 0 else 100.0 * num / den / 5.0


def score_buyer(buyer, cfg, weights, scenario, as_of):
    dims = list(cfg["weights"].keys())
    scale = float(cfg.get("rating_scale_max", 5))
    ratings = buyer.get("ratings") or {}
    ev = {d: evaluate_dimension(d, ratings.get(d), buyer, scenario, cfg, as_of) for d in dims}
    flags = []
    details = {}
    # Asset-kind calibration: evidence that is only about generics/biosimilars of existing
    # molecules shows commitment to the category, not appetite for an innovative asset.
    caps = (cfg.get("basis_caps") or {}).get(buyer.get("evidence_basis") or "")
    capped = {}
    if caps and cfg.get("_asset_kind", "innovative") == "innovative":
        for d, cap in caps.items():
            if d in ev and ev[d]["score"] is not None and ev[d]["score"] > cap:
                capped[d] = {"from": ev[d]["score"], "to": cap}
                ev[d]["score"] = cap
    if capped:
        flags.append("capped_generic_basis")
        details["capped_generic_basis"] = capped
    known = [d for d in dims if ev[d]["score"] is not None]
    wsum = sum(weights[d] for d in known)
    coverage = wsum

    if wsum > 0:
        pre = 100.0 * sum(weights[d] * ev[d]["score"] / scale for d in known) / wsum
    else:
        pre = None
    sev = [n.get("severity") for n in (buyer.get("negative_factors") or []) if isinstance(n, dict)]
    sev = [s for s in sev if isinstance(s, (int, float)) and not isinstance(s, bool)]
    pen = cfg["penalty"]
    penalty = min(pen["cap"], pen["points_per_severity"] * sum(sev))
    opportunity = None if pre is None else max(0.0, pre - penalty)

    dim_out = {}
    for d in dims:
        e = ev[d]
        if d in known and wsum > 0:
            wn = weights[d] / wsum
            contrib = 100.0 * wn * e["score"] / scale
        else:
            wn, contrib = 0.0, 0.0
        entry = {"score": e["score"], "weight": round(wn, 4), "contribution": round(contrib, 2),
                 "n_evidence": e["n_evidence"], "source": e["source"]}
        if "overlap" in e:
            entry["scenario_overlap"] = e["overlap"]
        if d in capped:
            entry["capped_from"] = capped[d]["from"]
        dim_out[d] = entry

    conf = 100.0 * sum(weights[d] * ev[d]["best"] for d in dims if ev[d]["score"] is not None)

    scores = {d: ev[d]["score"] for d in dims}
    mp = cfg["mapping"]
    x_fit = weighted_mean_known(mp["x_fit"], scores)
    y_int = weighted_mean_known(mp["y_intent"], scores)
    bubble = scores.get(mp["bubble"])

    if coverage < cfg["min_coverage_for_ranking"] - 1e-9:
        flags.append("insufficient_coverage")
    intent = ev.get("intent_signal", {}).get("score")
    intent_ev = ev_list((ratings.get("intent_signal") or {}).get("evidence")) if isinstance(ratings.get("intent_signal"), dict) else []
    if intent is not None and intent > 2 and intent_ev and all(e.get("strength") in (None, "weak") for e in intent_ev):
        flags.append("weak_signals_only_but_intent_above_2")
    wo = [d for d in dims if ev[d]["wo_evidence"]]
    if wo:
        flags.append("score_without_evidence")
        details["score_without_evidence"] = wo
    if any(s == 3 for s in sev):
        flags.append("has_severity3_negative")

    r = lambda v, n: None if v is None else round(v, n)
    out = {
        "company": buyer.get("company"), "rank": None,
        "opportunity_score": r(opportunity, 2), "coverage": round(coverage, 4),
        "penalty_points": round(penalty, 2), "evidence_confidence": round(conf, 2),
        "confidence_label": label_for(round(conf, 2), cfg),
        "map": {"x_fit": r(x_fit, 2), "y_intent": r(y_int, 2), "bubble": bubble},
        "dimensions": dim_out,
        "unknown_dimensions": [d for d in dims if d not in known],
        "flags": flags,
    }
    if details:
        out["flag_details"] = details
    return out


def score_all(buyers, cfg, weights, scenario, as_of):
    scored = [score_buyer(b, cfg, weights, scenario, as_of) for b in buyers]
    ranked = [s for s in scored if "insufficient_coverage" not in s["flags"] and s["opportunity_score"] is not None]
    rest = [s for s in scored if s not in ranked]
    ranked.sort(key=lambda s: (-s["opportunity_score"], -s["evidence_confidence"], s["company"] or ""))
    rest.sort(key=lambda s: (-(s["opportunity_score"] if s["opportunity_score"] is not None else -1),
                             -s["evidence_confidence"], s["company"] or ""))
    for i, s in enumerate(ranked, 1):
        s["rank"] = i
    return ranked + rest


def build_output(buyers, cfg, preset=None, inline=None, scenario=None, as_of=None):
    as_of = as_of or dt.date.today()
    weights = final_weights(cfg, preset, inline)
    scenario = sorted(set(scenario or []))
    bad = [t for t in scenario if t not in cfg["need_tags"]]
    if bad:
        raise InputError("unknown scenario tag(s): %s (allowed: %s)" % (", ".join(bad), ", ".join(cfg["need_tags"])))
    out = score_all(buyers, cfg, weights, scenario, as_of)
    meta = {
        "config_version": cfg.get("version"),
        "weights": {k: round(v, 6) for k, v in weights.items()},
        "preset": preset, "weights_override": inline or None,
        "scenario": scenario or None, "as_of": as_of.isoformat(),
        "asset_kind": cfg.get("_asset_kind", "innovative"), "basis_caps": cfg.get("basis_caps") or {},
        "counts": {"buyers": len(out), "ranked": sum(1 for s in out if s["rank"] is not None),
                   "unranked": sum(1 for s in out if s["rank"] is None)},
        "min_coverage_for_ranking": cfg["min_coverage_for_ranking"],
        "disclaimer": DISCLAIMER,
    }
    return {"meta": meta, "buyers": out}


CSV_COLS = ["rank", "company", "opportunity_score", "coverage", "penalty_points", "evidence_confidence",
            "confidence_label", "x_fit", "y_intent", "bubble"]


def write_csv(path, result, cfg):
    dims = list(cfg["weights"].keys())
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(CSV_COLS + dims + ["unknown_dimensions", "flags"])
        for b in result["buyers"]:
            row = [b["rank"], b["company"], b["opportunity_score"], b["coverage"], b["penalty_points"],
                   b["evidence_confidence"], b["confidence_label"], b["map"]["x_fit"], b["map"]["y_intent"],
                   b["map"]["bubble"]]
            row += [b["dimensions"][d]["score"] for d in dims]
            row += [";".join(b["unknown_dimensions"]), ";".join(b["flags"])]
            w.writerow(["" if v is None else v for v in row])


def load_json(path, what):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        raise InputError("%s not found: %s" % (what, path))
    except json.JSONDecodeError as e:
        raise InputError("%s is not valid JSON (%s): %s" % (what, e, path))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Transparent, configurable Buyer Scoring Model. " + DISCLAIMER)
    ap.add_argument("--buyers", required=True, help="buyers.json (array of buyer profiles)")
    ap.add_argument("--config", default=str(DEFAULT_CONFIG), help="scoring config (default: config/scoring.json in the skill root)")
    ap.add_argument("--preset", help="named weight preset from config.presets")
    ap.add_argument("--weights", help='inline weight override, e.g. "strategy_fit=0.25,pipeline_gap=0.3"; renormalised to sum 1')
    ap.add_argument("--scenario", help="comma-separated asset attribute tags treated as demonstrated")
    ap.add_argument("--asset-kind", choices=["innovative", "generic"], default="innovative",
                    help="kind of asset being partnered; with 'innovative' (default) the config's basis_caps limit "
                         "ratings of buyers whose evidence_basis is generic_or_biosimilar")
    ap.add_argument("--as-of", help="YYYY-MM-DD used for recency (default: today)")
    ap.add_argument("--out", required=True, help="output scores.json")
    ap.add_argument("--csv", help="optional flat CSV table")
    a = ap.parse_args(argv)
    try:
        cfg = load_json(a.config, "config")
        cfg["_asset_kind"] = a.asset_kind
        buyers = load_json(a.buyers, "buyers file")
        if not isinstance(buyers, list):
            raise InputError("buyers file must be a JSON array")
        as_of = None
        if a.as_of:
            try:
                as_of = dt.date.fromisoformat(a.as_of)
            except ValueError:
                raise InputError("--as-of must be YYYY-MM-DD")
        inline = parse_inline_weights(a.weights, cfg) if a.weights else None
        scenario = [t.strip() for t in a.scenario.split(",") if t.strip()] if a.scenario else None
        result = build_output(buyers, cfg, a.preset, inline, scenario, as_of)
    except InputError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2, sort_keys=True)
        fh.write("\n")
    if a.csv:
        write_csv(a.csv, result, cfg)
    c = result["meta"]["counts"]
    print("scored %d buyers (%d ranked, %d unranked) -> %s" % (c["buyers"], c["ranked"], c["unranked"], a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
