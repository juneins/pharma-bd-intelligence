---
name: pharma-bd-intelligence
description: Pharma business-development intelligence for a drug asset in development. Finds and ranks the companies most likely to license, acquire, co-develop or invest in the asset, using public pipeline data, deal history, company strategy and intent signals, and produces a sourced buyer longlist, shortlist, BD mapping chart, outreach strategy and change radar. Use this whenever the user wants potential buyers, licensees or partners for a drug or biotech asset, a license-out or partnering strategy, pharma BD or competitive intelligence, pipeline gap analysis, comparable deal analysis, buyer scoring, or monitoring of deal signals, including requests in Chinese such as 医药BD, 找买方, 潜在买方, 对外授权, License-out, 引进授权, 管线缺口, 交易对标, 商务拓展, even if they do not say "BD intelligence".
---

# Pharma BD Intelligence

Given a drug asset in development, work backwards from public evidence to the companies most
likely to buy, in-license, co-develop or invest in it, and hand the user something they can act
on: who to approach, why each might say yes or no, what to show them, and how sure we are.

Work like a BD analyst, a competitive-intelligence analyst and a life-sciences investor at once.
The output is only useful if a sceptical head of BD could click through every claim, so the whole
workflow is built around evidence objects with real URLs and dates.

## Ground rules (and why they exist)

1. **Keep the asset's confidential details local.** Fill `asset_profile.yaml` first. Only the
   `public_description` line may be used to build web searches or API calls. Structures,
   sequences, target details, clinical data and patent strategy stay out of every outbound
   request unless the user explicitly authorises a specific disclosure. An unpublished asset
   leaking into a search log can damage patentability and negotiating position.
2. **Do not assume the asset is better than its benchmark, and do not guess its mechanism.**
   Differentiation claims are hypotheses until the user supplies data. Score them as scenarios.
3. **Every claim carries a source the user can open.** Use only URLs returned by a tool in this
   run. If something cannot be sourced, the value is `null` and the report says Unknown. A
   wrong-but-confident profile sends a BD team to the wrong door; an honest gap just prompts a
   phone call.
4. **Weak signals are not buying intent.** Hiring, publications, conference talks and search or
   media attention can raise a flag; they never justify an intent rating above 2 by themselves.
   Anonymous aggregate search volume cannot be attributed to a company at all, so it informs
   market demand and positioning, never the buyer ranking.
5. **Size is not a score.** Rank by fit, gap, behaviour and intent using the rubric. The
   companies that need an asset most are often not the biggest.
6. **Separate money paid from money promised.** Upfront, equity, near-term payments, milestones
   and "up to" totals go in separate fields. Headline totals are not comparable across deals.
7. **Say what is not connected.** Subscription databases (Cortellis, Pharmaprojects, Evaluate,
   医药魔方, Bombora and so on) are optional connectors. If one is not available, say so and
   carry on with public sources. Never work around a paywall or login.
8. **Scores are relative rankings, not deal probabilities.** Say this in every report.

## Workflow

Create a run directory `runs/<asset-slug>/<YYYY-MM-DD>/` and keep everything for the run in it.
File shapes are defined in `references/schemas.md`; read it before writing any JSON.

### Step 0. Check what this environment can reach

Before planning, find out which data routes work here, because they differ a lot between a local
machine, a cloud sandbox and a chat with connectors:

- Are there MCP connectors for ClinicalTrials.gov, PubMed, ChEMBL, Open Targets or a commercial
  database? Prefer them.
- Can the shell reach `clinicaltrials.gov` and `eutils.ncbi.nlm.nih.gov`? Try
  `python scripts/collect_clinical_trials.py --condition obesity --max-pages 1 --out /tmp/t.json`.
  Exit code 2 means the host is blocked: use the fallbacks in `references/data-sources.md`
  (browser fetch with `--from-raw`, web search, or user uploads).
- Is web search available? Are sub-agents available (useful for researching many companies in
  parallel)? Is there a scheduler (for the radar)?

Tell the user in one or two lines which routes are live and what that means for depth.

### Step 1. Asset profile

