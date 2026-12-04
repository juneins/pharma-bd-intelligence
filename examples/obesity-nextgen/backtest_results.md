# Back-test: does the ranking find the eventual buyer?

Deals 2019-01-01 to 2026-12-04, areas: obesity. Universe: 86 companies. Evaluated: 32 of 42 deals; excluded: 10.

## Caveats (read first)

- Small sample: 32 deals were evaluated, so confidence intervals are wide and a non-significant difference between models is the expected outcome, not evidence that the models are equal.
- The universe was assembled with hindsight (survivorship): companies that later became buyers are more likely to have been included, which flatters every model, including the baseline.
- 1 deal(s) were excluded because the buyer is outside the universe; this is a selection effect, and surprise buyers are exactly the cases the ranking would miss.
- Only completed, announced deals are observed; failed negotiations and private interest are invisible, so this measures how well models rank eventual buyers, not the probability that a deal happens.
- Precision@k counts only observed deals as positives and is therefore a lower bound: unobserved interest is not absence of interest.
- Trial data counts lead sponsors only; collaborator roles and licensed-in programmes run by partners are missed.
- Registry entries can be edited after first posting (phase, sponsor, interventions), so even first-posted-year aggregates are not a perfect point-in-time record.
- Revenue is a static present-day figure, a mild look-ahead; company size ranks are stable over a few years, so the effect on M0 is expected to be small.
- Intent signals (statements, hiring, media) are excluded from the back-test because dated historical coverage is uneven and would leak hindsight.
- Repeat acquirers flatter history-based models (M3); see the breakdown that excludes Novo Nordisk and Eli Lilly as buyers.
- Model constants were fixed before looking at results; re-tuning them on these same deals would turn this back-test into an in-sample fit.
- The attention proxy is company-level (e.g. publication counts). True search-engine volumes are anonymous aggregates that cannot be attributed to a company, so a proxy like this is the closest company-level stand-in; its yearly series must itself be point-in-time.
- An attention series downloaded today is only approximately point-in-time: databases keep indexing and re-attributing older records, and the largest incumbents dominate any volume measure. Read M1 as an upper bound and judge it on the breakdown that excludes the category leaders.
- 41 universe companies have no revenue figure and are ranked last (tied) under M0. Where an actual buyer is among them, M0 places it last on its own deals, so differences versus M0 are overstated; check the revenue coverage of the evaluated buyers before quoting any lift over the size baseline.
- The pipeline snapshot's intervention-level fields (max_phase, last_seen) describe the registry at retrieval time and are not used, because they would leak later information.

## Deals excluded

| Reason | Count |
|---|---|
| area_not_selected | 9 |
| buyer_not_in_universe | 1 |

Buyers outside the universe: JW Pharmaceutical (1)

## Models

- `M0_size`: M0 size baseline (revenue_usd_bn)
- `M1_attention`: M1 attention only (trailing 3-year proxy)
- `M2_pipeline_gap`: M2 pipeline gap (trailing 5-year trials)
- `M3_deal_preference`: M3 deal preference (decayed prior metabolic deals)
- `M4_multi_signal`: M4 multi-signal (mean percentile of M0..M3)
- `M4_no_attention`: M4 without attention (mean percentile of M0, M2, M3)
- `R_random`: R random ordering (analytic expectation)

## Metrics: all evaluated deals (k = 10)

n = 32 deals. Point estimate [95% bootstrap CI].

