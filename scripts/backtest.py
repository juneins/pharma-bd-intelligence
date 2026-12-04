#!/usr/bin/env python3
"""Point-in-time back-test of buyer-ranking models against historical deals.

For every historical deal (buyer in the universe, date and area within the filters) the
script rebuilds each candidate company's features using ONLY information that was available
before the deal, ranks all candidates under several simple models, and records where the
actual buyer landed. Metrics (Recall@k, Precision@k lower bound, MRR, mean/median rank, lifts)
carry percentile-bootstrap 95% confidence intervals over deals.

All model parameters are fixed constants below. They were set before looking at any result
and must not be tuned on the same deals (see evals/evaluation-methodology.md).

Usage:
  python3 scripts/backtest.py --deals deals.json --universe universe.json \
      --pipeline pipeline_snapshot.json [--buyers buyers.json] [--attention attention.json] \
      [--areas obesity] [--from 2019-01-01] [--to YYYY-MM-DD] [--k 10] [--bootstrap 2000] \
      [--seed 7] [--out backtest_results.json] [--md backtest_results.md]

Exit codes: 0 success; 2 usage or input error; 3 no deal could be evaluated (outputs are
still written so the exclusion reasons can be inspected).

Standard library only.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import random
import re
import statistics
import sys
import unicodedata
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Fixed constants (pre-registered; do NOT tune on the deals being evaluated)
# ---------------------------------------------------------------------------
SCRIPT_VERSION = "1.0"
PIPELINE_WINDOW_YEARS = 5          # M2 trailing window: years Y-5 .. Y-1
ATTENTION_WINDOW_YEARS = 3         # M1 trailing window: years Y-3 .. Y-1
ACTIVITY_SATURATION_TRIALS = 10    # A = min(1, ln(1+n)/ln(1+10))
LATE_STAGE_PENALTY = 0.6           # gap = A * (1 - 0.6*L) + 0.25
GAP_OFFSET = 0.25
NO_ENGAGEMENT_SCORE = 0.25         # n_trials == 0: ambiguous, set equal to the offset
LATE_STAGE_PHASE = "PHASE3"
DEAL_DECAY_YEARS = 3.0             # M3: sum exp(-age_years / 3)
DAYS_PER_YEAR = 365.25
CI_LEVEL = 0.95
CATEGORY_LEADERS = ("Novo Nordisk", "Eli Lilly")
METABOLIC_AREAS = ("obesity", "diabetes", "mash", "other_metabolic")
DEFAULT_AREAS = ("obesity",)
DEFAULT_FROM = "2019-01-01"
MISSING_SCORE = float("-inf")      # missing feature value ranks below every observed value

MODEL_LABELS = {
    "M0_size": "M0 size baseline (revenue_usd_bn)",
    "M1_attention": "M1 attention only (trailing 3-year proxy)",
    "M2_pipeline_gap": "M2 pipeline gap (trailing 5-year trials)",
    "M3_deal_preference": "M3 deal preference (decayed prior metabolic deals)",
    "M4_multi_signal": "M4 multi-signal (mean percentile of M0..M3)",
    "M4_no_attention": "M4 without attention (mean percentile of M0, M2, M3)",
    "R_random": "R random ordering (analytic expectation)",
}
BASE_MODELS = ("M0_size", "M1_attention", "M2_pipeline_gap", "M3_deal_preference")

EXIT_OK = 0
EXIT_INPUT = 2
EXIT_NO_DEALS = 3


class InputError(Exception):
    """Readable input problem; leads to exit code 2."""


class LookaheadError(AssertionError):
    """Raised when a feature would read data from on/after the deal it is scoring."""


# ---------------------------------------------------------------------------
# Point-in-time guard
# ---------------------------------------------------------------------------
class PointInTimeGuard:
    """Every feature read goes through this guard.

    Yearly aggregates (pipeline snapshot, attention) may only be read for years <= Y-1, where
    Y is the deal year, because a same-year count may include data posted after the deal.
    Dated events (prior deals) must be strictly earlier than the deal date, and the deal being
    evaluated may never be read.
    """

    def __init__(self, deal_date: _dt.date, deal_id: Optional[str] = None):
        self.deal_date = deal_date
        self.deal_id = deal_id
        self.max_year = deal_date.year - 1
        self.reads = 0

    def check_year(self, year: int, what: str = "yearly feature") -> int:
        self.reads += 1
        if int(year) > self.max_year:
            raise LookaheadError(
                f"{what}: year {year} read for deal {self.deal_id!r} dated {self.deal_date}; "
                f"only years <= {self.max_year} are allowed")
        return int(year)

    def check_event(self, event_date: _dt.date, event_id: Optional[str] = None,
                    what: str = "dated event") -> _dt.date:
        self.reads += 1
        if self.deal_id is not None and event_id is not None and event_id == self.deal_id:
            raise LookaheadError(f"{what}: the evaluated deal {self.deal_id!r} itself was read")
        if event_date >= self.deal_date:
            raise LookaheadError(
                f"{what}: event {event_id!r} dated {event_date} is not strictly before deal "
                f"{self.deal_id!r} dated {self.deal_date}")
        return event_date


# ---------------------------------------------------------------------------
# Helpers: names, dates, IO
# ---------------------------------------------------------------------------
_SUFFIXES = {"inc", "incorporated", "ltd", "limited", "plc", "ag", "sa", "se", "nv", "bv",
             "gmbh", "corp", "corporation", "co", "company", "llc", "as", "ab", "kk", "spa",
             "holdings", "holding", "group"}


def norm_name(name: Any) -> str:
    """Case/punctuation-insensitive key; drops common corporate suffixes."""
    if not isinstance(name, str):
        return ""
    s = unicodedata.normalize("NFKC", name).casefold().replace("&", " and ")
    s = re.sub(r"[^\w]+", " ", s)
    toks = [t for t in s.split() if t]
    while len(toks) > 1 and toks[-1] in _SUFFIXES:
        toks.pop()
    return " ".join(toks)


def parse_date(value: Any) -> Tuple[Optional[_dt.date], Optional[str]]:
    """Returns (date, note). Accepts YYYY-MM-DD; YYYY-MM is read as day 1 with a note."""
    if not isinstance(value, str):
        return None, "missing_date"
    v = value.strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            return _dt.date.fromisoformat(v), None
        if re.fullmatch(r"\d{4}-\d{2}", v):
            return _dt.date.fromisoformat(v + "-01"), "month_precision_date"
    except ValueError:
        pass
    return None, "invalid_date"


def load_json(path: Optional[str], label: str) -> Any:
    if path is None:
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        raise InputError(f"{label} file not found: {path}")
    except json.JSONDecodeError as exc:
        raise InputError(f"{label} file is not valid JSON ({path}): {exc}")


def _as_list(data: Any, key: str, label: str) -> List[dict]:
    if isinstance(data, dict) and isinstance(data.get(key), list):
        data = data[key]
    if not isinstance(data, list):
        raise InputError(f"{label} must be a JSON array (or an object with a '{key}' array)")
    return [d for d in data if isinstance(d, dict)]


class Universe:
    def __init__(self, records: List[dict]):
        self.companies: List[str] = []
        self.records: Dict[str, dict] = {}
        self.names_of: Dict[str, set] = {}
        canon_map: Dict[str, str] = {}
        alias_map: Dict[str, str] = {}
        for r in records:
            c = r.get("company")
            if not isinstance(c, str) or not c.strip() or c in self.records:
                continue
            self.companies.append(c)
            self.records[c] = r
            keys = {norm_name(c)}
            canon_map.setdefault(norm_name(c), c)
            for field in ("aliases", "ctgov_sponsor_names"):
                for a in r.get(field) or []:
                    k = norm_name(a)
                    if k:
                        keys.add(k)
                        alias_map.setdefault(k, c)
            self.names_of[c] = {k for k in keys if k}
        if not self.companies:
            raise InputError("universe contains no companies")
        self.companies.sort()
        # canonical names take precedence over aliases
        self._lookup = dict(alias_map)
        self._lookup.update(canon_map)

    def resolve(self, name: Any) -> Optional[str]:
        return self._lookup.get(norm_name(name))

    def related(self, a: str, b: str) -> bool:
        """True if two universe entries share any name key (alias/subsidiary overlap)."""
        return bool(self.names_of.get(a, set()) & self.names_of.get(b, set()))


def normalise_phase(token: str) -> str:
    t = str(token).upper().replace(" ", "").replace("/", "|")
    parts = [p for p in t.split("|") if p]
    if not parts:
        return t
    order = ["NA", "EARLY_PHASE1", "PHASE1", "PHASE2", "PHASE3", "PHASE4"]
    known = [p for p in parts if p in order]
    if not known:
        return t
    return max(known, key=order.index)


# ---------------------------------------------------------------------------
# Feature builders (all reads go through the guard)
# ---------------------------------------------------------------------------
def pipeline_features(company_entry: Optional[dict], guard: PointInTimeGuard) -> Dict[str, Any]:
    """Trailing-window trial count and late-stage flag from by_year_phase."""
    by_year = (company_entry or {}).get("by_year_phase") or {}
    years = range(guard.max_year - PIPELINE_WINDOW_YEARS + 1, guard.max_year + 1)
    n_trials = 0
    late = 0
    for y in years:
        guard.check_year(y, "pipeline_snapshot.by_year_phase")
        cell = by_year.get(str(y)) or {}
        for phase, n in cell.items():
            try:
                n = int(n)
            except (TypeError, ValueError):
                continue
            n_trials += n
            if n > 0 and normalise_phase(phase) == LATE_STAGE_PHASE:
                late = 1
    return {"n_trials": n_trials, "late_stage": late, "in_snapshot": company_entry is not None}


def gap_score(n_trials: int, late_stage: int) -> float:
    if n_trials <= 0:
        return NO_ENGAGEMENT_SCORE
    activity = min(1.0, math.log1p(n_trials) / math.log1p(ACTIVITY_SATURATION_TRIALS))
    return activity * (1.0 - LATE_STAGE_PENALTY * late_stage) + GAP_OFFSET


def attention_feature(series: Optional[dict], guard: PointInTimeGuard) -> Optional[float]:
    if not isinstance(series, dict):
        return None
    total = 0.0
    seen = False
    for y in range(guard.max_year - ATTENTION_WINDOW_YEARS + 1, guard.max_year + 1):
        guard.check_year(y, "attention")
        v = series.get(str(y))
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            total += float(v)
            seen = True
    return total if seen else 0.0


def deal_preference(company: str, history: Sequence[dict], guard: PointInTimeGuard) -> float:
    """Sum of exp(-age/3) over the company's prior metabolic deals as buyer."""
    s = 0.0
    for h in history:
        if h["buyer_canon"] != company:
            continue
        d = guard.check_event(h["date_obj"], h.get("id"), "deals.json history")
        age = (guard.deal_date - d).days / DAYS_PER_YEAR
        s += math.exp(-age / DEAL_DECAY_YEARS)
    return s


