# Factor methods, block O

Code: `scripts/analysis/factors_o.py`. Block O describes external signals: Ahrefs
links and SISTRIX cited sources. Where the scoring policy asks for a comparison
or a normative grade and no comparable baseline exists, the factor stores the
inventory and leaves that metric out. The factor is then `partially_measured` and
the scorer cannot assign a band. Change code, this file and the tests together.

## Settings

| Key | Meaning |
|---|---|
| `baseline_date` | date of the comparable Ahrefs statistics (90 days before the plan) |
| `risky_anchor_terms` | terms that mark an anchor as paid or manipulative (O05) |
| `brand_anchor_terms`, `generic_anchors` | anchor classes brand and generic |
| `market_languages`, `market_tlds` | O11 market match |
| `competitor_domains`, `affiliated_domains` | O12, O14; affiliated domains count as owned |
| `own_domains`, `internal_hosts` | owned sources and the target join |

Extra inputs: `export_ah_*` tables, `export_ahrefs_stats` (built from the saved
Ahrefs statistics reads) and `export_link_attributes` (the Screaming Frog outlink
export aggregated by link type, target host, follow flag, rel and origin).

## Methods

| Factor | Measured | Left out or limit |
|---|---|---|
| O01 | change of live backlinks since the baseline date | change left out when no baseline |
| O02 | change of live referring domains; monthly history in the evidence | same |
| O03 | rating buckets of referring domains | no grade without approved baseline |
| O04 | follow, nofollow, rel values and origin of all crawled outlinks | no grade |
| O05 | anchor classes; affected = risky anchor of a non-empty anchor | one backlink per referring domain; the term list is an audit decision |
| O06 | broken backlink records joined to the current crawl status; affected = target still 4xx, 5xx or no response | records whose target is not in the crawl are not analysed |
| O07 | critical-cluster pages with at least one collected backlink | lower bound, confidence low |
| O08 | largest referring domain share of the links of collected live domains | not the Ahrefs total |
| O09 | link types, attributes, TLDs, Ahrefs spam flags | no grade |
| O10 | new and lost domains and links since the baseline date | no earlier window, change left out |
| O11 | share of classifiable links from the market language or TLD | topic not assessed |
| O12, O17 | not determined | SISTRIX documents no join between sources and prompts; competitor link data not collected |
| O13 | cited hosts, domains and pages | no grade |
| O14 | owned, competitor and independent share of cited source records | classification by configured domains |

Target join: https, the `www` host, no fragment and no trailing slash
(normalized exact).
