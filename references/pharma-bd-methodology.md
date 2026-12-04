# Pharma BD methodology: from asset to outreach plan

How an experienced business-development analyst works a "who would buy this asset?" question
end to end. Use it to structure the run and to judge whether a conclusion would survive a
sceptical BD head. Data shapes are in `references/schemas.md`; sources in `data-sources.md`;
scoring in `scoring-methodology.md`.

## Contents
1. Define the asset and its public description
2. Build the candidate universe (without sorting by size)
3. Deal structures and who favours which
4. Reading deal economics
5. Writing "why buy" and "why not"
6. Building the outreach strategy
7. Contact discovery

## 1. Define the asset and its public description

Start from `asset_profile.yaml`. Separate three things clearly:

- **Known facts** the user has stated (stage, modality, territories available).
- **Hypotheses** the user believes but has not shown with data (e.g. "better tolerability").
  These go in `differentiation_hypotheses` with `status: hypothesis` and are never written in a
  report as established advantages.
- **Unknowns.** If mechanism, stage or data are Unknown, the analysis must stay
  mechanism-agnostic: rank buyers on strategy, gap, history, intent and capacity, and show
  scenario scores for each plausible differentiation rather than picking one.

Then fix the **public description**: the only phrase that may appear in external searches (for
example "next-generation obesity drug"). Every query you run is about public topics (companies,
deals, mechanism classes), never about the confidential asset. If the user wants to test a
specific mechanism, search that mechanism class as a public topic, not "our asset".

Ask yourself what a buyer's first three questions would be (what is it, what data exist, what
rights are available) and record the honest answer to each, even if it is "not yet disclosed".
That list later becomes the data package and the obstacles section.

## 2. Build the candidate universe

The universe is everyone who could plausibly transact, before any ranking. Build it by
archetype, not by revenue. Sorting by size up front quietly encodes the false assumption that
big companies are the best buyers; in obesity the largest players are often the least likely to
need another asset.

| Archetype | Why they might transact | Typical evidence |
|---|---|---|
| Category leaders | Lifecycle defence, next-generation or combination partner, convenience formats | Pipeline already deep; bolt-on only |
| Large companies not yet in the category | Need entry; can fund Phase 3 and launch | Stated intent, recent first obesity deal |
| Companies with a gap after a failure | Must replace a discontinued programme | Terminated trials, pipeline removals |
| Commercial capability without an asset | Primary-care/diabetes salesforce or payer relationships | Diabetes franchise, no obesity pipeline |
| Regional licensees | Want rights in China, Japan, Korea, India, LatAm, MENA | Prior regional in-licensing, local trials |
| Venture-backed newcos formed to in-license | Investor syndicates buying China-originated assets ex-China | Newco financings with an in-licensed lead |
| Generics/biosimilar players | Low-cost incretin supply, generic semaglutide entry, or a differentiated brand to pair | Generic filings, manufacturing scale |
| Royalty and financing buyers | Buy royalty streams or fund trials for a share of returns | Royalty-financing deal history |
| Consumer/telehealth channels | Cash-pay channel access; sometimes partners rather than licensees | Compounding/telehealth activity, branded partnerships |

Procedure:
1. Start from `universe.json`. For each archetype, check it has at least a few members; if an
   archetype is empty, search for candidates ("obesity in-licensing deal 2026", "减重 授权 引进")
   and add them with sources.
2. Remove companies only for evidence-based reasons (stated exit, acquired, insolvent) and keep a
   note of who was removed and why.
3. Assign tier A (full profile) or B (light) by expected relevance, not by size. A small regional
   licensee with three metabolic deals deserves tier A.

## 3. Deal structures and who favours which

| Structure | What changes hands | Who tends to favour it |
|---|---|---|
| Global licence | Worldwide rights for upfront, milestones, royalties | Large pharma entering or extending; seller wants a full exit from development risk |
| Ex-region licence (e.g. ex-China) | Rights outside the originator's home market | Western pharma and newcos licensing from Chinese originators |
| Regional licence | Rights in one territory | Regional pharma (China, Japan, Korea, India, LatAm, MENA) |
| Co-development / co-commercialisation | Shared costs and profits or territories | Mid-size companies that want participation; sellers who want to keep upside |
| Option deal | Paid option to license after a data readout | Buyers unsure of mechanism or data; useful for preclinical/Phase 1 assets |
| Newco spin-out | Asset placed in a new company funded by investors, seller holds equity | VC syndicates; sellers wanting capital without a big-pharma partner |
| Acquisition | Whole company or asset purchase | Buyers who want control and full economics; usually after Phase 2 data |
| Royalty financing | Cash now for a share of future royalties or revenue | Royalty funds; sellers who already have a licensee |