def prior_history(all_deals: Sequence[dict], target: dict) -> List[dict]:
    """Leave-one-out, strictly-earlier metabolic deal history for a target deal."""
    return [h for h in all_deals
            if h["date_obj"] < target["date_obj"] and h.get("id") != target.get("id")
            and h is not target and h["buyer_canon"] is not None
            and h.get("area") in METABOLIC_AREAS]


# ---------------------------------------------------------------------------
# Ranking
# ---------------------------------------------------------------------------
def average_ranks(scores: Dict[str, float]) -> Dict[str, float]:
    """Descending ranks starting at 1; tied scores share the average of their positions."""
    items = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    ranks: Dict[str, float] = {}
    i = 0
    while i < len(items):
        j = i
        while j + 1 < len(items) and items[j + 1][1] == items[i][1]:
            j += 1
        avg = (i + 1 + j + 1) / 2.0
        for t in range(i, j + 1):
            ranks[items[t][0]] = avg
        i = j + 1
    return ranks


def target_position(scores: Dict[str, float], target: str) -> Tuple[int, int]:
    """(n strictly better, n tied including target)."""
    t = scores[target]
    better = sum(1 for v in scores.values() if v > t)
    tied = sum(1 for v in scores.values() if v == t)
    return better, tied


def expected_hit(better: int, tied: int, k: int) -> float:
    """P(target in top k) under uniformly random tie-breaking."""
    return max(0.0, min(1.0, (k - better) / tied))


