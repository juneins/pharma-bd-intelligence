# Buyer intent signals: taxonomy, grading and misreadings

How to find, grade and combine public signals that a company wants (or does not want) an
asset like the one being analysed. The grades feed the `strength` field of evidence objects and
the `intent_signal` rating; see `references/schemas.md` sections 2 and 4 for the shapes and
anchors, and `scoring-methodology.md` for how they enter the score.

## Contents
1. Why grading matters
2. Strong, medium and weak signals
3. Where to find each signal
4. Recency decay
5. Corroboration
6. Negative signals
7. Common misreadings
8. Enterprise intent data and first-party website data
9. Search interest never identifies a buyer

## 1. Why grading matters

Intent is the dimension most open to wishful thinking. A BD team wants every conference talk to
mean "they are looking". Grading forces the question: did the company say or do something that
commits it, or did we notice activity that has many explanations? Only the first kind should move
a ranking much. That is why the rubric caps weak-only evidence at an `intent_signal` of 2.

## 2. Strong, medium and weak signals

**Strong:** the company has publicly stated, in its own voice, that it is seeking external
obesity/metabolic assets, or has disclosed partnering intent for this area.
- CEO or head of R&D on an earnings call: "we are actively looking to in-license obesity assets".
- Investor-day slide listing obesity as a BD priority with "external innovation" or similar.
- Partnering page wish list naming obesity, incretins, muscle preservation or oral metabolic
  agents.
- A JPM presentation stating the company will add obesity assets through deals.

**Medium:** an event that creates or reveals a need, without a stated plan to fill it externally.
- A pipeline failure or removal leaving a gap (programme absent from this quarter's pipeline
  chart; trial terminated on ClinicalTrials.gov for business or efficacy reasons).
- A new strategic investment in the area (a new metabolic research unit, a site acquisition for
  peptide manufacturing).
- An announced entry into the category (a first obesity deal, which shows appetite but also
  fills some of the gap; see misreadings).
- Management interviews describing obesity as an area of interest without committing to deals.

**Weak:** activity consistent with interest but with other explanations.
- Job postings for obesity roles.
- Publications, posters and conference talks by company scientists.
- Media speculation, analyst questions the company did not answer, search or social attention.
- Patent filings in a class, unless they show a sustained shift (then consider medium).

## 3. Where to find each signal

| Source | Typical grade | How to search |
|---|---|---|
| Earnings-call remarks | Strong or medium | Company webcast page or transcript; search the transcript for "obesity", "in-licens", "external", "BD" |
| Investor-day slides | Strong or medium | IR events page; look for BD priority slides and pipeline charts |
| JPM Healthcare Conference presentations | Strong or medium | IR events page in January; slides often posted |
| Management interviews | Medium (strong if explicit) | Tier-1 media; quote the company official, not the journalist's interpretation |
| Partnering page wish lists | Strong | Company site: "partnering", "business development", "external innovation" pages |
| Pipeline removals in quarterly reports | Medium | Compare pipeline charts across two or more quarters; note dates |
| Trial terminations on ClinicalTrials.gov | Medium | `filter.overallStatus=TERMINATED|WITHDRAWN` with the company as lead sponsor; read `whyStopped` |
| Patent filing shifts | Weak (medium if sustained) | Google Patents/Patentscope by assignee and class; remember the 18-month lag |
| Job postings | Weak | Company career sites only, never third-party scraped boards or personal profiles |
| Conference abstracts | Weak | ADA, EASD, ObesityWeek, ECO abstract books |

Record each signal in `recent_signals` with its date, the grade and the URL returned in this
run. Attach the evidence object to `intent_signal.evidence` with `strength` set.

## 4. Recency decay

Intent changes with leadership, results and deals. A two-year-old statement may have been
overtaken by an acquisition that filled the slot. The rubric builds this in: a strong signal
within 12 months anchors a 5, one 12-24 months old anchors a 4, and the evidence-confidence
calculation discounts older sources through `recency_factor` in `config/scoring.json`.

Before relying on an older strong signal, look for what happened since: did the company sign a
deal soon after (the need may be filled), change CEO, or restate priorities?

## 5. Corroboration

Look for two independent sources before treating a signal as established. Independent means
different origins: an earnings-call remark plus an investor-day slide counts; three news stories
repeating the same interview count as one. Procedure:

1. Find the primary source (the company's own words) whenever a news story reports intent.
2. Find a second, separate indication (a slide, a filing, a deal, a pipeline change).
3. If only one source exists, keep the grade but say so in the rationale ("single source").

Two medium signals within 12 months anchor an `intent_signal` of 4 under the rubric, so make sure
they are genuinely independent and not the same event reported twice.

## 6. Negative signals

Record these in `negative_factors` with a severity (1 minor, 2 material, 3 likely blocker) and,
where they amount to a public statement against obesity deals, in `intent_signal` (score 0).
- **Stated exit or deprioritisation** of obesity/metabolic (severity 3 if recent and explicit).
- **Competing in-house readout** in the same mechanism or format within the next year: buyers
  usually wait for their own data (severity 2).
- **Just-signed competing deal** filling the same slot within roughly the last 12 months
  (severity 2, sometimes 3).
- **Restructuring, cost cuts or a CEO transition** that freezes BD (severity 1-2).
- **Antitrust exposure** for a category leader buying a direct competitor (severity 1-2).
- **Cash constraints** relative to the likely upfront (also reflected in `financial_capacity`).

## 7. Common misreadings

- **"They do lots of obesity deals, so they will do one more."** Not automatically. Each deal
  fills a slot. A company that has just licensed two oral incretins is less, not more, likely to
  want a third. Ask what slot the asset would fill that is still open.
- **Out-licensors are not buyers.** Chinese and Korean biotechs that license obesity assets out
  are sellers in this market. They may be competitors, comparables or occasionally co-development
  partners, but their deal count does not make them buyers.
- **A hiring burst is weak evidence.** Hiring can support an in-house programme, a launch or
  backfill. Never let it lift `intent_signal` above 2 on its own.
- **Conference presence is not intent.** Most large companies present at ADA and ObesityWeek.
- **Analyst questions are not company statements.** Only the company's answer counts.
- **Size is not intent.** A large company with a saturated obesity pipeline may be the least
  likely buyer of another incretin.
- **Old statements can be stale.** Check for subsequent deals or strategy changes.

## 8. Enterprise intent data and first-party website data

Optional, only when connected and lawful:

- **Bombora, 6sense** infer account-level research activity from B2B content consumption.
  They can suggest that people at a company are reading about a topic. Treat this as a weak
  signal at most, describe it as vendor-modelled, and respect the vendor's licence terms and
  the data-protection basis the vendor relies on. Never present it as a company's stated intent.
- **The user's own website analytics** (for example visits to an asset or partnering page from
  a company's network) can be used only if the site's privacy notice covers it, the user has a
  lawful basis (consent where required, e.g. under GDPR/ePrivacy, PIPL or state privacy laws),
  and the data are used at organisation level, not to identify individuals. Treat organisation
  matches from IP data as weak and error-prone (VPNs, shared networks, ISPs).

If either source is absent, say "not connected" and do not infer what it would have shown.

## 9. Search interest never identifies a buyer

Anonymous aggregate search data (Google Trends, 百度指数, keyword volumes) describe what the
public, clinicians or the market are paying attention to. They contain no information about
which company is searching. Use them only in the market-demand module; they never support a
buyer's `intent_signal`, `need_tags` or `why_buy`.
