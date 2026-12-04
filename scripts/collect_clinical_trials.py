#!/usr/bin/env python3
"""ClinicalTrials.gov API v2 collector -> trials.json and pipeline_snapshot.json.

Uses urllib only. Point-in-time cut with --before DATE keeps only studies whose
StudyFirstPostDate is strictly before DATE (server-side filter.advanced RANGE plus a client-side
re-check). When the host is not reachable use --from-raw DIR to parse saved API pages
(see the failure message for the other fallbacks). Exit codes: 0 ok, 1 usage/input error,
2 network failure (nothing is written).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from normalize_company_names import canonicalize, load_universe  # noqa: E402

API_URL = "https://clinicaltrials.gov/api/v2/studies"
FIELDS = ["NCTId", "BriefTitle", "LeadSponsorName", "LeadSponsorClass", "Phase", "OverallStatus",
          "StudyFirstPostDate", "InterventionName", "InterventionType", "Condition"]
PHASE_ORDER = {"EARLY_PHASE1": 1, "PHASE1": 2, "PHASE2": 3, "PHASE3": 4, "PHASE4": 5}
DRUG_TYPES = {"DRUG", "BIOLOGICAL"}
NON_ACTIVE_RE = re.compile(r"placebo|comparator|\bsham\b|vehicle|standard of care|usual care|sugar pill", re.I)
RETRY_STATUS = {429, 500, 502, 503, 504}

NETWORK_HELP = """\
Could not reach ClinicalTrials.gov ({reason}).
Nothing was written. Options:
  1. Run this script on a machine that can reach https://clinicaltrials.gov (the host may be blocked here).
  2. Use a ClinicalTrials.gov MCP connector to fetch the studies and save the JSON pages.
  3. Save the API response pages from a browser (open the same /api/v2/studies URL, save each page
     as JSON, e.g. page_0001.json) into a folder and re-run with --from-raw THAT_FOLDER.
