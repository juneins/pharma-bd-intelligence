# Obesity and metabolic market framework

A domain framework for judging obesity/metabolic assets and the buyers around them. It is
written to stay useful as facts change. **This field moves monthly**: approvals, readouts,
prices, patent rulings and deals change the picture several times a year. Treat every specific
fact here as a pointer to verify by search, and cite what you find in this run, not this file.

## Contents
1. How to use this framework
2. Mechanism classes and modalities
3. The eight differentiation axes (`need_tags`) and stage-appropriate evidence
4. Tirzepatide as the benchmark
5. The demand side
6. Keyword taxonomy by intent segment
7. What search data can and cannot show

## 1. How to use this framework

- Use it to know *what to look for* and *what a buyer would ask*, not as a source of facts.
- For an undisclosed asset, do not assign it a mechanism. Describe the competitive landscape by
  class and let the scenario scores show how fit changes under each differentiation hypothesis.
- Never state or imply that the asset beats the benchmark. The asset profile records
  differentiation as hypotheses; reports keep that word.

## 2. Mechanism classes and modalities

Verify the current lead assets and phases in each class by search before writing them into
`competitive_landscape`.

- **Incretin mono-agonists (GLP-1R).** Semaglutide and liraglutide are the established
  injectables. The class sets the expectations for efficacy, GI side effects and titration.
- **Dual agonists.** GLP-1R/GIPR (tirzepatide is the reference), GLP-1R/glucagon receptor
  (several programmes; glucagon agonism adds energy expenditure and liver-fat effects with
  heart-rate and glycaemic trade-offs). Some programmes antagonise GIPR instead of agonising it.
- **Triple agonists.** GLP-1R/GIPR/glucagon receptor; aim at larger weight loss and liver
  benefit, with tolerability and safety still being characterised.
- **Amylin analogues and DACRAs** (dual amylin and calcitonin receptor agonists), alone or
  combined with GLP-1 agonism; positioned on tolerability and quality of weight loss.
- **Oral small-molecule GLP-1R agonists.** Non-peptide molecules; manufacturing scale and COGS
  advantages, no fasting requirement in most designs; efficacy and liver-safety signals vary.
- **Oral peptides.** Peptides with absorption enhancers (oral semaglutide is the reference);
  higher drug load and dosing conditions.
- **Muscle-preserving agents.** Activin/myostatin pathway (ActRII antibodies, anti-myostatin,
  anti-activin A, GDF-8/11 approaches) and others, mostly as add-ons to incretins to shift the
  composition of weight lost.
- **Long-acting formulations.** Monthly injectables, depots and implants; aimed at adherence and
  maintenance.
- **siRNA and gene-silencing approaches.** Targets from human genetics, dosed rarely; mostly
  early stage.
- **Combination strategies.** Fixed-dose or co-administered combinations (incretin plus amylin,
  plus muscle agent, plus other mechanisms) and sequential induction-then-maintenance regimens.

## 3. The eight differentiation axes

These are the `need_tags` in `config/scoring.json`. Tag a buyer only when it has said publicly,
or shown by a deal, that it wants the attribute. For each axis: what the unmet need is, what a
buyer would want to see at each stage, and common pitfalls.

| Tag | Preclinical | Phase 1 | Phase 2 | Phase 3 |
|---|---|---|---|---|
| `efficacy` | Weight loss in DIO rodents and ideally NHP vs an active comparator in the same study | Dose-dependent weight change in MAD cohorts | Placebo-adjusted % weight loss at a fixed timepoint, dose-response | Primary endpoint vs placebo; head-to-head if claiming superiority |
| `gi_tolerability` | Emesis/food-aversion models (limited predictive value) | Nausea/vomiting incidence by dose and titration | GI AE rates and discontinuations by titration scheme | Discontinuation due to AEs vs comparators |
| `muscle_preservation` | Lean mass by imaging in animal models | Biomarkers only | Body composition by DXA or MRI; function if possible | Physical function endpoints, lean-to-fat ratio |
| `weight_maintenance` | Rebound after withdrawal in animals | Rarely addressed | Maintenance or withdrawal arms | Long-term maintenance designs, less frequent dosing |
| `oral_or_convenient_dosing` | Oral bioavailability, half-life | PK supporting the intended frequency, food effect | Efficacy at the convenient regimen | Real-world adherence claims |
| `low_cogs` | Synthesis route, scale, yield | CMC plan | Cost per patient-year estimate | Commercial-scale supply |
| `cv_metabolic_benefit` | Lipids, liver fat, BP in models | Biomarkers | HbA1c, liver fat, BP, lipids | Outcome trials (MACE, HF, CKD, MASH) |
| `adherence` | Dosing interval potential | PK | Persistence in trial, patient-reported outcomes | Real-world persistence |