def expected_rr(better: int, tied: int) -> float:
    """E[1/rank] under uniformly random tie-breaking."""
    return sum(1.0 / r for r in range(better + 1, better + tied + 1)) / tied


def percentile_scores(scores: Dict[str, float]) -> Dict[str, float]:
    """Within-deal percentile of average rank: 1 = best, 0 = worst."""
    n = len(scores)
    if n <= 1:
        return {c: 1.0 for c in scores}
    r = average_ranks(scores)
    return {c: (n - r[c]) / (n - 1) for c in scores}


# ---------------------------------------------------------------------------
# Metrics and bootstrap
# ---------------------------------------------------------------------------
def _quantile(sorted_vals: List[float], q: float) -> float:
    if not sorted_vals:
        return float("nan")
    pos = q * (len(sorted_vals) - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def bootstrap_indices(n: int, n_boot: int, seed: int) -> List[List[int]]:
    rng = random.Random(seed)
    return [[rng.randrange(n) for _ in range(n)] for _ in range(n_boot)]


def _mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs)


def stat_ci(fn: Callable[[List[int]], Optional[float]], n: int,
            boots: List[List[int]]) -> Dict[str, Any]:
    point = fn(list(range(n)))
    vals = []
    undefined = 0
    for idx in boots:
        v = fn(idx)
        if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
            undefined += 1
        else:
            vals.append(v)
    vals.sort()
    alpha = (1.0 - CI_LEVEL) / 2.0
    out = {"estimate": _r(point),
           "ci95": [_r(_quantile(vals, alpha)), _r(_quantile(vals, 1 - alpha))] if vals else None}
    if undefined:
        out["bootstrap_undefined"] = undefined
    return out


def _r(x: Optional[float], nd: int = 4) -> Optional[float]:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(float(x), nd)


def ratio_fn(num: Sequence[float], den: Sequence[float]) -> Callable[[List[int]], Optional[float]]:
    def f(idx: List[int]) -> Optional[float]:
        d = sum(den[i] for i in idx)
        if d == 0:
            return None
        return sum(num[i] for i in idx) / d
    return f


def mean_fn(xs: Sequence[float]) -> Callable[[List[int]], Optional[float]]:
    return lambda idx: _mean([xs[i] for i in idx]) if idx else None


def diff_fn(a: Sequence[float], b: Sequence[float]) -> Callable[[List[int]], Optional[float]]:
    return lambda idx: _mean([a[i] - b[i] for i in idx]) if idx else None


