<!--
Section skeleton filled by scripts/generate_report.py using plain str.replace (no template engine).
Placeholders:
  {{title}}, {{asof_line}}, {{asof}}      report title and as-of date
  {{h_<key>}}                             localized heading (zh or en dictionary inside the script)
  {{sec_<key>}}                           rendered section body (Markdown)
Keys, in report order: exec, map, short, long, strat, radar, market, deals, backtest, method, sources.
The six deliverables are exec (Executive Summary), map (BD Mapping), short (Buyer Shortlist),
long (Buyer Longlist), strat (Actionable BD Strategy), radar (Opportunity Radar); the rest are supporting sections.
The HTML report is built from the same section data with its own layout and does not use this file.
This comment block is removed from the output.
-->
# {{title}}

{{asof_line}}

## 1. {{h_exec}}

{{sec_exec}}

## 2. {{h_map}}

{{sec_map}}

## 3. {{h_short}}

{{sec_short}}

## 4. {{h_long}}

{{sec_long}}

## 5. {{h_strat}}

{{sec_strat}}

## 6. {{h_radar}}

{{sec_radar}}

## 7. {{h_market}}

{{sec_market}}

## 8. {{h_deals}}

{{sec_deals}}

## 9. {{h_backtest}}

{{sec_backtest}}

## 10. {{h_method}}

{{sec_method}}

## 11. {{h_sources}}

{{sec_sources}}
