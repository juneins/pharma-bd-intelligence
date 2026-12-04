# Data contract (schemas)

Every script and every research step reads and writes these shapes. Keep to them exactly:
the scripts validate against them, and the report is only as trustworthy as the evidence
objects that feed it.

## Contents
1. Run directory layout
2. Evidence object
3. Buyer profile (`buyers.json`)
4. Rating rubric (0-5 anchors per dimension)
5. Deal record (`deals.json`)
6. Universe (`universe.json`)
7. Pipeline snapshot (`pipeline_snapshot.json`) and trials (`trials.json`)
8. Market demand (`market.json`)
9. Scores (`scores.json`)
10. Analyst narrative (`narrative.json`)

## 1. Run directory layout

```
runs/<asset-slug>/<YYYY-MM-DD>/
  asset_profile.yaml        # filled from templates/asset-profile.yaml
  universe.json             # candidate companies (who could be a buyer)
  deals.json                # deal database used for this run (starts from data/deals_seed.json)
  pipeline_snapshot.json    # per-company obesity/metabolic trial aggregates (ClinicalTrials.gov)
  market.json               # market-demand module output
  parts/buyers_*.json       # raw buyer profiles as researched (arrays)
  buyers.json               # merged + name-normalised profiles   (deduplicate_evidence.py)
  evidence.jsonl            # one evidence object per line with ids (deduplicate_evidence.py)
  scores.json               # score_buyers.py
  report.md, report.html    # generate_report.py (HTML embeds the BD Mapping bubble chart)
  radar.md                  # diff_runs.py vs. the previous run
```

## 2. Evidence object

```json
{
  "claim": "One-sentence paraphrase of what the source says (your words, not a copy).",
  "url": "https://...",
  "title": "Source page title",
  "source_type": "company_filing | company_press_release | regulator | registry | peer_reviewed | tier1_media | trade_media | other",
  "date": "YYYY-MM-DD",
  "strength": "strong | medium | weak",
  "quote": "optional, under 15 words"
}
```

- `url` must be a URL that was actually returned by a search/fetch/API in this run. Never
  reconstruct a URL from memory. No URL means no evidence object.
- `date` is the publication date. Use `YYYY-MM` or `YYYY` if that is all the source shows, and
  `"unknown"` if it shows none.
- `strength` is required for `intent_signal` evidence, optional elsewhere.
  strong = company publicly seeking assets / explicit in-licensing need / disclosed partnering intent.
  medium = pipeline failure leaving a gap, new strategic investment, announced entry into the area.
  weak = hiring, publications, conference activity, search or media attention.
- `source_type`: `company_filing` = annual/quarterly report, 10-K/20-F/8-K, HKEX/CNINFO filing;
  `tier1_media` = Reuters, Bloomberg, FT, WSJ, STAT, Endpoints News, Fierce Pharma/Biotech, BioSpace,
  BioCentury, Nikkei, Caixin, Yicai; `trade_media` = other industry outlets; `other` = blogs, aggregators.

## 3. Buyer profile

`parts/buyers_*.json` and `buyers.json` are JSON arrays of:

```json
{
  "company": "Canonical name exactly as in universe.json",
  "country": "US",
  "type": "big_pharma | mid_pharma | biotech | regional_pharma | generics | newco | consumer_health",
  "tier": "A | B",
  "obesity_position": "leader | challenger | entrant | absent_with_intent | absent | exited",
  "pipeline": [
    {"asset": "name", "mechanism": "e.g. GLP-1/GIP dual agonist", "modality": "peptide injectable | oral small molecule | antibody | siRNA | ...",
     "phase": "preclinical | Phase 1 | Phase 2 | Phase 3 | filed | marketed | discontinued", "origin": "internal | licensed from X | acquired with X",
     "url": "https://..."}
  ],
  "strategy_summary": "2-4 sentences on stated strategy in obesity/cardiometabolic.",
  "why_buy": ["reason grounded in evidence", "..."],
  "why_not": ["reason the company might pass", "..."],
  "need_tags": [
    {"tag": "oral_or_convenient_dosing", "evidence": [ {evidence object} ]}
  ],
  "recent_signals": [
    {"date": "YYYY-MM-DD", "signal": "what happened", "strength": "strong | medium | weak", "url": "https://..."}
  ],
  "historical_deals": ["deal ids from deals.json or short free-text 'YYYY-MM buyer<-seller asset'"],
  "contact_channel": {"label": "Official partnering page", "url": "https://..."},
  "suggested_deal_structure": "e.g. ex-China global license with co-development option",
  "ratings": {
    "strategy_fit":         {"score": 4,    "rationale": "why", "evidence": [ {evidence object} ]},
    "pipeline_gap":         {"score": 3,    "rationale": "why", "evidence": [ ... ]},
    "tech_complementarity": {"score": null, "rationale": "asset mechanism undisclosed; computed from need_tags when a scenario is supplied", "evidence": []},
    "deal_history":         {"score": 5,    "rationale": "why", "evidence": [ ... ]},
    "intent_signal":        {"score": 4,    "rationale": "why", "evidence": [ ... ]},
    "financial_capacity":   {"score": 5,    "rationale": "why", "evidence": [ ... ]},
    "commercial_reach":     {"score": 5,    "rationale": "why", "evidence": [ ... ]}
  },
  "negative_factors": [
    {"factor": "what lowers deal likelihood", "severity": 2, "evidence": [ {evidence object} ]}
  ],
  "evidence_basis": "innovative | generic_or_biosimilar | brand_distribution | mixed",
  "revenue_usd_bn": 58.5, "revenue_year": 2025,
  "researched_on": "YYYY-MM-DD"
}
```

Rules:
- `score` is an integer 0-5 or `null`. `null` means **Unknown** and is the right answer whenever
  the evidence was not found. A non-null score needs at least one evidence object.
- `need_tags.tag` is one of: `efficacy`, `gi_tolerability`, `muscle_preservation`,
  `weight_maintenance`, `oral_or_convenient_dosing`, `low_cogs`, `cv_metabolic_benefit`,
  `adherence`. Add a tag only when the company has publicly said (or shown by a deal) that it
  wants that attribute.
- `obesity_position` (or the equivalent position in another therapeutic area) may be `null` when the
  company has not been researched yet; the report shows it as Unknown.
- `contact_channel` is an official corporate partnering/BD page or mailbox published by the
  company. Name a person only if the company's own leadership page lists them as head of BD.
  Never guess an email address. Use `null` when none was found.