def compute_metrics(rows: List[dict], models: List[str], k: int, n_boot: int,
                    seed: int) -> Dict[str, Any]:
    """rows: per-deal dicts with row['models'][m] = {hit, rr, rank} and n_candidates."""
    n = len(rows)
    if n == 0:
        return {"n_deals": 0}
    boots = bootstrap_indices(n, n_boot, seed)
    rand_hit = [min(k, r["n_candidates"]) / r["n_candidates"] for r in rows]
    rand_rr = [sum(1.0 / q for q in range(1, r["n_candidates"] + 1)) / r["n_candidates"]
               for r in rows]
    rand_rank = [(r["n_candidates"] + 1) / 2.0 for r in rows]
    out: Dict[str, Any] = {"n_deals": n, "k": k, "models": {}}
    base = "M0_size" if "M0_size" in models else None
    for m in models:
        hit = [r["models"][m]["hit"] for r in rows]
        rr = [r["models"][m]["rr"] for r in rows]
        rank = [r["models"][m]["rank"] for r in rows]
        prec = [h / k for h in hit]
        mm: Dict[str, Any] = {
            "recall_at_k": stat_ci(mean_fn(hit), n, boots),
            "precision_at_k_lower_bound": stat_ci(mean_fn(prec), n, boots),
            "mrr": stat_ci(mean_fn(rr), n, boots),
            "mean_rank": stat_ci(mean_fn(rank), n, boots),
            "median_rank": stat_ci(lambda idx, rank=rank: statistics.median(rank[i] for i in idx),
                                   n, boots),
            "hits": _r(sum(hit)),
            "lift_recall_vs_random": stat_ci(ratio_fn(hit, rand_hit), n, boots),
            "lift_mrr_vs_random": stat_ci(ratio_fn(rr, rand_rr), n, boots),
        }
        if base and m != base:
            bh = [r["models"][base]["hit"] for r in rows]
            brr = [r["models"][base]["rr"] for r in rows]
            mm["lift_recall_vs_M0"] = stat_ci(ratio_fn(hit, bh), n, boots)
            mm["lift_mrr_vs_M0"] = stat_ci(ratio_fn(rr, brr), n, boots)
            mm["diff_recall_vs_M0"] = stat_ci(diff_fn(hit, bh), n, boots)
            mm["diff_mrr_vs_M0"] = stat_ci(diff_fn(rr, brr), n, boots)
        out["models"][m] = mm
    out["models"]["R_random"] = {
        "recall_at_k": {"estimate": _r(_mean(rand_hit)), "ci95": None},
        "precision_at_k_lower_bound": {"estimate": _r(_mean(rand_hit) / k), "ci95": None},
        "mrr": {"estimate": _r(_mean(rand_rr)), "ci95": None},
        "mean_rank": {"estimate": _r(_mean(rand_rank)), "ci95": None},
        "median_rank": {"estimate": _r(statistics.median(rand_rank)), "ci95": None},
        "note": "analytic expectation of a uniformly random ordering: Recall@k = k/N, "
                "MRR = H_N/N, mean rank = (N+1)/2, averaged over deals",
    }
    return out


# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------
def prepare_deals(raw_deals: List[dict], universe: Universe) -> List[dict]:
    prepared = []
    for i, d in enumerate(raw_deals):
        dd, note = parse_date(d.get("date"))
        prepared.append({
            "id": d.get("id") if isinstance(d.get("id"), str) else f"deal_{i}",
            "date": d.get("date"),
            "date_obj": dd,
            "date_note": note,
            "buyer": d.get("buyer"),
            "seller": d.get("seller"),
            "buyer_canon": universe.resolve(d.get("buyer")),
            "seller_canon": universe.resolve(d.get("seller")),
            "area": d.get("area"),
        })
    return prepared


def candidates_for(deal: dict, universe: Universe) -> Tuple[List[str], List[str]]:
    buyer = deal["buyer_canon"]
    seller = deal["seller_canon"]
    excluded = []
    cands = []
    for c in universe.companies:
        if c == buyer:
            cands.append(c)
            continue
        if seller is not None and (c == seller or universe.related(c, seller)):
            excluded.append(c)
            continue
        if universe.related(c, buyer):
            excluded.append(c)
            continue
        cands.append(c)
    return cands, excluded


