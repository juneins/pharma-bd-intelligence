# Buyer Scoring Model: how it works and how to use it well

This explains the scoring that `scripts/score_buyers.py` applies to `buyers.json`, so that you
can rate consistently, read the output correctly and explain it to the user. The formula and the
output shape are defined in `references/schemas.md` section 9; the rubric anchors are in section
4; all numbers come from `config/scoring.json`. If this file and the config ever disagree, the
config wins.

## Contents
1. What the score is for
2. Dimensions and default weights
3. Applying the rubric consistently
4. Unknown handling and renormalisation (worked example)
5. Penalties
6. Evidence confidence (worked example)
7. Scenario scoring for undisclosed assets
8. Presets and when to change weights
9. BD Mapping axes
10. Sensitivity checks
11. Limits

## 1. What the score is for

The opportunity score (0-100) ranks candidate buyers relative to each other for one asset at one
date. It tells the user where to spend outreach effort first and why. It is not a probability
that a deal will happen, and two scores from different runs or assets are not comparable.

## 2. Dimensions and default weights

| Dimension | Default weight | Question it answers |
|---|---|---|
| `strategy_fit` | 0.20 | Is obesity/cardiometabolic a stated priority, and are they looking outside? |
| `pipeline_gap` | 0.20 | Is there a hole this asset could fill? |
| `tech_complementarity` | 0.15 | Does the asset's differentiation match what this buyer says it wants? |
| `deal_history` | 0.15 | Do they actually in-license, and in this area? |
| `intent_signal` | 0.15 | Have they signalled, recently, that they want assets like this? |
| `financial_capacity` | 0.10 | Can they pay a stage-appropriate upfront and fund development? |
| `commercial_reach` | 0.05 | Can they launch where the value is? |

Need and intent carry most of the weight; money and reach carry little. This is deliberate:
capacity is rarely what decides an obesity deal, while a filled slot or a stated exit usually is.

## 3. Applying the rubric consistently

- **Rate from evidence, then read the anchor.** Collect the evidence first, then pick the highest
  anchor whose conditions are fully met. If a company meets half of the 5 anchor, it is a 4 or 3.
- **Use the anchors literally.** `strategy_fit` 5 needs both a named priority and an explicit
  search for external assets within 12 months. `deal_history` 5 needs two or more
  obesity/metabolic in-licensing deals or acquisitions in three years, counted from `deals.json`.
- **Write the rationale as the anchor plus the fact:** "Named priority with active investment
  (2026 investor day); no explicit external search found."
- **Keep size out.** Revenue only enters through `financial_capacity` and `commercial_reach`. A
  category leader with a saturated pipeline gets `pipeline_gap` 1.
- **Calibrate across the set.** After rating ten profiles, re-read all the 5s and 0s side by side
  and check they meet the same bar. Raters drift upward late in long sessions.
- **When torn between two scores, choose the lower and say why.** Overrating is more harmful
  than underrating because it sends outreach to the wrong place.

## 4. Unknown handling and renormalisation

A rating is `null` (Unknown) when no evidence was found. Unknown is not zero: zero means
evidence of absence (e.g. a stated exit). The score uses only known dimensions and rescales by
their weight, so missing research neither punishes nor rewards a company. Coverage records how
much of the model was actually informed.

Worked example (default weights). ExampleCo has:

| Dimension | Weight | Rating | w x r/5 |
|---|---|---|---|
| strategy_fit | 0.20 | 4 | 0.160 |
| pipeline_gap | 0.20 | 5 | 0.200 |
| tech_complementarity | 0.15 | null | - |
| deal_history | 0.15 | 3 | 0.090 |
| intent_signal | 0.15 | 2 | 0.060 |
| financial_capacity | 0.10 | null | - |
| commercial_reach | 0.05 | 4 | 0.040 |

Known weight (coverage) = 0.20 + 0.20 + 0.15 + 0.15 + 0.05 = 0.75. Weighted sum = 0.550.
Opportunity before penalty = 100 x 0.550 / 0.75 = 73.3.

