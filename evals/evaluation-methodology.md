# Evaluation methodology

This note explains how to test whether the skill finds real buyers, and how to read the result
without fooling yourself. It covers four checks: the historical back-test (`scripts/backtest.py`),
citation accuracy, data completeness and explainability review.

## 1. Historical back-test

### 1.1 Question it answers

"If we had run a simple version of this ranking just before each past obesity deal, using only
what was public at the time, how high would the eventual buyer have ranked?" It does **not**
estimate the probability that a deal happens (only completed deals are observed), and it does not
test the full research-based score in `score_buyers.py`, which depends on analyst ratings that
cannot be rebuilt point-in-time.

### 1.2 How to run

From the skill root:

```
python3 scripts/backtest.py --deals RUN/deals.json --universe RUN/universe.json \
    --pipeline RUN/pipeline_snapshot.json [--buyers RUN/buyers.json] \
    [--attention RUN/attention.json] [--areas obesity] [--from 2019-01-01] [--to YYYY-MM-DD] \
    [--k 10] [--bootstrap 2000] [--seed 7] \
    [--out RUN/backtest_results.json] [--md RUN/backtest_results.md]
```

- `--buyers` is read only for `revenue_usd_bn` (size proxy); `universe.json` revenue is the fallback.
- `--attention` is optional: `{"companies": {"Company": {"2019": 12, "2020": 15}}}`.
- Exit codes: 0 success, 2 bad input or arguments, 3 no deal could be evaluated (outputs are still
  written so the exclusion table can be read).
- Tests: `python3 -m unittest discover -s scripts/tests -p "test_backtest*.py" -v`.
- Output is deterministic for a given seed, so two runs can be diffed.

### 1.3 Evaluation unit and candidates

- A deal is evaluated when its date is within `--from/--to`, its `area` is in `--areas`, and its
  buyer resolves (canonical name, alias or sponsor name) to a universe company.
- Deals whose buyer is outside the universe are excluded and **counted** (`excluded_by_reason`,
  `out_of_universe_buyers`). This is a selection effect: surprise buyers are exactly the cases a
  ranking over a fixed list would miss. Report the count next to every headline number.
- Candidates for a deal: every universe company except the seller and except entries that share
  a name or alias with the buyer (subsidiaries or duplicate listings). The actual buyer is the
  single positive; all other candidates are treated as negatives.

### 1.4 Point-in-time rule and how to audit it

For a deal dated D in year Y:

| Feature | Data allowed |
|---|---|
| Pipeline (M2) | `by_year_phase` years Y-5 .. Y-1 only |
| Attention (M1) | years Y-3 .. Y-1 only |
| Deal history (M3) | deals dated strictly before D, never the deal itself |
| Size (M0) | static revenue (known mild look-ahead, see caveats) |

Same-year yearly counts are excluded because a trial first posted in year Y may post-date a deal
signed in year Y. Every read goes through `PointInTimeGuard`, which raises `LookaheadError` if a
year > Y-1 or an event dated on/after D (or the deal's own id) is read. The test suite checks the
guard directly and checks that a large same-year attention value cannot move a rank.

To audit a run: (1) open `per_deal[*].buyer_features` and confirm the trial counts and prior-deal
counts by hand for two or three deals; (2) confirm `pipeline_snapshot.json` years are
`StudyFirstPostDate` years; (3) confirm no deal in `deals.json` was dated from a later report
rather than the announcement. The intervention-level fields of the snapshot (`max_phase`,
`last_seen`) describe the registry at retrieval time and are deliberately not used.

### 1.5 Models

All parameters are named constants at the top of `backtest.py`. **They were fixed before looking
at any result and must not be tuned on the same deals.** Tuning on the evaluation deals turns an
out-of-sample test into an in-sample fit and makes every number below meaningless. If you change a
constant, evaluate on deals that were not used to choose it (for example, deals added after the
change) and record the change.

- **M0 size baseline.** score = `revenue_usd_bn`. Missing revenue ranks last (tied).
- **M1 attention.** score = sum of the attention proxy over Y-3..Y-1. True search-engine volumes are
  anonymous aggregates that cannot be attributed to a company, so a company-level proxy such as
  PubMed publication counts is the closest stand-in. Without an attention file M1 is "not
  evaluable" and is left out of M4.
- **M2 pipeline gap.** Over Y-5..Y-1 let n = obesity trials as lead sponsor,
  A = min(1, ln(1+n)/ln(11)), L = 1 if any PHASE3 trial was first posted in the window.
  gap = 0.25 if n = 0, else A x (1 - 0.6 L) + 0.25.
  Reasoning: a company that is running obesity trials but has no late-stage asset fits the
  "wants in but lacks an asset" pattern and scores highest; a company with late-stage assets is
  partly saturated; a company with no visible trials is ambiguous (no interest, or interest not yet
  visible) and gets the floor value, equal to the offset.
- **M3 deal preference.** score = sum over the candidate's prior deals as buyer (any metabolic
  area: obesity, diabetes, mash, other_metabolic) of exp(-age_years / 3).
- **M4 multi-signal.** For each component model, convert the candidate's within-deal average rank
  r to a percentile p = (N - r)/(N - 1) (1 = top). M4 = mean of p over M0, M2, M3 and M1 when
  available. `M4_no_attention` drops M1. The ablation reports M4 - M4_no_attention with a paired
  bootstrap CI: it answers "does attention data add anything?".
- **R random.** Analytic expectation of a uniformly random order.

### 1.6 Ranks and metrics

Scores are ranked descending. Ties get the average rank. Hit@k and reciprocal rank are computed as
expectations under uniformly random tie-breaking, so a model that ties everyone equals random
exactly. For deal i with N_i candidates and buyer rank r_i:

| Metric | Formula |
|---|---|
| Recall@k | mean_i P(r_i <= k) |
| Precision@k (lower bound) | mean_i P(r_i <= k) / k |
| MRR | mean_i E[1 / r_i] |
| Mean / median rank | of r_i (average rank for ties) |
| Lift vs random | sum hit_i / sum (k/N_i); sum rr_i / sum (H_N_i / N_i) |
| Lift vs M0 | ratio of sums (equivalently, of means) of model vs M0 |
| Difference vs M0 | mean_i (x_i - x_i^M0) |
| Random | Recall@k = k/N, MRR = H_N/N, mean rank = (N+1)/2 |

Precision@k is a lower bound because only one observed buyer per deal counts as relevant;
another top-k company may well have bid. All intervals are percentile bootstrap 95% CIs over
deals (resample deals with replacement, `--bootstrap` times, fixed `--seed`); model comparisons
use the same resamples (paired). A ratio is undefined in a resample whose denominator is 0; the
count of such resamples is reported as `bootstrap_undefined`.

A second block repeats all metrics excluding deals in which Novo Nordisk or Eli Lilly is the buyer:
repeat acquirers flatter history-based models, and the category leaders are not the target
audience for most out-licensing assets.

### 1.7 Reading the results honestly

To claim "the multi-signal model beats size ordering" you need **all** of:

1. The 95% CI of `diff_mrr_vs_M0` (or `diff_recall_vs_M0`) for M4 excludes 0 on all deals.
2. The same direction holds in the block excluding Novo Nordisk and Eli Lilly.
3. The constants were not changed after seeing these deals.
4. The share of deals excluded for an out-of-universe buyer is small, or the conclusion is stated
   as conditional on the buyer being in the universe.

With fewer than about 40 deals, expect a non-significant result. The bootstrap CI of an MRR on
20-30 deals typically spans 0.2 or more, while plausible true differences between reasonable
rankers are around 0.05-0.15. A non-significant result therefore means "not enough deals to tell",
not "the models are equal" and not "the skill does not work". Report the point estimates, the
intervals and the n, and say which way the estimates lean. Lift vs random is the weakest claim:
almost any sensible signal beats random on a hindsight-assembled universe.

Warning signs: M3 strongly ahead only because of the category leaders; a big gain that
disappears when one deal is dropped (look at the per-deal table); M2 or M1 coverage gaps (many
companies absent from the snapshot or attention file tie at the bottom).

### 1.8 Extending the deal set without selection bias

- Write inclusion rules **before** collecting: area, date range, minimum deal type (license,
  option, acquisition, collaboration with an obesity asset), territory, and the source used to
  enumerate deals (for example, every obesity deal in a named deal tracker or press-release search
  over the period, not the deals you remember).
- Include every deal that meets the rules, especially those where the buyer was a surprise (small,
  regional or new entrant) and those with undisclosed terms.
- Do not add companies to the universe because they appeared as buyers; that inflates every
  model. If the universe must change, version it, and report results for the old and the new
  universe separately.
- Record each deal's announcement date from the primary press release.
- Keep a list of deals considered and rejected, with the reason.

### 1.9 Adding a truly point-in-time attention source

The bundled proxy (publication counts by year) is reconstructed today, so late indexing can leak
into earlier years. If you have a source that was recorded at the time (an archived monthly
media-monitoring export, a stored search-volume series for company-named queries, a dated news
count), convert it to `{"companies": {"Name": {"YYYY": value}}}` using only values recorded during
that year, keep the raw export alongside, and run with `--attention`. Then read the ablation block:
only a CI for `delta_mrr` that excludes 0 supports adding attention to the production score.
Never fill missing years with later values.

## 2. Citation accuracy

Every rating and claim in `buyers.json` rests on evidence objects with URLs.

1. Draw a random sample with a fixed seed: at least 30 evidence objects or 10%, whichever is
   larger, stratified by `source_type` and by rating dimension, plus every evidence object behind
   a rating of 5 or an `intent_signal` of 4-5.
2. Re-open each URL. Record: reachable (yes/no), the page supports the `claim` (supports / partly /
   does not), the date matches, the `source_type` is right, any quote is verbatim and under 15 words.
3. Report the share in each class with a Wilson 95% interval. A target is >= 95% "supports" for
   strong evidence; any "does not support" behind a top-ranked company is a blocker for the report.
4. Fix by downgrading the rating to what the remaining evidence supports, or to `null`.

## 3. Data completeness

Run `python3 scripts/validate_run.py --run RUN --json RUN/validation.json`. Its coverage section
gives the share of known (non-null) ratings per dimension, evidence counts by `source_type`, and
the share of evidence with a full date. Read these before the ranking: a dimension known for under
half of the companies cannot discriminate between them, and companies with low coverage should be
shown as "insufficient evidence" rather than ranked low. For the back-test also check
`meta.pipeline_coverage`, `meta.attention_coverage` and `meta.revenue_coverage` in
`backtest_results.json`.

## 4. Explainability review

For the top 10 companies in `scores.json`, a reviewer who did not do the research should be able to
answer from the report alone: why this company (two evidence-backed reasons), why not (at least
one honest reason or negative factor), what would change the ranking, and which ratings are
Unknown. Score each company pass/fail on: every reason maps to an evidence object; no rating above
the rubric anchor its evidence supports; weak signals do not carry `intent_signal` above 2; size
is not used as a reason by itself. Record failures and fix them before the report is shared.

## 5. What to report

State the number of deals evaluated and excluded (with reasons), the headline metrics with CIs on
both blocks, the ablation, the caveats list from the output verbatim, and the date and seed of the
run. Keep the caveats next to the numbers, not in an appendix.