def run_backtest(deals_raw: List[dict], universe_raw: List[dict], pipeline: Optional[dict],
                 buyers_raw: Optional[List[dict]], attention: Optional[dict],
                 areas: Sequence[str], date_from: _dt.date, date_to: _dt.date, k: int,
                 n_boot: int, seed: int, inputs_meta: Optional[dict] = None) -> Dict[str, Any]:
    universe = Universe(universe_raw)
    all_deals = prepare_deals(deals_raw, universe)

    # size proxy: buyers.json first, universe.json as fallback
    revenue: Dict[str, Optional[float]] = {c: None for c in universe.companies}
    revenue_source: Dict[str, str] = {}
    for c in universe.companies:
        v = universe.records[c].get("revenue_usd_bn")
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            revenue[c] = float(v)
            revenue_source[c] = "universe"
    for b in buyers_raw or []:
        c = universe.resolve(b.get("company"))
        v = b.get("revenue_usd_bn")
        if c and isinstance(v, (int, float)) and not isinstance(v, bool):
            revenue[c] = float(v)
            revenue_source[c] = "buyers"
    m0_ok = any(v is not None for v in revenue.values())

    pipe_companies: Dict[str, dict] = {}
    if isinstance(pipeline, dict) and isinstance(pipeline.get("companies"), dict):
        for name, entry in pipeline["companies"].items():
            c = universe.resolve(name)
            if c and isinstance(entry, dict):
                pipe_companies.setdefault(c, entry)
    m2_ok = pipeline is not None

    att_series: Dict[str, dict] = {}
    if isinstance(attention, dict) and isinstance(attention.get("companies"), dict):
        for name, ser in attention["companies"].items():
            c = universe.resolve(name)
            if c and isinstance(ser, dict):
                att_series.setdefault(c, ser)
    m1_ok = attention is not None

    base_models = [m for m, ok in (("M0_size", m0_ok), ("M1_attention", m1_ok),
                                   ("M2_pipeline_gap", m2_ok), ("M3_deal_preference", True)) if ok]
    combo = [m for m in base_models]
    combo_na = [m for m in base_models if m != "M1_attention"]
    models = list(base_models) + ["M4_multi_signal"]
    if m1_ok:
        models.append("M4_no_attention")

    excluded_counts: Dict[str, int] = {}
    excluded_list = []
    out_of_universe_buyers: Dict[str, int] = {}
    evaluated = []

    def exclude(d: dict, reason: str) -> None:
        excluded_counts[reason] = excluded_counts.get(reason, 0) + 1
        excluded_list.append({"id": d["id"], "date": d["date"], "buyer": d["buyer"],
                              "seller": d["seller"], "reason": reason})

    for d in sorted(all_deals, key=lambda x: (x["date_obj"] or _dt.date.max, x["id"])):
        if d["date_obj"] is None:
            exclude(d, d["date_note"] or "invalid_date")
            continue
        if not (date_from <= d["date_obj"] <= date_to):
            exclude(d, "date_outside_window")
            continue
        if d["area"] not in areas:
            exclude(d, "area_not_selected")
            continue
        if d["buyer_canon"] is None:
            exclude(d, "buyer_not_in_universe")
            key = str(d["buyer"])
            out_of_universe_buyers[key] = out_of_universe_buyers.get(key, 0) + 1
            continue
        cands, removed = candidates_for(d, universe)
        if len(cands) < 2:
            exclude(d, "fewer_than_two_candidates")
            continue
        evaluated.append((d, cands, removed))

    rows = []
    for d, cands, removed in evaluated:
        guard = PointInTimeGuard(d["date_obj"], d["id"])
        history = prior_history(all_deals, d)
        scores: Dict[str, Dict[str, float]] = {m: {} for m in base_models}
        features: Dict[str, dict] = {}
        for c in cands:
            if "M0_size" in scores:
                v = revenue.get(c)
                scores["M0_size"][c] = v if v is not None else MISSING_SCORE
            if "M1_attention" in scores:
                v = attention_feature(att_series.get(c), guard)
                scores["M1_attention"][c] = v if v is not None else MISSING_SCORE
            if "M2_pipeline_gap" in scores:
                pf = pipeline_features(pipe_companies.get(c), guard)
                scores["M2_pipeline_gap"][c] = gap_score(pf["n_trials"], pf["late_stage"])
                if c == d["buyer_canon"]:
                    features["pipeline"] = pf
            scores["M3_deal_preference"][c] = deal_preference(c, history, guard)
        pct = {m: percentile_scores(scores[m]) for m in base_models}
        scores["M4_multi_signal"] = {c: _mean([pct[m][c] for m in combo]) for c in cands}
        if m1_ok:
            scores["M4_no_attention"] = {c: _mean([pct[m][c] for m in combo_na]) for c in cands}
        buyer = d["buyer_canon"]
        row = {"id": d["id"], "date": d["date"], "buyer": buyer, "seller": d["seller"],
               "area": d["area"], "n_candidates": len(cands),
               "excluded_candidates": sorted(removed), "models": {},
               "buyer_features": {
                   "revenue_usd_bn": revenue.get(buyer),
                   "attention_trailing": (None if not m1_ok else
                                          (None if scores["M1_attention"][buyer] == MISSING_SCORE
                                           else scores["M1_attention"][buyer])),
                   "pipeline_n_trials": features.get("pipeline", {}).get("n_trials"),
                   "pipeline_late_stage": features.get("pipeline", {}).get("late_stage"),
                   "prior_deal_score": _r(scores["M3_deal_preference"][buyer]),
                   "n_prior_deals_as_buyer": sum(1 for h in history if h["buyer_canon"] == buyer),
               },
               "date_note": d["date_note"]}
        for m in models:
            better, tied = target_position(scores[m], buyer)
            row["models"][m] = {
                "rank": (better + 1 + better + tied) / 2.0,
                "hit": expected_hit(better, tied, k),
                "rr": expected_rr(better, tied),
                "tied_with": tied - 1,
            }
        rows.append(row)

    metrics_all = compute_metrics(rows, models, k, n_boot, seed)
    non_leader_rows = [r for r in rows if r["buyer"] not in CATEGORY_LEADERS]
    metrics_ex = compute_metrics(non_leader_rows, models, k, n_boot, seed)

    ablation: Dict[str, Any]
    if m1_ok and rows:
        n = len(rows)
        boots = bootstrap_indices(n, n_boot, seed)
        a_hit = [r["models"]["M4_multi_signal"]["hit"] for r in rows]
        b_hit = [r["models"]["M4_no_attention"]["hit"] for r in rows]
        a_rr = [r["models"]["M4_multi_signal"]["rr"] for r in rows]
        b_rr = [r["models"]["M4_no_attention"]["rr"] for r in rows]
        ablation = {
            "evaluable": True,
            "question": "Does the attention proxy add anything to the multi-signal model?",
            "delta_recall_at_k": stat_ci(diff_fn(a_hit, b_hit), n, boots),
            "delta_mrr": stat_ci(diff_fn(a_rr, b_rr), n, boots),
            "reading": "A 95% interval that includes 0 means the data cannot show that attention adds anything.",
        }
    else:
        ablation = {"evaluable": False,
                    "reason": "no attention file supplied" if not m1_ok else "no deals evaluated"}

    caveats = build_caveats(m0_ok, m1_ok, m2_ok, len(rows), excluded_counts, revenue_source,
                            universe, pipe_companies)

    per_deal = []
    for r in rows:
        per_deal.append({
            "id": r["id"], "date": r["date"], "buyer": r["buyer"], "seller": r["seller"],
            "area": r["area"], "n_candidates": r["n_candidates"],
            "excluded_candidates": r["excluded_candidates"],
            "ranks": {m: r["models"][m]["rank"] for m in models},
            "ties": {m: r["models"][m]["tied_with"] for m in models},
            "hit_at_k": {m: _r(r["models"][m]["hit"]) for m in models},
            "buyer_features": r["buyer_features"],
            "date_note": r["date_note"],
        })

    meta = {
        "script": "backtest.py", "version": SCRIPT_VERSION,
        "inputs": inputs_meta or {},
        "constants": {
            "PIPELINE_WINDOW_YEARS": PIPELINE_WINDOW_YEARS,
            "ATTENTION_WINDOW_YEARS": ATTENTION_WINDOW_YEARS,
            "ACTIVITY_SATURATION_TRIALS": ACTIVITY_SATURATION_TRIALS,
            "LATE_STAGE_PENALTY": LATE_STAGE_PENALTY, "GAP_OFFSET": GAP_OFFSET,
            "NO_ENGAGEMENT_SCORE": NO_ENGAGEMENT_SCORE, "LATE_STAGE_PHASE": LATE_STAGE_PHASE,
            "DEAL_DECAY_YEARS": DEAL_DECAY_YEARS, "CI_LEVEL": CI_LEVEL,
            "CATEGORY_LEADERS": list(CATEGORY_LEADERS),
            "M3_HISTORY_AREAS": list(METABOLIC_AREAS),
            "constants_policy": "fixed before looking at results; must not be tuned on the same deals",
        },
        "filters": {"areas": list(areas), "from": date_from.isoformat(),
                    "to": date_to.isoformat(), "k": k, "bootstrap": n_boot, "seed": seed},
        "universe_size": len(universe.companies),
        "n_deals_input": len(all_deals),
        "n_deals_evaluated": len(rows),
        "n_deals_evaluated_excluding_category_leaders": len(non_leader_rows),
        "n_deals_excluded": len(excluded_list),
        "excluded_by_reason": dict(sorted(excluded_counts.items())),
        "out_of_universe_buyers": dict(sorted(out_of_universe_buyers.items())),
        "excluded_deals": excluded_list,
        "models": {m: MODEL_LABELS[m] for m in models + ["R_random"]},
        "models_not_evaluable": {m: reason for m, reason in (
            ("M0_size", None if m0_ok else "no revenue_usd_bn in buyers.json or universe.json"),
            ("M1_attention", None if m1_ok else "no --attention file supplied"),
            ("M2_pipeline_gap", None if m2_ok else "no --pipeline file supplied"),
        ) if reason},
        "m4_components": combo,
        "m4_no_attention_components": combo_na if m1_ok else None,
        "pipeline_coverage": {"universe_companies_in_snapshot": len(pipe_companies)} if m2_ok else None,
        "attention_coverage": {"universe_companies_with_series": len(att_series)} if m1_ok else None,
        "revenue_coverage": {"from_buyers": sum(1 for v in revenue_source.values() if v == "buyers"),
                             "from_universe": sum(1 for v in revenue_source.values() if v == "universe"),
                             "missing": sum(1 for v in revenue.values() if v is None)},
        "tie_rule": "ties get the average rank; hit@k and reciprocal rank are expectations under "
                    "uniformly random tie-breaking; missing feature values rank below all observed values",
    }
    return {"meta": meta, "caveats": caveats,
            "metrics": {"all_deals": metrics_all,
                        "excluding_category_leaders_as_buyers": metrics_ex},
            "ablation": ablation, "per_deal": per_deal}