| Model | Recall@10 | Precision@10 (lower bound) | MRR | Mean rank | Median rank |
|---|---|---|---|---|---|
| M0_size | 0.344 [0.188, 0.500] | 0.034 [0.019, 0.050] | 0.156 [0.100, 0.216] | 25.1 [16.5, 34.3] | 11.0 [8.5, 20.0] |
| M1_attention | 0.688 [0.531, 0.844] | 0.069 [0.053, 0.084] | 0.417 [0.290, 0.562] | 18.2 [9.7, 27.1] | 3.5 [2.0, 10.0] |
| M2_pipeline_gap | 0.273 [0.125, 0.445] | 0.027 [0.013, 0.044] | 0.167 [0.095, 0.249] | 20.0 [13.3, 27.0] | 12.5 [12.5, 16.0] |
| M3_deal_preference | 0.552 [0.395, 0.707] | 0.055 [0.040, 0.071] | 0.322 [0.201, 0.459] | 22.5 [15.2, 30.0] | 8.5 [3.0, 44.8] |
| M4_multi_signal | 0.656 [0.500, 0.812] | 0.066 [0.050, 0.081] | 0.263 [0.184, 0.353] | 17.4 [9.4, 26.4] | 4.5 [3.0, 10.0] |
| M4_no_attention | 0.672 [0.516, 0.828] | 0.067 [0.052, 0.083] | 0.237 [0.158, 0.328] | 17.1 [9.9, 25.5] | 7.0 [4.0, 10.2] |
| R_random | 0.117 | 0.012 | 0.059 | 43.3 | 43.5 |

Lifts (ratio of means; 1.0 = no improvement):

| Model | Recall@10 lift vs random | MRR lift vs random | Recall@10 lift vs M0 | MRR lift vs M0 | MRR difference vs M0 |
|---|---|---|---|---|---|
| M0_size | 2.94 [1.60, 4.29] | 2.65 [1.71, 3.68] | n/a | n/a | n/a |
| M1_attention | 5.89 [4.55, 7.23] | 7.10 [4.92, 9.56] | 2.00 [1.31, 3.71] | 2.68 [1.69, 4.38] | 0.262 [0.129, 0.410] |
| M2_pipeline_gap | 2.34 [1.07, 3.81] | 2.84 [1.62, 4.24] | 0.80 [0.33, 1.82] | 1.07 [0.53, 2.11] | 0.011 [-0.093, 0.120] |
| M3_deal_preference | 4.73 [3.38, 6.06] | 5.47 [3.41, 7.80] | 1.61 [0.93, 3.26] | 2.06 [1.11, 3.69] | 0.166 [0.020, 0.322] |
| M4_multi_signal | 5.62 [4.27, 6.97] | 4.47 [3.12, 6.01] | 1.91 [1.25, 3.50] | 1.69 [1.27, 2.24] | 0.107 [0.046, 0.169] |
| M4_no_attention | 5.75 [4.41, 7.10] | 4.04 [2.68, 5.58] | 1.95 [1.31, 3.50] | 1.52 [1.12, 2.02] | 0.082 [0.021, 0.147] |

## Metrics: excluding Novo Nordisk and Eli Lilly as buyers

n = 18 deals. Point estimate [95% bootstrap CI].

| Model | Recall@10 | Precision@10 (lower bound) | MRR | Mean rank | Median rank |
|---|---|---|---|---|---|
| M0_size | 0.333 [0.111, 0.556] | 0.033 [0.011, 0.056] | 0.092 [0.050, 0.143] | 38.5 [25.2, 51.6] | 54.0 [6.0, 65.5] |
| M1_attention | 0.444 [0.222, 0.667] | 0.044 [0.022, 0.067] | 0.112 [0.059, 0.177] | 31.2 [19.4, 44.1] | 14.5 [10.0, 61.2] |
| M2_pipeline_gap | 0.444 [0.222, 0.667] | 0.044 [0.022, 0.067] | 0.239 [0.115, 0.372] | 24.8 [14.2, 36.4] | 12.5 [2.5, 55.5] |
| M3_deal_preference | 0.302 [0.133, 0.517] | 0.030 [0.013, 0.052] | 0.093 [0.046, 0.156] | 33.8 [24.6, 42.8] | 45.2 [14.0, 47.5] |
| M4_multi_signal | 0.389 [0.167, 0.611] | 0.039 [0.017, 0.061] | 0.118 [0.062, 0.185] | 28.7 [16.6, 42.2] | 14.0 [8.0, 39.0] |
| M4_no_attention | 0.417 [0.222, 0.639] | 0.042 [0.022, 0.064] | 0.123 [0.063, 0.201] | 27.1 [15.8, 39.4] | 14.5 [8.5, 40.0] |
| R_random | 0.117 | 0.012 | 0.059 | 43.2 | 43.0 |

Lifts (ratio of means; 1.0 = no improvement):