Copy `templates/asset-profile.yaml` into the run directory and fill it from what the user said.
Unknown fields stay `Unknown`. Ask the user only for what changes the analysis: stage, modality,
territories on offer, deal models they would accept, and which differentiation hypotheses have
data behind them. Confirm the one-line `public_description` that may be used externally.

### Step 2. Candidate universe

Build `universe.json` from buyer archetypes, not a top-20-by-revenue list: category leaders,
large companies not yet in the category, companies with a gap after a failure, commercial
capability without an asset, regional licensees, venture-backed newcos created to in-license,
generics and biosimilar players, royalty/financing buyers, consumer and telehealth channels.
Aim for 50-100 names and let evidence coverage decide the final count. See
`references/pharma-bd-methodology.md`. For obesity and metabolic assets start from
`examples/obesity-nextgen/universe.json` and refresh it.

### Step 3. Collect evidence (four modules)

Run these in parallel where the environment allows. With sub-agents, split the universe by
region or archetype and give each agent `references/schemas.md` plus the rules above.

- **A. Market demand** -> `market.json`. Benchmark facts, demand signals by segment, the unmet
  need and "bar to beat" on each differentiation axis, competitive landscape, keyword taxonomy,
  topic trends from PubMed and ClinicalTrials.gov counts, and an honest `limits` list. Domain
  guide for obesity: `references/obesity-market-framework.md`.
- **B. Pipeline gaps** -> `pipeline_snapshot.json` and each buyer's `pipeline`.
  `python scripts/collect_clinical_trials.py --condition "<condition>" --sponsor-class INDUSTRY --universe universe.json --out trials.json --aggregate pipeline_snapshot.json`
  then read company pipelines and filings for what the registry misses (partnered and
  academic-sponsored trials, preclinical assets, discontinuations).
- **C. Buyer intent** -> `recent_signals`, `intent_signal` ratings, `need_tags`, negative
  factors. Grade every signal strong/medium/weak as in `references/buyer-intent-signals.md`.
- **D. Deal history** -> `deals.json`. Start from `data/deals_seed.json` (obesity, diabetes,
  MASH, metabolic), check for newer deals, and add comparables for the asset's area and stage.

Write buyer profiles as `parts/buyers_*.json`. Tier A profiles attempt all seven dimensions;
tier B profiles attempt strategy, gap, deal history and intent. Rate with the rubric in
`references/schemas.md` section 4 and the guidance in `references/scoring-methodology.md`.
Leave `tech_complementarity` as `null` unless the mechanism is known and a specific fit is
evidenced; the scenario mechanism in step 5 handles undisclosed assets.

### Step 4. Merge and validate

```
python scripts/deduplicate_evidence.py --parts parts/buyers_*.json --universe universe.json --out-buyers buyers.json --out-evidence evidence.jsonl --report dedupe_report.json
python scripts/validate_run.py --run .
```

Fix every error the validator reports before scoring, and read the warnings: a source that is the
only evidence for three or more dimensions, a media outlet labelled tier-1 that is not, or intent
evidence without a strength all inflate a profile. Read its coverage statistics: they go into
the report and tell you where the analysis is thin. Spot-check citations: re-open a sample of
evidence URLs (30 objects or 10% of the total, whichever is larger, weighted toward the shortlist;
see `evals/evaluation-methodology.md`) and confirm each says what the claim says. Correct or remove anything that does not hold.

### Step 5. Score

```
python scripts/score_buyers.py --buyers buyers.json --out scores.json --csv scores.csv
```

- Weights live in `config/scoring.json`. Use `--preset regional_license | asset_acquisition |
  preclinical_asset` or `--weights` when the asset type, stage or deal model calls for it, and
  tell the user which weights were used.
- For an asset whose mechanism is undisclosed, run the base case first, then one scenario per
  differentiation hypothesis the user cares about, for example
  `--scenario oral_or_convenient_dosing --out scores_oral.json`. A scenario asks "if the asset
  proved this, who moves up?" and is the honest way to use unproven differentiation.
- Buyers below the coverage threshold are listed but not ranked. Do not pad their ratings to get
  them ranked.