def build_caveats(m0_ok, m1_ok, m2_ok, n_eval, excluded_counts, revenue_source, universe,
                  pipe_companies) -> List[str]:
    c = [
        f"Small sample: {n_eval} deals were evaluated, so confidence intervals are wide and a non-significant difference between models is the expected outcome, not evidence that the models are equal.",
        "The universe was assembled with hindsight (survivorship): companies that later became buyers are more likely to have been included, which flatters every model, including the baseline.",
        f"{excluded_counts.get('buyer_not_in_universe', 0)} deal(s) were excluded because the buyer is outside the universe; this is a selection effect, and surprise buyers are exactly the cases the ranking would miss.",
        "Only completed, announced deals are observed; failed negotiations and private interest are invisible, so this measures how well models rank eventual buyers, not the probability that a deal happens.",
        "Precision@k counts only observed deals as positives and is therefore a lower bound: unobserved interest is not absence of interest.",
        "Trial data counts lead sponsors only; collaborator roles and licensed-in programmes run by partners are missed.",
        "Registry entries can be edited after first posting (phase, sponsor, interventions), so even first-posted-year aggregates are not a perfect point-in-time record.",
        "Revenue is a static present-day figure, a mild look-ahead; company size ranks are stable over a few years, so the effect on M0 is expected to be small.",
        "Intent signals (statements, hiring, media) are excluded from the back-test because dated historical coverage is uneven and would leak hindsight.",
        "Repeat acquirers flatter history-based models (M3); see the breakdown that excludes Novo Nordisk and Eli Lilly as buyers.",
        "Model constants were fixed before looking at results; re-tuning them on these same deals would turn this back-test into an in-sample fit.",
    ]
    if m1_ok:
        c.append("The attention proxy is company-level (e.g. publication counts). True search-engine volumes are anonymous aggregates that cannot be attributed to a company, so a proxy like this is the closest company-level stand-in; its yearly series must itself be point-in-time.")
        c.append("An attention series downloaded today is only approximately point-in-time: databases keep indexing and re-attributing older records, and the largest incumbents dominate any volume measure. Read M1 as an upper bound and judge it on the breakdown that excludes the category leaders.")
    else:
        c.append("M1 (attention) is not evaluable because no attention file was supplied; it is omitted from M4 and the ablation. True search-engine volumes are anonymous aggregates that cannot be attributed to a company, so a company-level proxy such as publication counts would be needed.")
    if not m0_ok:
        c.append("M0 (size) is not evaluable: no revenue_usd_bn was found in buyers.json or universe.json, so lifts over M0 are not reported.")
    else:
        missing = len(universe.companies) - len(revenue_source)
        if missing:
            c.append(f"{missing} universe companies have no revenue figure and are ranked last (tied) under M0. Where an actual buyer is among them, M0 places it last on its own deals, so differences versus M0 are overstated; check the revenue coverage of the evaluated buyers before quoting any lift over the size baseline.")
    if not m2_ok:
        c.append("M2 (pipeline gap) is not evaluable because no pipeline snapshot was supplied.")
    else:
        miss = len(universe.companies) - len(pipe_companies)
        if miss:
            c.append(f"{miss} universe companies are absent from the pipeline snapshot and are treated as having no visible trials (gap score {NO_ENGAGEMENT_SCORE}); absence may also mean incomplete sponsor-name matching.")
    c.append("The pipeline snapshot's intervention-level fields (max_phase, last_seen) describe the registry at retrieval time and are not used, because they would leak later information.")
    return c


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------
def _fmt(x: Any, nd: int = 3) -> str:
    if x is None:
        return "n/a"
    if isinstance(x, float):
        return f"{x:.{nd}f}"
    return str(x)


