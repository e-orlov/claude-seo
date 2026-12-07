# Factor methods, block S

Code: `scripts/analysis/factors_s.py`. Block S measures structured data as it
exists in the saved markup (rendered HTML, with the raw HTML for the S18
comparison) and in the Screaming Frog structured data export. A node type that
occurs nowhere gives an empty universe; the factor is then not applicable, and
the missing markup is judged only by S01. Change code, this file and the tests
together.

## Settings

| Key | Meaning |
|---|---|
| `page_type_schema_map` | list of `{name, patterns, types}`: URL path patterns and the schema types a page of that type should carry. It is an audit proposal; unconfirmed until the user confirms it |
| `page_type_schema_map_confirmed` | true once the user has confirmed the mapping; lifts the low confidence cap of S01 to medium |
| `intentionally_excluded_path_patterns` | paths left out of the HTML universe |

Extra inputs: `export_sd_all` (validation per URL), `export_sd_microdata` and
`export_sd_rdfa` (may be empty), `html_raw`, `html_rendered` with the fields
`jsonld_nodes`, `faq_items`, `jsonld`, `jsonld_sha256`, `breadcrumb`.

## Methods

| Factor | Measured | Left out or limit |
|---|---|---|
| S01 | share of mapped pages that carry one of the expected types | confidence low until the mapping is confirmed, medium after |
| S02 | pages with validation errors or warnings, JSON-LD syntax errors, FAQ items without name or answer | |
| S03 | FAQPage markup on a page that shows none of the marked questions | only FAQPage exists |
| S04-S10, S13, S17 | not applicable when no node of the type exists; the code raises an error when one appears | whether a page needs the type is S01 |
| S11 | counts visible trails and BreadcrumbList nodes | not determined: no markup to check |
| S12 | FAQ questions and answers that are not visible (answer matched by its first 120 characters) | pages with a visible FAQ and no markup are outside the universe |
| S14, S15, S16 | not applicable: no @id or sameAs, no author or date, no offer properties | the code raises an error when they appear |
| S18 | raw against rendered JSON-LD after decoding HTML entities | the rendered copy escapes ampersands; that is no change by JavaScript |
| S19 | FAQ questions and answers as units, critical share | |
| S20 | several FAQPage nodes, duplicate questions, duplicate @id on one page | |