- `negative_factors.severity`: 1 minor, 2 material, 3 likely deal-blocker.
- `evidence_basis` (optional) says what kind of product the company's evidence is about. Set
  `generic_or_biosimilar` when the strategy, deals and signals found are all about generics or
  biosimilars of existing molecules. For an innovative asset, `score_buyers.py` then caps
  `strategy_fit`, `pipeline_gap` and `deal_history` at 3 and `intent_signal` at 2 (config
  `basis_caps`), because launching a generic shows commitment to the category, not appetite or
  development capability for a novel asset. Such companies remain plausible late-stage regional
  licensees. `brand_distribution` (regional rights to an originator's marketed brand) and `mixed`
  are not capped.
- Tier A = full profile (all seven dimensions attempted). Tier B = light profile
  (strategy_fit, pipeline_gap, deal_history, intent_signal attempted; the rest may be null).

## 4. Rating rubric

| Dimension | 5 | 4 | 3 | 2 | 1 | 0 |
|---|---|---|---|---|---|---|
| `strategy_fit` | Obesity/cardiometabolic named a priority growth area AND explicitly seeking external assets in the last 12 months | Named priority with active investment | Adjacent metabolic focus (T2D, MASH, CV) with stated interest | Occasional or opportunistic mention | No stated interest | Publicly exited or deprioritised |
| `pipeline_gap` | Stated intent or adjacent franchise, but no clinical-stage obesity asset (or only failed ones) | Only Phase 1 or a single-mechanism asset; clear gap | Mid-stage assets but missing a key modality/mechanism | Broad pipeline with selective gaps | Saturated pipeline (category leader); bolt-on gaps only | n/a |
| `tech_complementarity` | Computed by `score_buyers.py` from overlap between the asset's scenario tags and the buyer's `need_tags`; a buyer with no evidenced `need_tags` stays Unknown (we do not know what it wants), while a buyer whose stated needs miss the scenario scores 1; leave `null` in profiles unless the asset mechanism is known and a specific fit can be evidenced | | | | | |
| `deal_history` | 2+ obesity/metabolic in-licensing deals or acquisitions in the last 3 years | 1 in the last 3 years, or 3+ in 5 years | Active in-licensor in other areas (3+ deals in 3 years), none metabolic | Occasional in-licensing | Rarely licenses in | n/a |
| `intent_signal` | Strong signal within 12 months | Strong signal 12-24 months old, or 2+ medium signals within 12 months | One medium signal | Weak signals only | None found | Explicit statement against obesity deals |
| `financial_capacity` | Can fund an upfront of USD 1bn+ | USD 300m-1bn | USD 50-300m | Under USD 50m; milestone-heavy only | Constrained | n/a |
| `commercial_reach` | Global primary-care/cardiometabolic infrastructure (US + EU + more) | Global but specialty-focused, or strong in two major regions | Strong in one major region (China, Japan, India, LatAm...) | Limited | None | n/a |

Rules that keep ratings comparable across analysts:

- **Unknown versus "looked and found nothing".** A score of 1 on `strategy_fit`, `deal_history` or
  `intent_signal` means the standard places were checked (latest annual report, the last two
  results calls or presentations, the partnering page, twelve months of news) and nothing was
  found; cite the source that was checked. If those places were not checked, the rating is
  `null`. A keyword scan that returned nothing is not enough for a 1.
- **Age of signals.** A strong signal counts for 24 months (5 within 12 months, 4 after that); a
  medium signal counts for 24 months; older signals count as weak.
- **A completed deal is a medium intent signal**, not a strong one, unless the company also says
  it wants more. It belongs first in `deal_history`.
- **One event, at most two dimensions.** A single deal or announcement may support `deal_history`
  and one other dimension. If one source is the only evidence for three or more dimensions the
  profile is really a single data point: `validate_run.py` warns, and the other dimensions
  should be `null` until independent evidence is found.

Rate every dimension with respect to the asset in hand. Weak signals alone never justify
`intent_signal` above 2. Generic or biosimilar launches are not intent to in-license an innovative
asset (see `evidence_basis`). Out-licensing one's own assets is not `deal_history` as a buyer.
Company size is not a rating: a large
company with a saturated pipeline scores low on `pipeline_gap`.

## 5. Deal record

`deals.json` is a JSON array of:

```json
{
  "id": "2023-12-roche-carmot",
  "date": "YYYY-MM-DD",
  "buyer": "Canonical buyer", "seller": "Seller / licensor",
  "asset": "asset name(s)", "mechanism": "e.g. GLP-1/GIP", "modality": "peptide injectable | oral small molecule | ...",
  "stage_at_deal": "preclinical | Phase 1 | Phase 2 | Phase 3 | marketed | platform",
  "deal_type": "acquisition | license | regional_license | option | collaboration | newco",
  "territory": "global | ex-China | Greater China | ...",
  "upfront_usd_m": 2700, "equity_usd_m": null, "near_term_usd_m": null,
  "milestones_usd_m": 400, "total_potential_usd_m": 3100,
  "royalty": "text as disclosed, or null",
  "area": "obesity | diabetes | mash | other_metabolic",
  "buyer_motive": "one sentence",
  "pre_deal_signals": [ {"date": "YYYY-MM-DD", "signal": "public signal before the deal", "url": "https://..."} ],
  "sources": [ {"url": "https://...", "title": "...", "date": "YYYY-MM-DD", "source_type": "company_press_release"} ],
  "notes": "caveats, e.g. amounts converted from EUR"
}
```

`upfront_usd_m` is cash actually committed at signing. `total_potential_usd_m` includes
unearned milestones and is not money paid. Never put a headline "up to" number in the upfront
field. Undisclosed terms are `null`.

## 6. Universe

```json
{"company": "Canonical name", "aliases": ["other names", "中文名"], "ctgov_sponsor_names": ["exact sponsor strings"],
 "country": "US", "type": "big_pharma", "tier": "A", "revenue_usd_bn": 58.5, "revenue_year": 2025}
```

## 7. Pipeline snapshot and trials

`trials.json` (written by `collect_clinical_trials.py`):
```json
{"meta": {"source": "ClinicalTrials.gov API v2", "retrieved": "YYYY-MM-DD", "query": {...}, "total": 123},
 "trials": [{"nct_id": "NCT...", "sponsor_raw": "...", "company": "canonical or null", "sponsor_class": "INDUSTRY",
             "phase": "PHASE2", "status": "RECRUITING", "first_posted": "YYYY-MM-DD",
             "interventions": ["..."], "conditions": ["..."], "title": "..."}]}
```

`pipeline_snapshot.json` (aggregated; built by `collect_clinical_trials.py --aggregate` or by an
in-browser fetch when the shell has no network):
```json
{"meta": {"source": "ClinicalTrials.gov API v2", "retrieved": "YYYY-MM-DD", "condition_query": "obesity OR overweight", "method": "..."},
 "companies": {
   "Pfizer": {
     "total_trials": 41,
     "by_year_phase": {"2021": {"PHASE1": 3, "PHASE2": 1}, "2022": {...}},
     "interventions": [{"name": "danuglipron", "max_phase": "PHASE2", "first_seen": "2019-08-02", "last_seen": "2023-11-30", "n_trials": 9}]
   }
 }}
```
Phases use ClinicalTrials.gov tokens: `EARLY_PHASE1, PHASE1, PHASE2, PHASE3, PHASE4, NA`; a
`PHASE1|PHASE2` study counts as `PHASE2`, `PHASE2|PHASE3` as `PHASE3`. Years are the year of
`StudyFirstPostDate`, which is what makes point-in-time reconstruction possible.

## 8. Market demand

```json
{"meta": {"asset_class": "...", "retrieved": "YYYY-MM-DD"},
 "benchmark": {"name": "tirzepatide", "facts": [ {evidence object} ]},
 "demand_signals": [ {"segment": "patients | clinicians | pharma_rd | deal_market | investors", "finding": "...", "evidence": [ ... ]} ],
 "differentiation": [ {"tag": "muscle_preservation", "unmet_need": "...", "bar_to_beat": "what a buyer would need to see", "competing_assets": ["..."], "evidence": [ ... ]} ],
 "topic_trends": {"source": "PubMed", "series": {"topic": {"2019": 12, "2020": 20}}},
 "competitive_landscape": [ {"asset": "...", "company": "...", "mechanism": "...", "phase": "...", "url": "..."} ],
 "keyword_taxonomy": {"patients": ["..."], "clinicians": ["..."], "pharma_rd": ["..."], "deal_market": ["..."], "investors": ["..."]},
 "limits": ["what could not be measured and why"]}
```

## 9. Scores

`scores.json`: `{"meta": {...weights, scenario, generated...}, "buyers": [ ... ]}` where each buyer has
`company, rank, opportunity_score (0-100 or null), coverage (0-1), penalty_points, evidence_confidence (0-100),
confidence_label, map: {x_fit, y_intent, bubble}, dimensions: {dim: {score, weight, contribution, n_evidence}},
unknown_dimensions: [...], flags: [...]`.

Formula: `opportunity = 100 * sum(w_d * r_d / 5 for known d) / sum(w_d for known d) - penalty`,
`penalty = min(cap, points_per_severity * sum(severity))`, `coverage = sum(w_d for known d)`.
Buyers with coverage below `min_coverage_for_ranking` (default 0.60) are listed but not ranked.
When `basis_caps` apply, the capped dimension carries `capped_from` and the buyer the flag `capped_generic_basis`.
`evidence_confidence = 100 * sum(w_d * best(tier_weight * recency_factor) over evidence of d)` over
all dimensions, so Unknown dimensions pull confidence down rather than the opportunity score.

## 10. Analyst narrative

`narrative.json` holds the judgment text that code must not invent. `generate_report.py` reads it
if present and otherwise prints a clearly marked data-only fallback. All values are Markdown
strings in the report language.

```json
{
  "executive_summary": "3-5 bullets or short paragraphs",
  "market_opportunity": "...",
  "competitive_landscape": "...",
  "positioning": "...",
  "strategies": {
    "<company exactly as in scores.json>": {
      "entry_point": "who or which channel to approach first, and why",
      "value_proposition": "what this buyer has shown it wants and what the asset would need to demonstrate",
      "data_package": ["evidence to prepare, phrased as requirements"],
      "obstacles": ["likely objections or blockers"],
      "suggested_structure": "deal structure with a comparable from deals.json"
    }
  },
  "caveats": ["plain sentences on what is Unknown, not connected or unverified"]
}
```

Every factual statement in it must be traceable to the run's own files. Where the asset's data
are unknown, write value propositions conditionally and never claim superiority to the benchmark.