def _fmt_ci(cell: Optional[dict], nd: int = 3) -> str:
    if not cell or cell.get("estimate") is None:
        return "n/a"
    s = _fmt(cell["estimate"], nd)
    if cell.get("ci95"):
        s += f" [{_fmt(cell['ci95'][0], nd)}, {_fmt(cell['ci95'][1], nd)}]"
    return s


def _metrics_table(block: dict, k: int) -> List[str]:
    if not block or not block.get("n_deals"):
        return ["_No deals in this subset._", ""]
    lines = [f"n = {block['n_deals']} deals. Point estimate [95% bootstrap CI].", "",
             f"| Model | Recall@{k} | Precision@{k} (lower bound) | MRR | Mean rank | Median rank |",
             "|---|---|---|---|---|---|"]
    for m, mm in block["models"].items():
        lines.append(f"| {m} | {_fmt_ci(mm['recall_at_k'])} | {_fmt_ci(mm['precision_at_k_lower_bound'])} | "
                     f"{_fmt_ci(mm['mrr'])} | {_fmt_ci(mm['mean_rank'], 1)} | {_fmt_ci(mm['median_rank'], 1)} |")
    lines += ["", "Lifts (ratio of means; 1.0 = no improvement):", "",
              f"| Model | Recall@{k} lift vs random | MRR lift vs random | Recall@{k} lift vs M0 | MRR lift vs M0 | MRR difference vs M0 |",
              "|---|---|---|---|---|---|"]
    for m, mm in block["models"].items():
        if m == "R_random":
            continue
        lines.append(f"| {m} | {_fmt_ci(mm.get('lift_recall_vs_random'), 2)} | {_fmt_ci(mm.get('lift_mrr_vs_random'), 2)} | "
                     f"{_fmt_ci(mm.get('lift_recall_vs_M0'), 2)} | {_fmt_ci(mm.get('lift_mrr_vs_M0'), 2)} | "
                     f"{_fmt_ci(mm.get('diff_mrr_vs_M0'))} |")
    lines.append("")
    return lines