- Pass `--as-of <run date>` when re-scoring an older run so recency is measured from that date.
- Scenario rankings are separate files; summarise in the narrative which buyers move and why.

### Step 6. Analyst narrative and report

Write `narrative.json` (shape in `references/schemas.md` section 10): executive
summary, market opportunity, competitive landscape, positioning, and for each shortlisted buyer
an entry point, value proposition, data package to prepare and likely obstacles. Ground every
sentence in the collected evidence; where the asset's data are unknown, phrase the value
proposition as what would need to be shown.

```
python scripts/generate_report.py --run . --lang zh --out-md report.md --out-html report.html --out-svg bd_mapping.svg
```

Use the user's language for `--lang` (`zh` or `en`). Open the HTML once to check the chart and
tables before handing it over.

If the user wants a PDF:

```
python scripts/export_pdf.py --html report.html --out report.pdf
```

It drives a local Chrome, Chromium or Edge; the report's print stylesheet sets 12pt body text, puts
the wide tables and the BD map on landscape pages and adds page numbers. On Linux servers pass
`--font-dir` with TrueType-flavoured fonts (for example Noto Sans SC) so Chinese text embeds
properly; the script's docstring explains why. Check the result: measure the font size actually
embedded (`pdffonts`, or any PDF text tool), because one element wider than the page makes the
browser shrink the whole document and the text comes out tiny. Exit code 2 means no browser was
found; tell the user to print the HTML to PDF from their own browser.

### Step 7. Opportunity radar (incremental runs)

On every run after the first:

```
python scripts/diff_runs.py --prev runs/<asset>/<previous-date> --curr runs/<asset>/<today> --out radar.md --json radar.json
```

then regenerate the report so the radar section is filled. If the environment has a scheduler,
offer a recurring run (monthly is usually enough; weekly around major congresses and earnings
seasons). If it does not, say so and suggest when to re-run manually.

### Step 8. Back-test (on request, or when weights are changed)

```
python scripts/backtest.py --deals deals.json --universe universe.json --pipeline pipeline_snapshot.json --buyers buyers.json --attention attention.json --out backtest_results.json --md backtest_results.md
```

This replays historical deals using only information dated before each deal and compares four
models (attention only, pipeline gap, deal preference, multi-signal) against a size ordering.
Read `evals/evaluation-methodology.md` before interpreting it: samples are small, and the
purpose is to check whether a signal earns its weight, not to produce a headline accuracy number.

## Deliverables

Every run produces, in `report.md` and `report.html`:

1. **Executive Summary**: market opportunity, competitive landscape, positioning, best deal opportunities.
2. **Buyer Longlist**: 50-100 companies with rank, score, coverage and confidence.
3. **Buyer Shortlist**: the top 10-20 with pipeline, strategy, why buy, why not, past deals,
   latest signals, public BD contact channel, suggested structure, score, confidence, dated sources.
4. **BD Mapping**: bubble chart of strategic fit (x) against current intent (y), bubble size =
   deal capacity, colour = evidence confidence.
5. **Actionable BD Strategy**: per shortlisted buyer.
6. **Opportunity Radar**: what changed since the last run.

In the chat reply give the three or four findings that matter most, the main caveats (what is
Unknown, what was not connected), and the files. Do not paste the whole report.

## Contacts

List only official partnering or BD channels published on the company's own site. Name an
individual only when the company's leadership page lists them as head of BD. Never infer or
construct email addresses, and never present a guessed contact as real.

## Reference map

| Read this | When |
|---|---|
| `references/schemas.md` | Before writing or reading any run file |
| `references/data-sources.md` | Step 0 and whenever a source is unreachable |
| `references/pharma-bd-methodology.md` | Building the universe, deal structures, outreach strategy |
| `references/buyer-intent-signals.md` | Grading signals in module C |
| `references/scoring-methodology.md` | Rating, weights, scenarios, sensitivity |
| `references/obesity-market-framework.md` | Obesity and metabolic assets |
| `evals/evaluation-methodology.md` | Back-testing and quality checks |
| `examples/obesity-nextgen/` | A complete worked run to copy the shape of |