| Model | Recall@10 lift vs random | MRR lift vs random | Recall@10 lift vs M0 | MRR lift vs M0 | MRR difference vs M0 |
|---|---|---|---|---|---|
| M0_size | 2.85 [0.95, 4.75] | 1.57 [0.84, 2.42] | n/a | n/a | n/a |
| M1_attention | 3.80 [1.90, 5.70] | 1.91 [1.00, 3.01] | 1.33 [0.62, 3.00] | 1.21 [0.62, 2.08] | 0.020 [-0.041, 0.077] |
| M2_pipeline_gap | 3.80 [1.90, 5.71] | 4.05 [1.95, 6.31] | 1.33 [0.50, 3.67] | 2.58 [1.08, 5.64] | 0.146 [0.010, 0.290] |
| M3_deal_preference | 2.58 [1.14, 4.42] | 1.59 [0.78, 2.66] | 0.91 [0.30, 2.83] | 1.01 [0.42, 2.43] | 0.001 [-0.072, 0.083] |
| M4_multi_signal | 3.32 [1.42, 5.23] | 2.00 [1.06, 3.14] | 1.17 [0.57, 2.67] | 1.27 [0.67, 2.14] | 0.025 [-0.038, 0.083] |
| M4_no_attention | 3.56 [1.89, 5.47] | 2.10 [1.07, 3.41] | 1.25 [0.70, 2.75] | 1.33 [0.72, 2.19] | 0.031 [-0.033, 0.091] |

## Attention ablation (M4 minus M4_no_attention)

- Delta Recall@10: -0.016 [-0.047, 0.000]
- Delta MRR: 0.025 [0.001, 0.052]
- A 95% interval that includes 0 means the data cannot show that attention adds anything.

## Per-deal ranks of the actual buyer

