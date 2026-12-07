# Factor methods, block T

Code: `scripts/analysis/factors_t.py`. The factor catalog fixes names, universes
and metrics. This file states what counts as affected, where the catalog leaves
that open. Change the code, this file and the tests together; a changed method or
setting changes the method fingerprint.

## Shared definitions

- **Expected-indexable URL:** an HTML URL of the crawl whose path matches none of
  `intentionally_excluded_path_patterns`, in any status.
- **Status 200 universe:** the expected-indexable URLs answering 200.
- A canonical that points to another URL or host is **not** an intentional
  exclusion.
- **Critical cluster:** a confirmed cluster with criticality `critical`.
- A waived stale crawl caps confidence at `medium`.

## Run settings

A JSON file per client run, never in the repository:

| Key | Meaning | Usual value |
|---|---|---|
| `intentionally_excluded_path_patterns` | regular expressions on the URL path | internal search, technical addresses |
| `retrieval_agent_categories` | agent categories counted in T04; training agents are left out | `AI Search`, `AI User`, `Autonomous Agent` |
| `indexed_verdicts` | URL Inspection verdicts that mean indexed | `URL is on Google` |
| `max_crawl_depth` | T12 | 3 |
| `min_main_content_words` | T15 | 50 |
| `min_raw_text_share` | T16 | 0.9 |
| `lighthouse_red_below`, `lighthouse_green_from` | T21 and T25, Lighthouse score classes | 50, 90 |
| `internal_hosts`, `include_subdomains` | T01 scope and the redirecting hosts of T11 | audit domain with and without `www` |
| `intentional_temporary_redirect_extensions` | file redirects T11 accepts as wanted | per client decision |
| `min_unique_inlinks` | T13 | 3 |
| `approved_url_parameters` | T24 | pagination |
| `site_changes_daily` | optional, T22 applicability | false |

Crawl exports for T01, T03, T08, T11, T14 and T18 lie in `<run>/raw/sf/t/`:
`sitemap_in`, `sitemap_orphans` (sitemap filters), `gsc_orphans` (Search Console
filter), `javascript` (JavaScript tab), `all_redirects` (redirect report),
`js_blocked` and `robots_blocked_inlinks` (bulk exports; no file when empty).

## Implemented factors

| Factor | Universe analysed | Affected when |
|---|---|---|
| T01 | crawl, sitemap and Search Console URL lists | scope error: HTML host outside the internal hosts; gap: listed URL missing in the crawl (confidence low, the lists share the crawl) |
| T02 | expected-indexable URLs | status 4xx, 5xx or no response; 3xx is only counted in the observation |
| T03 | expected-indexable URLs | blocked for the crawler, or URL Inspection says crawling is not allowed; the robots.txt file itself is not assessed |
| T04 | agents of the retrieval categories | blocked by robots.txt, or the test did not return 2xx |
| T05 | status 200 universe | `noindex`, `none`, `nosnippet` or `max-snippet:0`; `noindex` together with a foreign canonical; meta robots differs between raw and rendered |
| T06 | status 200 universe | the crawler reports the URL as not indexable; the reported reason is kept |
| T08 | indexable self-canonical URLs | missing in the XML sitemap |
| T09 | status 200 universe | canonical missing, pointing elsewhere, to an internal target that is not 200 or not indexable, or differing between raw and rendered |
| T10 | URLs with a stored inspection | verdict is not an indexed verdict, or Google selected another canonical |
| T11 | redirecting URLs on the internal hosts | loop, chain, final status not 200; temporary or internally linked, except the intentional temporary file redirects |
| T12 | URLs with a crawl depth | depth above `max_crawl_depth` |
| T13 | indexable URLs | fewer unique inlinks than `min_unique_inlinks` |
| T14 | status 200 universe | in the sitemap or Search Console orphan filter, or no unique inlink although listed or inspected |
| T15 | URLs with rendered HTML | main content below the word minimum, no title, or no H1 inside the main content |
| T16 | URLs with comparable raw and rendered HTML | share of rendered words already in raw below the minimum, or H1/headings appear only after rendering |
| T17 | same as T16 | title, H1, canonical, meta robots, structured data types, content link count, meta description or hreflang differ |
| T18 | none while the browser console log was not stored | not determined without the console log |
| T19 | pages with hreflang | invalid or duplicate code, foreign or missing canonical, alternate not 200, missing return link |
| T20 | URLs with mobile and desktop lab runs | not determined without desktop runs |
| T21 | URLs with a mobile Lighthouse run | score below `lighthouse_green_from`; below `lighthouse_red_below` counts as red |
| T22 | large or daily changing sites only (policy rule) | otherwise not applicable |
| T23 | indexable URLs of the status 200 universe | exact duplicate of content hash, title, meta description or H1 with another indexable URL |
| T24 | status 200 universe, rubric of the scoring policy | score below 75; below 40 counts as fail |
| T25 | URLs with a mobile accessibility score | score below 90; below 50 counts as red |

T18, T20 and T22 raise an error instead of guessing if their data or
applicability appears and no measuring method exists yet.