def render_markdown(res: dict) -> str:
    meta = res["meta"]
    k = meta["filters"]["k"]
    L = ["# Back-test: does the ranking find the eventual buyer?", "",
         f"Deals {meta['filters']['from']} to {meta['filters']['to']}, areas: {', '.join(meta['filters']['areas'])}. "
         f"Universe: {meta['universe_size']} companies. Evaluated: {meta['n_deals_evaluated']} of "
         f"{meta['n_deals_input']} deals; excluded: {meta['n_deals_excluded']}.", "",
         "## Caveats (read first)", ""]
    L += [f"- {c}" for c in res["caveats"]]
    L += ["", "## Deals excluded", "", "| Reason | Count |", "|---|---|"]
    for r, n in meta["excluded_by_reason"].items():
        L.append(f"| {r} | {n} |")
    if meta["out_of_universe_buyers"]:
        L += ["", "Buyers outside the universe: " + ", ".join(
            f"{b} ({n})" for b, n in meta["out_of_universe_buyers"].items())]
    L += ["", "## Models", ""]
    for m, lab in meta["models"].items():
        L.append(f"- `{m}`: {lab}")
    for m, why in meta["models_not_evaluable"].items():
        L.append(f"- `{m}`: not evaluable ({why})")
    L += ["", f"## Metrics: all evaluated deals (k = {k})", ""]
    L += _metrics_table(res["metrics"]["all_deals"], k)
    L += ["## Metrics: excluding Novo Nordisk and Eli Lilly as buyers", ""]
    L += _metrics_table(res["metrics"]["excluding_category_leaders_as_buyers"], k)
    L += ["## Attention ablation (M4 minus M4_no_attention)", ""]
    ab = res["ablation"]
    if ab.get("evaluable"):
        L += [f"- Delta Recall@{k}: {_fmt_ci(ab['delta_recall_at_k'])}",
              f"- Delta MRR: {_fmt_ci(ab['delta_mrr'])}", f"- {ab['reading']}", ""]
    else:
        L += [f"Not evaluable: {ab.get('reason')}.", ""]
    L += ["## Per-deal ranks of the actual buyer", ""]
    if res["per_deal"]:
        models = list(res["per_deal"][0]["ranks"].keys())
        L.append("| Date | Buyer | Seller | N | " + " | ".join(models) + " |")
        L.append("|---|---|---|---|" + "---|" * len(models))
        for r in res["per_deal"]:
            L.append(f"| {r['date']} | {r['buyer']} | {r['seller']} | {r['n_candidates']} | "
                     + " | ".join(_fmt(r["ranks"][m], 1) for m in models) + " |")
    else:
        L.append("_No deals evaluated._")
    L += ["", "## Constants (fixed before results; do not tune on these deals)", ""]
    for c, v in meta["constants"].items():
        L.append(f"- {c}: {v}")
    L.append("")
    return "\n".join(L)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Point-in-time back-test of buyer-ranking models on historical deals.")
    p.add_argument("--deals", required=True, help="deals.json (schemas.md section 5)")
    p.add_argument("--universe", required=True, help="universe.json (schemas.md section 6)")
    p.add_argument("--pipeline", help="pipeline_snapshot.json (schemas.md section 7); M2 is not evaluable without it")
    p.add_argument("--buyers", help="buyers.json; only revenue_usd_bn is read (size proxy)")
    p.add_argument("--attention", help='attention.json: {"companies": {name: {"2019": n, ...}}}')
    p.add_argument("--areas", default=",".join(DEFAULT_AREAS),
                   help="comma list of deal areas to evaluate (obesity,diabetes,mash,other_metabolic)")
    p.add_argument("--from", dest="date_from", default=DEFAULT_FROM, help="first deal date (YYYY-MM-DD)")
    p.add_argument("--to", dest="date_to", default=None, help="last deal date (YYYY-MM-DD; default today)")
    p.add_argument("--k", type=int, default=10, help="cut-off for Recall@k / Precision@k")
    p.add_argument("--bootstrap", type=int, default=2000, help="bootstrap resamples")
    p.add_argument("--seed", type=int, default=7, help="random seed for the bootstrap")
    p.add_argument("--out", default="backtest_results.json", help="output JSON path")
    p.add_argument("--md", default="backtest_results.md", help="output Markdown path")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        areas = [a.strip() for a in args.areas.split(",") if a.strip()]
        bad = [a for a in areas if a not in METABOLIC_AREAS]
        if bad or not areas:
            raise InputError(f"--areas must be from {','.join(METABOLIC_AREAS)}; got {args.areas!r}")
        try:
            d_from = _dt.date.fromisoformat(args.date_from)
            d_to = _dt.date.fromisoformat(args.date_to) if args.date_to else _dt.date.today()
        except ValueError as exc:
            raise InputError(f"--from/--to must be YYYY-MM-DD: {exc}")
        if d_from > d_to:
            raise InputError("--from is after --to")
        if args.k < 1:
            raise InputError("--k must be >= 1")
        if args.bootstrap < 1:
            raise InputError("--bootstrap must be >= 1")
        deals = _as_list(load_json(args.deals, "deals"), "deals", "deals")
        universe = _as_list(load_json(args.universe, "universe"), "companies", "universe")
        pipeline = load_json(args.pipeline, "pipeline")
        if pipeline is not None and not isinstance(pipeline, dict):
            raise InputError("pipeline snapshot must be a JSON object with a 'companies' object")
        buyers = load_json(args.buyers, "buyers")
        buyers = _as_list(buyers, "buyers", "buyers") if buyers is not None else None
        attention = load_json(args.attention, "attention")
        if attention is not None and not (isinstance(attention, dict)
                                          and isinstance(attention.get("companies"), dict)):
            raise InputError('attention file must look like {"companies": {name: {"2019": n}}}')
        inputs_meta = {"deals": args.deals, "universe": args.universe, "pipeline": args.pipeline,
                       "buyers": args.buyers, "attention": args.attention}
        res = run_backtest(deals, universe, pipeline, buyers, attention, areas, d_from, d_to,
                           args.k, args.bootstrap, args.seed, inputs_meta)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_INPUT
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=2, sort_keys=True)
        fh.write("\n")
    with open(args.md, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_markdown(res))
    n = res["meta"]["n_deals_evaluated"]
    print(f"evaluated {n} deals ({res['meta']['n_deals_excluded']} excluded); "
          f"wrote {args.out} and {args.md}")
    return EXIT_OK if n > 0 else EXIT_NO_DEALS


if __name__ == "__main__":
    sys.exit(main())
