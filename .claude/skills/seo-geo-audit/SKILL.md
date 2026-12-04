---
name: seo-geo-audit
description: >
  Run a standalone evidence-led GEO audit from Screaming Frog MCP, SISTRIX MCP,
  mandatory Ahrefs/Dejan/GSC/SISTRIX-Sentiment files, and automatic URL
  clustering. Produces a validated analysis package for all 129 canonical GEO
  factors without assigning traffic lights or report priorities.
user-invocable: true
disable-model-invocation: true
argument-hint: "[clients/<domain>/<date>/geo/config/audit.yaml]"
license: MIT
metadata:
  version: "0.2.0"
  category: geo-audit
  release-stage: preflight
---

# SEO GEO Audit

## Purpose

Collect, normalize and analyse the closed GEO data basis, then hand one
contract-valid `analysis-package.json` to `seo-geo-report-generator`.

This skill ends at evidence-backed measurements, findings and recommendation
candidates. It does not assign red/yellow/green, P0–P3, block status, overall
status, or render a client report.

## Invocation boundary

- Run only after the user explicitly invokes `/seo-geo-audit`.
- Invoke `seo-url-clustering` automatically through the explicit run/table/field
  contract (section "GEO Run Mode" of that skill) after Screaming Frog staging
  succeeds.
- Do not invoke the report skill automatically.

## Load first

Read and validate these runtime contracts before touching client inputs:

1. `.claude/geo-audit/contracts/README.md`
2. `.claude/geo-audit/contracts/audit-config.schema.json`
3. `.claude/geo-audit/contracts/source-catalog.yaml`
4. `.claude/geo-audit/contracts/analysis-package.schema.json`
5. `.claude/geo-audit/contracts/duckdb-schema.sql`

Never read `factor-catalog.yaml` or `scoring-matrix.yaml` as whole files; the
validator below checks them. During factor analysis, read catalog entries in
batches of at most eight:
`.claude/geo-audit/scripts/show_contract.py catalog --factor T01 T02`
(`catalog --list` prints all IDs). Analyse a factor only with its entry in front
of you, never from memory. The scoring policy is not needed for analysis.

Run `.claude/geo-audit/scripts/validate_contracts.py`. If it is absent or does
not return PASS, stop: the installed skill is not contract-complete.

For preflight, also read:

6. `references/preflight-rules.md`
7. `references/mcp-probes.md`
8. `references/source-adapters.md`
9. `references/limitations.md`

Before factor analysis, read `references/on-page-observables.md` and apply its
versioned extraction rules for ToC, H2 count/form, editorial summary, author
blocks, title/H1 characteristics, list types and native `<details>`. These are
URL-level observations attached to existing factors, not additional factors.

## Closed source gate

Preflight all 18 source codes every run, in the `source_order` of
`.claude/geo-audit/contracts/source-catalog.yaml`.

A missing source-level access, artifact, schema, scope, date/snapshot, or
successful extraction blocks the complete audit and produces a precise action
for the user. Never convert absence into zero, green, or a website defect. A
valid empty export is present only after all source-level gates pass.

## Required execution order

1. Validate or create the audit config; ask only for missing brand, domain,
   country, language, model scope, or file locations.
2. Perform harmless real reads against Screaming Frog MCP and SISTRIX MCP.
3. Produce the SISTRIX request/credit plan before full collection.
4. Fingerprint and validate all mandatory file inputs, including MHTML as MIME.
5. Create or resume the run by config/source hashes; keep one DuckDB writer.
6. Ingest immutable raw references, staging, canonical and derived layers.
7. Normalize URLs and record every non-exact join and confidence cap.
8. Automatically invoke URL clustering; rebuild all path-prefix memberships
   from the current crawl and reuse only confirmed labels/criticality for an
   unchanged pattern.
9. Calculate raw/rendered HTML parity as a shared method for T16, T17 and S18,
   not as a 130th factor.
10. Extract the on-page observations defined in
    `references/on-page-observables.md`, preserving RAW/REN provenance and
    explicit extraction gaps. Attach them to the existing factor evidence,
    then calculate all 129 canonical factor metric records and cluster scopes.
11. Create evidence, findings and deduplicated recommendation candidates.
    Evidence IDs are `GEO-E0001` onwards, unique within the run; do not read or
    write `clients/evidence_registry.md`.
12. Pass every analysis completion invariant and write the immutable analysis
    package. End the skill.

## Implemented preflight commands

1. Run `scripts/init_run.py --config <audit.yaml> --run-root <geo/work>`.
   If it returns `WAITING_FOR_CONFIG`, ask only for its `missing_fields`.
2. Make the harmless live MCP reads in `references/mcp-probes.md` and save their
   actual responses under the run's `probes/` directory. Do not use synthetic
   fixtures in a client run.
3. Run `scripts/estimate_sistrix_cost.py` and show its lower/expected/upper
   request and credit bounds before full collection.
4. Build the two response-anchored probe drafts, then run
   `scripts/inspect_mcp_probe.py` for Screaming Frog and SISTRIX.
5. Run `scripts/preflight.py --manifest <run-manifest.json> --sf-probe <...>
   --sistrix-probe <...>`, adding `--input-root` for uploaded directories/ZIPs.
6. Show the complete 18-row source checklist and every blocking action from the
   manifest. Do not proceed to collection unless the state is `READY` or
   `READY_WITH_GAPS`.

To diagnose one blocked upload on its own, run `scripts/inspect_file.py
--source-code <code> --input <file> --domain <domain> --output <result.json>`
(`SX-SENT` also needs `--brand`).

If this Claude environment does not expose either MCP, preserve the resumable
manifest and stop with the exact connection action. Availability cannot be
simulated from documentation or tool names.

## Non-negotiable interpretation

- `affected / analyzed` is Betroffenheit, not causal or business impact.
- Sitewide URL aggregation uses distinct normalized URLs; never add parent and
  child path-prefix counts.
- Lighthouse lab is the primary PSI basis; optional CrUX does not gate coverage,
  and TBT is not field INP.
- SISTRIX prompt counts describe the observed SISTRIX corpus, not all relevant
  user prompts.
- Do not join prompt/answer rows to source URLs without a documented common key.
- Site-declared Brand Truth supports consistency checks, not independent legal
  or factual verification.
- Dejan shows access configuration, not actual bot visits.
- Never persist credentials in config, DuckDB, manifests, evidence or logs.

## Deterministic on-page observations

- Use the exact definitions and factor ownership in
  `references/on-page-observables.md`; freeze selectors and extraction settings
  before calculating a template's URL-level observations.
- Record source hashes, root/element locators, normalized texts, counts, forms
  and missing-data reasons. Store these details in existing evidence
  `observed_value` objects and link their IDs from the owning factor result.
- Treat presence, length, question markers and numeric cutoffs as descriptive
  observations. Apply the frozen scoring policy to the existing canonical
  metrics; do not create penalties, citation-uplift weights or a checklist score.
- Distinguish an editorial summary from a native `<summary>` label, and text
  present inside closed `<details>` from text absent in the initial DOM.

## Completion

Success is only `ANALYSIS_COMPLETE` or `ANALYSIS_COMPLETE_WITH_GAPS` under
`analysis-package.schema.json`. Source-level absence cannot produce the latter.
On success, show the package path, run ID, hashes, source coverage, factor count,
evidence range and limitations; do not score or render it.