Pitfalls a buyer's diligence team will catch:
- **Cross-trial comparison.** Different populations (with or without diabetes, baseline BMI),
  durations, estimands (treatment-regimen vs efficacy estimand) and titration make side-by-side
  numbers unreliable. Say "in separate trials" and name the differences.
- **DXA lean-mass interpretation.** DXA lean mass includes water and organs, not only skeletal
  muscle. The proportion of weight lost as lean mass also depends on how much weight was lost.
  Function and strength data matter more than a ratio.
- **Titration confounding GI tolerability.** Slower titration lowers GI events; a "better
  tolerated" claim from a trial with gentler titration may be a design effect.
- **Short duration.** Weight loss at 12 to 16 weeks has not plateaued; extrapolation is weak.
- **Phase 1 in small cohorts** gives safety and PK, not efficacy rank.

## 4. Tirzepatide as the benchmark

Tirzepatide (Eli Lilly, GLP-1R/GIPR dual agonist, weekly injection) is the usual benchmark for
efficacy at the time of writing. Look up and cite current figures from primary sources: the
SURMOUNT trial publications and the current US label. As a reference point to verify, the
SURMOUNT-1 72-week results for the highest dose were reported around 20% mean weight
reduction, and SURMOUNT-5 compared tirzepatide head-to-head with semaglutide.

How to state a comparison without overclaiming:
- "Benchmarked against tirzepatide" means the asset is positioned relative to it; it is not a
  claim of superiority.
- With no head-to-head data, write "data to date do not allow a direct comparison".
- With separate-trial data, give both numbers with population, duration, estimand and dose,
  and say they come from separate trials.
- A buyer's bar is usually "competitive efficacy plus a clear advantage on one axis"
  (tolerability, muscle, convenience, maintenance, cost), not "beats tirzepatide on everything".

## 5. The demand side

- **Patients.** Demand is large and cash-paying behaviour is common where coverage is weak.
  Persistence is the weak point: many patients stop within a year because of side effects, cost,
  supply or reaching a goal. Look for current real-world persistence studies before citing rates.
- **Clinicians.** Care about efficacy, tolerability, muscle loss in older patients, maintenance
  after stopping, and cardiometabolic outcomes.
- **Payers.** Coverage for obesity (as distinct from diabetes) varies by country and plan;
  outcome data (CV, renal) and price drive it. Check current policy, e.g. US Medicare rules on
  anti-obesity medications and any national pricing agreements, by search.
- **Pricing and cash channels.** Manufacturer direct-to-consumer cash programmes, telehealth
  platforms and compounding (where legally permitted) have changed price points; verify current
  list and cash prices before writing them.
- **Generic semaglutide.** Compound patent expiry is earlier in several markets (for example
  China, India, Canada, Brazil were widely reported as around 2026) than in the US and EU (early
  2030s). Treat every date as unverified until you find a current source, since litigation,
  patent lapses and regulatory approvals shift them. Generic entry lowers the price floor and
  raises the bar for a new asset's `low_cogs` and differentiation case in those markets.

## 6. Keyword taxonomy by intent segment

Build `keyword_taxonomy` in `market.json` with terms in English and Chinese. Use public topics
only; never the asset's internal name. Examples to adapt:

- **Patients:** "weight loss injection", "GLP-1 side effects", "Zepbound cost", "weight loss pill";
  减肥针, 司美格鲁肽 价格, 替尔泊肽, 减重药 副作用, 口服减肥药.
- **Clinicians:** "obesity pharmacotherapy guideline", "muscle loss GLP-1", "GLP-1 discontinuation
  weight regain"; 肥胖症 诊疗指南, 减重 肌肉流失, 停药 体重反弹.
- **Pharma R&D:** "amylin agonist obesity", "oral GLP-1 small molecule", "triple agonist Phase 2",
  "activin receptor obesity"; 多靶点 激动剂, 口服 小分子 GLP-1, 胰淀素.
- **Deal market:** "obesity licensing deal", "GLP-1 in-licensing", "ex-China obesity licence";
  减重 授权 交易, GLP-1 license-out, 首付款 减重.
- **Investors:** "obesity market forecast", "GLP-1 market share", "obesity biotech financing";
  减重药 市场规模, GLP-1 融资.

Keep the taxonomy for the market module and for monitoring. It describes attention, not buyers.

## 7. What search data can and cannot show

Can show: relative interest over time and by region; which attributes (cost, side effects,
muscle, pills) patients and clinicians ask about; whether a topic is rising in R&D literature
(PubMed counts) or in deal coverage.

Cannot show: who is searching. Anonymous aggregate interest never identifies a buyer company,
cannot confirm a company's intent and must never raise an `intent_signal` rating. It also cannot
show absolute volume (Google Trends is relative) or prescription demand (use prescription or
sales data for that). Record these limits in `market.json` `limits`.