Coverage 0.75 is above `min_coverage_for_ranking` (0.60), so ExampleCo is ranked. A company with
only `strategy_fit` and `deal_history` known (coverage 0.35) is listed but not ranked, because a
high score from two dimensions would be misleading.

Renormalisation has one known side effect: a company with few but high ratings can outscore a
thoroughly researched one. That is why coverage and evidence confidence are shown beside every
score, and why the report should flag high scores with low coverage.

## 5. Penalties

Negative factors subtract points after renormalisation:
`penalty = min(cap, points_per_severity x sum(severity))`, with 4 points per severity unit and a
cap of 20 by default. In the example, a just-signed competing deal (severity 2) and a CEO
transition (severity 1) give 4 x 3 = 12 points, so the final opportunity is 73.3 - 12 = 61.3.

The cap stops penalties from swamping the model; a genuine deal-blocker should still show up
clearly in `why_not` and the report narrative. Do not double count: if a stated exit already set
`strategy_fit` to 0, a severity-3 negative factor for the same statement is legitimate only if
you judge it a blocker beyond the rating; say so in the rationale.

## 6. Evidence confidence

Evidence confidence (0-100) answers a different question: how well supported is this profile?
For each dimension, take the best evidence item, scored as source-tier weight x recency factor;
weight it by the dimension weight; sum across all seven dimensions (Unknown dimensions contribute
zero).

Worked example (ExampleCo, today 2026-12-04):

| Dimension | Weight | Best evidence | Tier x recency | Contribution |
|---|---|---|---|---|
| strategy_fit | 0.20 | Company filing, 5 months old | 1.0 x 1.0 | 0.200 |
| pipeline_gap | 0.20 | Registry (ClinicalTrials.gov), 14 months | 1.0 x 0.85 | 0.170 |
| tech_complementarity | 0.15 | none | 0 | 0 |
| deal_history | 0.15 | Tier-1 media, 30 months | 0.8 x 0.7 | 0.084 |
| intent_signal | 0.15 | Trade media, 3 months | 0.7 x 1.0 | 0.105 |
| financial_capacity | 0.10 | none | 0 | 0 |
| commercial_reach | 0.05 | Undated other source | 0.4 x 0.5 | 0.010 |

Sum = 0.569, so evidence confidence = 57, label Medium (45-69). Two Unknown dimensions cost 25
points of confidence but nothing in the opportunity score. That split is intentional: the score
says "how attractive, on what we know", the confidence says "how much we know".

To raise confidence, replace secondary sources with primary ones (a press release instead of a
trade article) and fill Unknown dimensions, starting with the heaviest weights.

## 7. Scenario scoring for undisclosed assets

When the asset's mechanism and data are Unknown, `tech_complementarity` cannot be rated from the
asset itself. Leave it `null` in profiles. Instead, the user (or the run) supplies a scenario:
a set of `scenario_tags` from the eight `need_tags`, meaning "suppose the asset turns out to be
differentiated on these axes". The script takes the share of the scenario tags
that the buyer has evidenced `need_tags` for and maps it through `scenario_fraction_to_rating`:
all matched -> 5, at least half -> 4, some -> 3, none -> 1. A buyer with no evidenced
`need_tags` at all stays Unknown: not knowing what a company wants is different from knowing it
wants something else. Because of that, a scenario only moves buyers whose needs are documented,
so the value of scenario scoring grows with `need_tags` coverage; check how many buyers carry
tags before reading much into a scenario ranking.

Run the base case with no scenario (tech_complementarity Unknown for all), then one scenario per
credible hypothesis, for example `[muscle_preservation]`, `[oral_or_convenient_dosing, low_cogs]`,
`[gi_tolerability, adherence]`. Buyers that rank high across scenarios are robust targets; buyers
that jump only in one scenario are conditional targets, worth approaching once data support that
differentiation. Label every scenario result as conditional on an unproven hypothesis.

