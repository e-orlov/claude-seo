# Factor methods, block C

Code: `scripts/analysis/factors_c.py`. Block C measures content quality. Three kinds
of method exist. Change code, this file and the tests together.

## Inputs

| File | Content |
|---|---|
| `export_page_text.ndjson` | `normalized_page_url`, `page_no`, `cluster`, `url_type`, `text`: the main content of each page that a reviewer read, as saved from the rendered HTML (headings as `#`, list items as `- `, table rows as `\|`, image alt text as `[Bild: ...]`) |
| `export_page_review.ndjson` | one row per read page: `unit_id` (URL), `page_no`, `kind` (article, news, press, case, interview, study, guide, project, event, hub, usecase, solution, product, support, legal, other), `volatility` (low, medium, high), `published`, `stale_excerpt`, `overdue` |
| `export_judgments_c<NN>.ndjson` | one row per page and rubric factor: `unit_id`, `excerpt` (verbatim from the page text), `scores` (keys `C<NN>-R1` to `-R4`; value 1, 0.5, 0, null or `"auto"`), `reasons` (one text per dimension below 1) |
| `export_gsc_page_query.ndjson` | mandatory, for C01 and C05: Search Console rows by `page` and `query` of the past 12 months with `clicks`, `impressions`, `position`, from the `gsc` MCP |
| `export_gsc_pages` | impression totals per page, for C29 |

The reviewer reads the page text in full and writes a judgment per applicable
factor. The code rejects an excerpt that does not occur in the page text, a score
below 1 without a reason, a score key that is not the four dimension ids of the
contract, and a judgment for a page outside the universe. The SHA-256 of the
judgments is stored in the evidence (`judgments_sha256`), so a later change of a
judgment changes the evidence.

## Scope

All pages of the critical clusters with status 200 are read, indexable or not. The
result therefore describes these pages and not the whole site; each factor carries
the number of pages read against all HTML pages with status 200 as a limitation.
The scope type is `snapshot`, the confidence cap is medium (stale crawl and reviewer
judgment). The observed value shows the median of the indexable pages next to the
median of all read pages.

## Methods

| Factor | Measured | Left out or limit |
|---|---|---|
| C02, C06, C07, C08, C09, C10, C11, C12, C14, C20, C21 | rubric of four dimensions of 25 points; unit score 0-100; fail below 50, warning 50-79 | the reviewer decides which pages apply; a page without a judgment does not apply |
| C03 | rubric; C03-R4 comes from the breadcrumb of the rendered HTML (visible with a link scores 1, otherwise 0.5) | every read page is in the universe; a page without a judgment lowers the coverage |
| C25 | rubric on pages under `/de/` (configured market) | English pages are translations and are excluded |
| C26 | rubric; C26-R1 comes from the SF readability class (up to FAIRLY_HARD 1, HARD 0.5, VERY_HARD 0) | every read page is in the universe; the Flesch based class is harsh on specialist German |
| C04 | indexable HTML pages: missing, duplicate or several titles, missing or duplicate description, title or description different in raw and rendered HTML | whether the title matches the search intent is not judged |
| C17 | pages typed editorial: no author block, author link or JSON-LD author | a byline in plain text is not detected; the reviewer saw none |
| C18 | not applicable when no page names an author or editor; the code raises an error when an author block exists | |
| C19 | pages of volatility medium or high that state a passed deadline, date or plan (`overdue`) | no Last-Modified value exists in the crawl |
| C29 | like C19, limited to pages with GSC impressions | no query text; SISTRIX prompts are not matched to pages |
| C23 | fact families stated on at least two pages; a family is affected when two pages state different values for it | the families come from the run setting `consistency_fact_families` (below); a set made of observed conflicts plus controls gives no site-wide rate; confidence low; no families configured: not applicable |
| C27 | indexable pages with images: images without an alt attribute | an empty alt is valid; alt meaning is not judged |
| C28 | indexable pages: main content below `min_main_content_words`, identical content hash, SF near-duplicate count above 0 | SF semantic similarity is empty |
| C01, C05 | rubric on the read pages with at least one query of `min_query_impressions` impressions or more; the reviewer reads each page and judges it against its queries | Google omits rare queries; a page without such a query is not in the universe; without the export the run stops |
| C13 | not determined: competitor answers carry no URL | |
| C22 | rubric on one unit, the site: a reviewer reads the imprint, contact, privacy, terms, support, accessibility and complaint pages (`export_site_pages.ndjson`: `normalized_page_url`, `role`, `text`) and writes one judgment (`export_judgments_c22.ndjson`: `unit_id` "site", `scores`, `reasons`, `evidence` with a verbatim excerpt and URL per dimension) | the site is one unit, so fail and warning rates are 0 or 1; without these two files the factor is not determined |
| C24 | not determined: no site-declared brand truth set | |

## Settings

`intentionally_excluded_path_patterns`, `min_main_content_words`, `min_query_impressions` (default 10) and `consistency_fact_families`:
a list of `{id, label, sentence_must_match: [regex], sentence_must_not_match: [regex], values: [{regex, value, lower}]}`.
Every sentence of the page texts is tested; `value` is a template over the match (`{0}` the whole match, `{1}` the first
group). The families are specific to the client and are written during the review, never taken from code.

## Reviewer tooling

`scripts/analysis/review_export.py --judge-dir <dir with b*.py> --inputs <inputs> --reviewed-on <date>` checks the
judgment files (format in its docstring) against `export_page_text.ndjson` and writes the judgments and page review
exports; `--check-only` only checks. Producing `export_page_text.ndjson` (the main content of the rendered HTML per
page) is not yet a script of the skill.