Match structure to stage: preclinical and early Phase 1 assets most often go as options,
regional licences or newcos; positive Phase 2 data opens global licences and acquisitions.
Write `suggested_deal_structure` per buyer, because the same asset may suit a regional licence
with one buyer and an option deal with another.

## 4. Reading deal economics

Keep each component separate (see the deal record in `schemas.md`):

- **Upfront:** cash at signing. The best single measure of conviction.
- **Equity:** stock purchased, often at a premium; part cash, part financing. Do not add it to
  upfront.
- **Near-term payments:** amounts tied to events within roughly a year (IND, first dosing,
  technology transfer). Treat as likely but not certain.
- **Development, regulatory and sales milestones:** contingent. Many are never paid.
- **Total potential ("biobucks"):** the sum of everything that could ever be paid. Headline
  numbers are mostly this.
- **Royalties:** usually tiered percentages of net sales; often disclosed only as a range
  ("high single to low double digits").

Why headline totals mislead: a "USD 2bn deal" with USD 50m upfront is mostly an option on
success. Sales milestones need blockbuster revenue to trigger; development milestones depend on
probability of success, which for a Phase 1 asset is a minority outcome in every published
industry estimate (look up a current source such as the latest BIO/Informa clinical success
study before quoting a number). Compare deals on upfront
plus near-term, and on upfront as a share of the total.

Stage-appropriate comparables: compare a preclinical asset with preclinical deals, a China-origin
ex-China licence with similar licences, a regional licence with regional licences. Note the
deal date: the 2023-2025 obesity licensing wave priced assets differently from earlier years.
Never present a comparable's total as the expected value of the user's asset.

## 5. Writing "why buy" and "why not"

Each `why_buy` reason should point to evidence a BD head would accept: a stated priority, a
specific gap, a precedent deal, a signal. "Large company with lots of cash" is not a reason; it
is at most `financial_capacity`.

Each profile needs honest `why_not` reasons. Common ones in obesity:
- a competing in-house asset in the same mechanism or format, especially with near-term data;
- a just-signed deal that fills the same slot (buyers rarely sign two similar assets in a year);
- a stated exit or deprioritisation;
- antitrust exposure for category leaders acquiring a competitor;
- cash constraints or a restructuring;
- a preference for later-stage data than the asset has.

Write them as you would for an internal investment committee: specific, sourced, and with
severity in `negative_factors`. A profile with only positives is a sales pitch, not analysis.

## 6. Building the outreach strategy

For each top-ranked buyer, write five elements:

1. **Entry point.** Usually the company's search-and-evaluation or partnering function via its
   official channel; for regional pharma, the BD or licensing department; for newco investors,
   the fund's partnering page. Conferences (BIO, JPM week, BIO-Europe, ADA, ObesityWeek, EASD,
   ChinaBio) are where first meetings happen; note which ones the buyer attends.
2. **Value proposition per buyer.** Link the asset (in its public description) to the buyer's
   stated need. For a company that has said it wants oral options, lead with dosing convenience
   if, and only if, the asset has it.
3. **Data package by stage.** Non-confidential deck first; under CDA: preclinical
   pharmacology, PK, tox, CMC and COGS estimates, IP position; Phase 1 adds safety,
   PK/PD, dose-response, early weight change; Phase 2 adds placebo-controlled efficacy, GI
   tolerability by titration scheme, discontinuation rates, body composition if measured.
4. **Likely obstacles.** The buyer's in-house competitor, its recent deal, its stage
   preferences, territory conflicts, and what data would overcome each.
5. **Sequencing and competitive tension.** Approach several qualified buyers in parallel so
   timelines align, and share the same non-confidential package with each. Creating tension is
   legitimate; misrepresenting it is not. Never claim other bidders, term sheets or data that do
   not exist, and never imply a buyer's interest to another.

## 7. Contact discovery

Use only channels a company publishes for this purpose: a partnering or business-development
page, a published BD mailbox, a partnering portal, or a named head of BD on the company's own
leadership page. Do not guess email formats, scrape personal profiles or use data brokers. If
nothing is published, set `contact_channel` to `null` and suggest the conference-partnering route
or the investor-relations contact as a neutral first step.