"""


class NetworkError(Exception):
    pass


# ----------------------------------------------------------------------------- helpers

def minus_one_day(date_str: str) -> str:
    d = dt.date.fromisoformat(date_str)
    return (d - dt.timedelta(days=1)).isoformat()


def date_upper_bound(s):
    """Latest possible day for a possibly partial CT.gov date (YYYY, YYYY-MM, YYYY-MM-DD).
    Padding to the END of the period is deliberate: an ambiguous date must not slip through a
    point-in-time cut. Returns an ISO date string or None."""
    if not isinstance(s, str) or not s.strip():
        return None
    s = s.strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            return dt.date.fromisoformat(s).isoformat()
        if re.fullmatch(r"\d{4}-\d{2}", s):
            y, m = int(s[:4]), int(s[5:])
            nxt = dt.date(y + (m == 12), 1 if m == 12 else m + 1, 1)
            return (nxt - dt.timedelta(days=1)).isoformat()
        if re.fullmatch(r"\d{4}", s):
            return f"{s}-12-31"
    except ValueError:
        return None
    return None


def phase_token(phases):
    """Highest phase in the list: PHASE1|PHASE2 -> PHASE2, PHASE2|PHASE3 -> PHASE3. NA only if
    nothing else. Missing/empty -> None."""
    if not phases:
        return None
    toks = [p for p in phases if isinstance(p, str)]
    ranked = [p for p in toks if p in PHASE_ORDER]
    if ranked:
        return max(ranked, key=PHASE_ORDER.get)
    return "NA" if "NA" in toks else None


def parse_study(study):
    """Flatten one API v2 study. Returns a dict (with private '_typed' intervention list) or None."""
    ps = (study or {}).get("protocolSection") or {}
    ident = ps.get("identificationModule") or {}
    nct = ident.get("nctId")
    if not nct:
        return None
    sponsor = (ps.get("sponsorCollaboratorsModule") or {}).get("leadSponsor") or {}
    status = ps.get("statusModule") or {}
    ints = (ps.get("armsInterventionsModule") or {}).get("interventions") or []
    typed = [(i.get("name"), i.get("type")) for i in ints if isinstance(i, dict) and i.get("name")]
    return {
        "nct_id": nct,
        "sponsor_raw": sponsor.get("name"),
        "company": None,
        "sponsor_class": sponsor.get("class"),
        "phase": phase_token((ps.get("designModule") or {}).get("phases")),
        "status": status.get("overallStatus"),
        "first_posted": (status.get("studyFirstPostDateStruct") or {}).get("date"),
        "interventions": [name for name, _ in typed],
        "conditions": list((ps.get("conditionsModule") or {}).get("conditions") or []),
        "title": ident.get("briefTitle"),
        "_typed": typed,
    }


def passes_filters(trial, before, sponsor_class):
    """Client-side re-check. Returns (ok, reason_if_excluded)."""
    if sponsor_class and (trial.get("sponsor_class") or "").upper() != sponsor_class.upper():
        return False, "sponsor_class"
    if before:
        ub = date_upper_bound(trial.get("first_posted"))
        if ub is None:
            return False, "no_first_posted_date"
        if not ub < before:
            return False, "on_or_after_before"
    return True, None


def build_filter_advanced(before, sponsor_class):
    parts = []
    if sponsor_class:
        parts.append(f"AREA[LeadSponsorClass]{sponsor_class}")
    if before:
        parts.append(f"AREA[StudyFirstPostDate]RANGE[MIN,{minus_one_day(before)}]")
    return " AND ".join(parts)


def build_params(args, page_token=None):
    p = {"pageSize": str(args.page_size), "countTotal": "true", "fields": ",".join(FIELDS)}
    if args.condition:
        p["query.cond"] = args.condition
    if args.intervention:
        p["query.intr"] = args.intervention
    adv = build_filter_advanced(args.before, args.sponsor_class)
    if adv:
        p["filter.advanced"] = adv
    if page_token:
        p["pageToken"] = page_token
    return p


def fetch_page(params, timeout=30.0, retries=4, backoff=2.0):
    """GET one page with retry/backoff on 429/5xx and transient network errors."""
    url = API_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "pharma-bd-intelligence/1.0"})
    last = "unknown error"
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last = f"HTTP {exc.code}"
            if exc.code not in RETRY_STATUS:
                body = ""
                try:
                    body = exc.read().decode("utf-8", "replace")[:300]
                except Exception:
                    pass
                raise NetworkError(f"HTTP {exc.code} from ClinicalTrials.gov: {body}") from exc
            delay = backoff * (2 ** attempt)
            ra = exc.headers.get("Retry-After") if exc.headers else None
            if ra and ra.isdigit():
                delay = max(delay, float(ra))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            last = f"{type(exc).__name__}: {getattr(exc, 'reason', exc)}"
            delay = backoff * (2 ** attempt)
        if attempt < retries:
            print(f"warning: {last}; retrying in {delay:.1f}s ({attempt + 1}/{retries})", file=sys.stderr)
            time.sleep(delay)
    raise NetworkError(last)


def _natural_key(path):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", str(path))]


def iter_raw_pages(directory, max_pages=None):
    files = sorted(Path(directory).glob("*.json"), key=_natural_key)
    if not files:
        raise FileNotFoundError(f"no *.json files in {directory}")
    for i, f in enumerate(files):
        if max_pages and i >= max_pages:
            break
        with open(f, encoding="utf-8") as fh:
            yield json.load(fh)


def iter_api_pages(args):
    token, n = None, 0
    while True:
        page = fetch_page(build_params(args, token), timeout=args.timeout)
        n += 1
        if args.save_raw:
            Path(args.save_raw).mkdir(parents=True, exist_ok=True)
            (Path(args.save_raw) / f"page_{n:04d}.json").write_text(
                json.dumps(page, ensure_ascii=False, indent=1), encoding="utf-8")
        yield page
        token = page.get("nextPageToken")
        if not token or (args.max_pages and n >= args.max_pages):
            return
        time.sleep(args.sleep)


# ----------------------------------------------------------------------------- core

def collect(pages, before=None, sponsor_class=None, universe=None, threshold=0.92):
    """Parse pages -> (trials, stats). Dedupes by NCT id, applies filters, maps sponsors."""
    seen, trials = set(), []
    stats = {"pages": 0, "studies_seen": 0, "excluded": {}, "duplicates": 0}
    for page in pages:
        stats["pages"] += 1
        for study in page.get("studies") or []:
            stats["studies_seen"] += 1
            t = parse_study(study)
            if t is None:
                stats["excluded"]["no_nct_id"] = stats["excluded"].get("no_nct_id", 0) + 1
                continue
            if t["nct_id"] in seen:
                stats["duplicates"] += 1
                continue
            seen.add(t["nct_id"])
            ok, why = passes_filters(t, before, sponsor_class)
            if not ok:
                stats["excluded"][why] = stats["excluded"].get(why, 0) + 1
                continue
            if universe is not None and t["sponsor_raw"]:
                t["company"] = canonicalize(t["sponsor_raw"], universe, threshold)[0]
            trials.append(t)
    trials.sort(key=lambda t: t["nct_id"])
    return trials, stats


def public_trial(t):
    return {k: v for k, v in t.items() if not k.startswith("_")}


def aggregate(trials, meta):
    """Per-company aggregates (only trials mapped to a canonical company)."""
    companies = {}
    for t in trials:
        c = t.get("company")
        if not c:
            continue
        entry = companies.setdefault(c, {"total_trials": 0, "by_year_phase": {}, "_iv": {}})
        entry["total_trials"] += 1
        fp = t.get("first_posted") or ""
        year = fp[:4] if re.match(r"\d{4}", fp) else "unknown"
        ph = t.get("phase") or "NA"
        yp = entry["by_year_phase"].setdefault(year, {})
        yp[ph] = yp.get(ph, 0) + 1
        names_in_trial = set()
        for name, typ in t.get("_typed", []):
            if (typ or "").upper() not in DRUG_TYPES:
                continue
            if NON_ACTIVE_RE.search(name):
                continue
            norm = name.strip().lower()
            if not norm or norm in names_in_trial:
                continue
            names_in_trial.add(norm)
            iv = entry["_iv"].setdefault(norm, {"max_rank": 0, "max_phase": None, "first": None, "last": None, "n": 0})
            iv["n"] += 1
            rank = PHASE_ORDER.get(t.get("phase"), 0)
            if t.get("phase") and (iv["max_phase"] is None or rank > iv["max_rank"]):
                iv["max_rank"], iv["max_phase"] = rank, t["phase"]
            if fp:
                iv["first"] = fp if iv["first"] is None or fp < iv["first"] else iv["first"]
                iv["last"] = fp if iv["last"] is None or fp > iv["last"] else iv["last"]
    out = {}
    for c in sorted(companies):
        e = companies[c]
        ivs = [{"name": n, "max_phase": v["max_phase"], "first_seen": v["first"], "last_seen": v["last"], "n_trials": v["n"]}
               for n, v in e["_iv"].items()]
        ivs.sort(key=lambda x: (-x["n_trials"], x["name"]))
        out[c] = {"total_trials": e["total_trials"],
                  "by_year_phase": {y: dict(sorted(p.items())) for y, p in sorted(e["by_year_phase"].items())},
                  "interventions": ivs}
    return {"meta": meta, "companies": out}


def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def build_parser():
    ap = argparse.ArgumentParser(
        prog="collect_clinical_trials.py",
        description="Collect trials from the ClinicalTrials.gov API v2 (or saved raw pages) and write "
                    "trials.json / pipeline_snapshot.json. Exit 2 on network failure, nothing written.")
    ap.add_argument("--condition", help='e.g. "obesity OR overweight"')
    ap.add_argument("--intervention", help="intervention/drug query")
    ap.add_argument("--sponsor-class", help="lead sponsor class filter, e.g. INDUSTRY")
    ap.add_argument("--before", help="YYYY-MM-DD point-in-time cut: StudyFirstPostDate strictly before this date")
    ap.add_argument("--universe", help="universe.json, maps sponsors to canonical companies")
    ap.add_argument("--out", help="trials.json path")
    ap.add_argument("--aggregate", help="pipeline_snapshot.json path")
    ap.add_argument("--from-raw", metavar="DIR", help="parse saved raw API JSON pages instead of calling the network")
    ap.add_argument("--save-raw", metavar="DIR", help="save each raw API page into DIR")
    ap.add_argument("--page-size", type=int, default=1000, help="1-1000 (default 1000)")
    ap.add_argument("--max-pages", type=int, default=0, help="stop after N pages (0 = no limit)")
    ap.add_argument("--sleep", type=float, default=0.3, help="seconds between pages (default 0.3)")
    ap.add_argument("--timeout", type=float, default=30.0, help="per-request timeout seconds (default 30)")
    ap.add_argument("--retrieved", help="override retrieved date (YYYY-MM-DD); default today (UTC)")
    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    if not 1 <= args.page_size <= 1000:
        ap.error("--page-size must be between 1 and 1000")
    if args.before:
        try:
            dt.date.fromisoformat(args.before)
        except ValueError:
            ap.error("--before must be YYYY-MM-DD")
    if not args.from_raw and not (args.condition or args.intervention):
        ap.error("give --condition and/or --intervention (or --from-raw DIR)")
    if not args.out and not args.aggregate:
        ap.error("give --out and/or --aggregate")
    universe = None
    if args.universe:
        try:
            universe = load_universe(args.universe)
        except (OSError, ValueError) as exc:
            print(f"error: cannot read universe: {exc}", file=sys.stderr)
            return 1
    elif args.aggregate:
        print("warning: no --universe, so no trial maps to a company and the snapshot will be empty", file=sys.stderr)

    try:
        if args.from_raw:
            pages = iter_raw_pages(args.from_raw, args.max_pages or None)
            method_src = f"parsed saved raw API pages from {os.path.basename(os.path.normpath(args.from_raw))}"
            trials, stats = collect(pages, args.before, args.sponsor_class, universe)
        else:
            method_src = "live API v2 query"
            trials, stats = collect(iter_api_pages(args), args.before, args.sponsor_class, universe)
    except NetworkError as exc:
        print(NETWORK_HELP.format(reason=exc), file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    retrieved = args.retrieved or dt.datetime.now(dt.timezone.utc).date().isoformat()
    query = {"condition": args.condition, "intervention": args.intervention,
             "sponsor_class": args.sponsor_class, "before": args.before}
    if args.out:
        write_json(args.out, {"meta": {"source": "ClinicalTrials.gov API v2", "retrieved": retrieved,
                                       "query": query, "total": len(trials)},
                              "trials": [public_trial(t) for t in trials]})
    if args.aggregate:
        method = (f"{method_src}; per-company counts by StudyFirstPostDate year and phase token "
                  "(PHASE1|PHASE2 counted as PHASE2, PHASE2|PHASE3 as PHASE3; studies without a phase counted as NA); "
                  "interventions limited to DRUG/BIOLOGICAL types with placebo/comparator names dropped, "
                  "lower-cased and trimmed; only sponsors mapped to the universe are included")
        if args.before:
            method += f"; point-in-time cut: first posted strictly before {args.before}"
        write_json(args.aggregate, aggregate(trials, {
            "source": "ClinicalTrials.gov API v2", "retrieved": retrieved,
            "condition_query": args.condition, "before": args.before, "method": method}))
    mapped = sum(1 for t in trials if t["company"])
    print(f"pages={stats['pages']} studies_seen={stats['studies_seen']} kept={len(trials)} "
          f"mapped_to_universe={mapped} excluded={stats['excluded']} duplicates={stats['duplicates']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
