# MCP probe protocol

## Principle

Tool discovery is not evidence of access. Make a harmless live read, save the
actual response, and bind every source PASS to assertions against that saved
response. Never place OAuth tokens, API keys, authorization headers, cookies or
other credentials in the request capture.

The runtime stores exact callable names and response-shape fingerprints per
run. It does not assume that an MCP wrapper will preserve names or schemas
across versions.

## Screaming Frog

Use the live server's advertised schemas. The official server currently
documents operations such as `sf_list_crawls`, but exact availability and
arguments must be discovered at run time.

Perform bounded reads that prove:

1. matching completed crawl, crawl ID, host, timestamp and HTML URL count;
2. native Internal/HTML fields (`SF`);
3. stored original response HTML (`RAW`);
4. stored rendered DOM for the same URL (`REN`);
5. Lighthouse/PageSpeed lab fields and device context (`PSI`);
6. Search Analytics data and date range (`GSC-SA`; also needs the page and query export below);
7. URL Inspection fields or successful bounded inspection read (`GSC-UI`).

Discover export filters and fields before requesting them; preserve their exact
returned names. A normal source body is not rendered HTML. A rendered DOM is
not original HTML. Use the same confirmed HTML URL for the RAW/REN bounded
probe. A crawl row proves crawler state, not an AI-bot visit.