## 8. Presets and when to change weights

`config/scoring.json` ships three presets alongside the default:

- **`regional_license`** raises `commercial_reach` to 0.15 and lowers `financial_capacity` and
  `tech_complementarity`: for regional deals, local launch capability matters more than deep
  pockets.
- **`asset_acquisition`** raises `financial_capacity` to 0.20 and drops `commercial_reach` to 0:
  the buyer must fund the purchase, and reach is less relevant for a pre-commercial asset.
- **`preclinical_asset`** raises `tech_complementarity` and `deal_history` to 0.20: early assets
  sell on scientific fit to habitual early-stage dealmakers.

Choose a preset from the asset profile's `deal.scoring_preset`. Change weights only for a stated
reason (asset type, stage, deal model), record the reason in the run, keep weights summing to
1.0, and run the default alongside so the effect is visible. Never tune weights until a favoured
company comes out on top.

## 9. BD Mapping axes

The BD Mapping bubble chart in the report places each buyer by:
- **x_fit** = 0.4 strategy_fit + 0.4 pipeline_gap + 0.2 tech_complementarity;
- **y_intent** = 0.7 intent_signal + 0.3 deal_history;
- **bubble size** = financial_capacity; **colour** = evidence confidence.

Read it in quadrants: high fit and high intent are first-wave targets; high fit and low intent
are education targets (they need the asset's story before they know they want it); low fit and
high intent are active dealmakers for whom the asset may not fit the slot; low and low are
deprioritised. Unknown dimensions within an axis are handled by the script; check the report's
flags for points placed on thin evidence.

## 10. Sensitivity checks

Run these before presenting a ranking and mention any that change the top five:
1. **Reweighting.** Default vs the relevant preset; also equal weights (1/7 each).
2. **Drop one dimension.** Re-score without each dimension in turn. If a company's rank depends
   on a single dimension, say which one and how solid its evidence is.
3. **Scenario comparison.** Base case vs each scenario (section 7).
4. **Penalty off.** Shows how much negative factors drive the order.
5. **Coverage filter.** Rank only buyers with coverage at or above 0.75 and compare.

A ranking that survives these is worth acting on; one that flips should be presented as tiers
("top group") rather than an exact order.

## 11. Limits

- The score is a relative ranking, not a calibrated probability of a deal.
- Rubric ratings are analyst judgments on public evidence; another analyst may differ by a point.
- Public evidence lags private reality: companies often decide in private months before signals
  appear, and many deals have no public precursor.
- Back-test evidence is thin. Checking whether past buyers would have ranked highly before
  their deals (using point-in-time pipelines and `pre_deal_signals`) is a sanity check on a small
  sample, not validation.
- Unknown dimensions are excluded rather than imputed; read every score with its coverage and
  confidence.

## Asset-kind calibration (generics evidence)

The rubric is applied with respect to the asset in hand. A recurring trap, found on the first real
run of this skill, is that generics and biosimilar companies launching copies of existing
molecules look like ideal buyers on a literal reading: the category is a stated priority, they
have no innovative asset (a large "gap"), and they announce launches and supply deals every
quarter. None of that shows appetite, budget or development capability for an innovative
development-stage asset.

So each buyer profile can carry `evidence_basis`. When it is `generic_or_biosimilar` and the asset
is innovative (the default `--asset-kind innovative`), `score_buyers.py` caps `strategy_fit`,
`pipeline_gap` and `deal_history` at 3 and `intent_signal` at 2 (`basis_caps` in the config). The
output keeps the original value in `capped_from` and flags the buyer `capped_generic_basis`, so
the adjustment is visible. These companies stay on the longlist as plausible late-stage regional
licensees; use the `regional_license` preset to look at them in that role. When the asset itself
is a generic or biosimilar, pass `--asset-kind generic` and no caps apply.

Regional rights to an originator's marketed brand (`brand_distribution`) are real in-licensing
behaviour and are not capped, but say in the narrative that the precedent is for marketed
products, not development-stage ones.