| Date | Buyer | Seller | N | M0_size | M1_attention | M2_pipeline_gap | M3_deal_preference | M4_multi_signal | M4_no_attention |
|---|---|---|---|---|---|---|---|---|---|
| 2023-07-14 | Eli Lilly | Versanis Bio | 86 | 2.0 | 3.0 | 12.5 | 43.5 | 3.0 | 5.0 |
| 2023-08-10 | Novo Nordisk | Inversago Pharma | 86 | 11.0 | 1.0 | 12.5 | 44.0 | 8.5 | 10.0 |
| 2023-08-30 | Novo Nordisk | Embark Biotech | 86 | 11.0 | 1.0 | 12.5 | 1.0 | 2.0 | 2.0 |
| 2023-11-09 | AstraZeneca | Eccogene | 86 | 6.0 | 2.0 | 2.0 | 44.5 | 3.0 | 4.0 |
| 2023-12-04 | Roche | Carmot Therapeutics | 86 | 66.0 | 10.0 | 6.5 | 45.0 | 19.0 | 25.5 |
| 2024-05-07 | HK inno.N | Sciwind Biosciences | 85 | 43.0 | 44.0 | 55.5 | 45.0 | 41.0 | 50.0 |
| 2024-05-16 | Kailera Therapeutics | Jiangsu Hengrui Pharmaceuticals | 85 | 65.0 | 66.5 | 55.5 | 45.5 | 73.0 | 68.5 |
| 2024-11-20 | Eli Lilly | Laekna | 86 | 2.0 | 2.0 | 9.5 | 6.0 | 2.0 | 2.0 |
| 2024-12-18 | Merck & Co | Hansoh Pharma | 85 | 3.0 | 66.5 | 55.5 | 46.0 | 35.0 | 21.0 |
| 2024-12-23 | Corxel Pharmaceuticals | Vincentage Pharma | 86 | 66.0 | 67.5 | 56.5 | 47.0 | 74.5 | 70.0 |
| 2025-01-08 | Verdiva Bio | Sciwind Biosciences | 85 | 65.5 | 71.5 | 60.0 | 47.0 | 78.5 | 71.0 |
| 2025-03-03 | AbbVie | Gubra | 86 | 5.0 | 17.0 | 23.0 | 48.0 | 12.0 | 10.5 |
| 2025-03-12 | Roche | Zealand Pharma | 85 | 65.5 | 10.0 | 2.0 | 9.0 | 11.0 | 11.0 |
| 2025-03-24 | Novo Nordisk | The United Laboratories | 85 | 11.0 | 1.0 | 12.5 | 3.0 | 3.0 | 3.0 |
| 2025-03-28 | Novo Nordisk | Lexicon Pharmaceuticals | 86 | 11.0 | 1.0 | 12.5 | 1.0 | 3.0 | 3.0 |
| 2025-05-14 | Novo Nordisk | Septerna | 86 | 11.0 | 1.0 | 12.5 | 1.0 | 3.0 | 3.0 |
| 2025-06-02 | Regeneron | Hansoh Pharma | 85 | 20.0 | 12.0 | 30.5 | 48.5 | 16.0 | 18.0 |
| 2025-06-03 | Eli Lilly | Camurus | 86 | 2.0 | 2.0 | 12.5 | 3.0 | 1.0 | 1.0 |
| 2025-09-22 | Pfizer | Metsera | 86 | 4.0 | 4.0 | 12.5 | 50.0 | 7.0 | 8.0 |
| 2025-12-09 | Pfizer | Fosun Pharma | 85 | 4.0 | 4.0 | 12.5 | 4.0 | 3.0 | 2.0 |
| 2026-01-06 | Eli Lilly | Nimbus Therapeutics | 86 | 2.0 | 2.0 | 16.0 | 3.0 | 1.0 | 1.0 |
| 2026-01-30 | AstraZeneca | CSPC Pharmaceutical | 85 | 6.0 | 3.0 | 1.5 | 14.0 | 2.0 | 2.0 |
| 2026-05-06 | GSK | SiranBio | 86 | 12.0 | 35.0 | 5.0 | 8.0 | 6.0 | 5.5 |
| 2026-06-01 | Eli Lilly | Camurus | 86 | 2.0 | 2.0 | 16.0 | 3.0 | 2.0 | 2.0 |
| 2026-08-10 | Menarini | Gan & Lee Pharmaceuticals | 85 | 65.5 | 72.0 | 62.5 | 50.0 | 80.0 | 72.5 |
| 2026-08-24 | Roche | Hanmi Pharmaceutical | 85 | 65.0 | 10.0 | 1.5 | 4.0 | 9.0 | 9.0 |
| 2026-09-17 | Novo Nordisk | Orbis Medicines | 86 | 11.0 | 1.0 | 16.0 | 1.0 | 3.0 | 7.0 |
| 2026-09-18 | Novo Nordisk | Kallyope | 86 | 11.0 | 1.0 | 16.0 | 1.0 | 3.0 | 7.0 |
| 2026-09-25 | Novo Nordisk | Nanexa | 86 | 11.0 | 1.0 | 16.0 | 1.0 | 3.0 | 7.0 |
| 2026-09-29 | Novo Nordisk | Jiangsu Hengrui Pharmaceuticals | 85 | 11.0 | 1.0 | 16.0 | 1.0 | 3.0 | 7.0 |
| 2026-10-13 | Roche | Rona Therapeutics | 86 | 66.0 | 10.0 | 1.5 | 2.0 | 9.0 | 9.0 |
| 2026-10-13 | Zealand Pharma | Generate Biomedicines | 86 | 66.0 | 56.0 | 3.0 | 51.0 | 37.0 | 30.0 |

## Constants (fixed before results; do not tune on these deals)

- PIPELINE_WINDOW_YEARS: 5
- ATTENTION_WINDOW_YEARS: 3
- ACTIVITY_SATURATION_TRIALS: 10
- LATE_STAGE_PENALTY: 0.6
- GAP_OFFSET: 0.25
- NO_ENGAGEMENT_SCORE: 0.25
- LATE_STAGE_PHASE: PHASE3
- DEAL_DECAY_YEARS: 3.0
- CI_LEVEL: 0.95
- CATEGORY_LEADERS: ['Novo Nordisk', 'Eli Lilly']
- M3_HISTORY_AREAS: ['obesity', 'diabetes', 'mash', 'other_metabolic']
- constants_policy: fixed before looking at results; must not be tuned on the same deals