Official reference:
[Screaming Frog MCP server and tools](https://www.screamingfrog.co.uk/seo-spider/user-guide/configuration/#mcp-server).

## SISTRIX

Use OAuth-managed SISTRIX MCP authentication. Run, in order:

1. minimal `ai.check.overview` for the configured brand/domain/country (it
   proves `SX-O` and, through its model breakdown, `SX-M`);
2. bounded schema reads for `ai.check.competitors`, `ai.check.prompts`,
   `ai.check.prompts.count` and `ai.check.sources`;
3. `estimate_sistrix_cost.py` before full pagination.

Map these endpoint semantics to source codes exactly:

| Source | Endpoint |
|---|---|
| `SX-M` | `ai.check.overview` (model breakdown) |
| `SX-O` | `ai.check.overview` |
| `SX-C` | `ai.check.competitors` |
| `SX-P` | `ai.check.prompts` |
| `SX-PC` | `ai.check.prompts.count` |
| `SX-S` | `ai.check.sources` |

The connector offers no `ai.models` call. The selected model set must be
contained in the live model breakdown of the overview, proven by `scope_model`
assertions on the response; `ai_mode` there is the config code `aimode`. For
`all_available`, store the returned model codes. The breakdown lists only models
with results for the audited scope. In `geo_sistrix_models`, `llm_label` is the
model code and `tracking_model` is false.

SISTRIX is read through MCP only; there is no direct-API path. SISTRIX documents
that MCP calls consume zero API credits. Still record the planned number of MCP
calls and preserve unknown request upper bounds as null. Apply at least 300 ms
between calls and respect 429 retry/reset signals.

Official references:

- [SISTRIX MCP authentication and credit behavior](https://www.sistrix.com/api/connection-to-chatbot-ai/technical-information-mcp/)
- [SISTRIX API limits](https://www.sistrix.com/api/limitations/)
- [AI Check overview](https://www.sistrix.com/api/ai-check/ai-check-overview/)
- [AI Check competitors](https://www.sistrix.com/api/ai-check/ai-check-competitors/)
- [AI Check prompts](https://www.sistrix.com/api/ai-check/ai-check-prompts/)
- [AI Check prompt counts](https://www.sistrix.com/api/ai-check/ai-check-prompts-count/)
- [AI Check sources](https://www.sistrix.com/api/ai-check/ai-check-sources/)

## Ahrefs

Use the connector-managed Ahrefs MCP. Only these read-only tools are permitted in
a GEO run:

| Tool | Use |
|---|---|
| `doc` | read the current input schema and unit prices (no client data) |
| `subscription-info-limits-and-usage` | remaining API units |
| `site-explorer-backlinks-stats` | live totals now and at the baseline date |
| `site-explorer-refdomains-history` | monthly referring-domain history |
| `site-explorer-all-backlinks` | `AH-BL` |
| `site-explorer-referring-domains` | `AH-RD` |
| `site-explorer-broken-backlinks` | `AH-BB` |

Every domain read uses `target` set to the audit domain and `mode=subdomains`.
The baseline date is 90 days before the plan; take the baseline totals at that
date and request the referring-domain history monthly from 12 months back.
Probe each of the three sources with `limit=1` and the field selection of
`scripts/estimate_ahrefs_units.py`; each probe still costs at least 50 units.
Full collection uses the parameters and fields of the approved unit plan. Save
large responses straight to the run's `raw/` directory.

All three source reads are sorted by Domain Rating, highest first, so a row
limit only cuts off the weakest domains. Never collect them unsorted or in
another order. When a limit is reached, record the lowest Domain Rating that
was still returned.

The connector returned at most 250 rows per call (observed 2026-12-04). Read
further pages with a Domain Rating filter below the last returned value plus
half a rounding step, and remove duplicates. The filter works on unrounded
values, so check every page boundary with a narrow two-field window read and
fetch any missing domain. Domains tied at DR 0 cannot be paged this way.

Run the planner after reading remaining units. Preflight blocks `AH-BL` until the
embedded plan matches the configured limits, its upper bound fits the remaining
units and `confirmed_by_user` is true.

## Capture package

Save each raw MCP response as UTF-8 JSON, XML or text in the run's `probes/`
directory. Create a draft matching `mcp-probe.schema.json`, with:

- exact callable name and non-secret request parameters;
- response path;
- the server's canonical source results in order (six for Screaming Frog and
  SISTRIX, three for Ahrefs);
- one or more response locators/assertions per result;
- snapshot, record count, valid-empty flag and limitations;
- the SISTRIX request/credit plan for a SISTRIX package, the Ahrefs unit plan
  for an Ahrefs package.

Run `inspect_mcp_probe.py`. It recalculates response hashes and response-shape
fingerprints, executes JSON Pointer/XML/text assertions, verifies scope/model
and endpoint mappings, and writes a hashed package. `preflight.py` accepts only
that verified package and rechecks every referenced response hash.

Every source result needs proof roles for schema, snapshot and record count.
Screaming Frog results additionally need `scope_domain`; SISTRIX results need
`scope_domain` and `scope_country`, and `SX-M` also `scope_model`; Ahrefs results need `scope_domain`, and `details.endpoint` must
name the tool of the source. Use `request_parameter` locators when an endpoint does not echo
its requested scope. A `record_count` assertion must equal the count stored in
the source result; `length_equals` is available for returned arrays/nodes.

Synthetic fixtures are for unit tests only. A client audit requires responses
created by MCP calls made during that audit run.

## Search Console by page and query (`gsc` MCP, part of `GSC-SA`, mandatory)

Server `gsc` in `.mcp.json` ([AminForou/mcp-gsc](https://github.com/AminForou/mcp-gsc), installed under
`%USERPROFILE%\mcp-servers\mcp-gsc`, read-only). It needs the user's OAuth client file
`%USERPROFILE%\mcp-servers\gsc-credentials\client_secrets.json` and the user's own sign-in.

1. `list_properties`: take the property of the audit domain (`sc-domain:<domain>` preferred). Do not report other
   properties of the account.
2. `get_advanced_search_analytics` with `dimensions="page,query"`, `search_type="WEB"`, `data_state="final"`,
   `row_limit=25000` and the date range of the Screaming Frog Search Console data (past 12 months). Page with
   `start_row` = `next_start_row` until `has_more` is false.
3. Save every response unchanged as `<run>/raw/gsc_page_query_NN.json`, stage the rows into `geo_gsc_page_query`
   (with `run_id`) and pass all files to `preflight.py --gsc-page-query`.

Use only read tools. Never add or delete properties or sitemaps. Without a complete export `GSC-SA` blocks the run.
