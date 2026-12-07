---
name: seo-geo-audit
description: >
  Run a standalone evidence-led GEO audit from Screaming Frog MCP, SISTRIX MCP,
  Ahrefs MCP, mandatory Dejan/GSC/SISTRIX-Sentiment files, and automatic URL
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

Before factor analysis, also read `references/on-page-observables.md` (applied in
step 10 below).

## Closed source gate

Preflight all 18 source codes every run, in the `source_order` of
`.claude/geo-audit/contracts/source-catalog.yaml`. One missing or unproven source
blocks the complete audit; never convert absence into zero, green, or a website
defect. `references/preflight-rules.md` defines the gate, the run states, the
valid-empty rules and the required user actions.

## Required execution order

1. Validate or create the audit config; ask only for missing brand, domain,
   country, language, model scope, or file locations.
2. Perform harmless real reads against Screaming Frog, SISTRIX and Ahrefs MCP, and
   export the 12-month Search Console rows by page and query through the `gsc` MCP
   (`references/mcp-probes.md`); pass the saved files to `preflight.py --gsc-page-query`.
   Without them the run is blocked.
3. Produce the SISTRIX request plan and the Ahrefs unit plan, and get the user's
   approval of the Ahrefs units before full collection.
4. Fingerprint and validate all mandatory file inputs, including MHTML as MIME.
5. Create or resume the run by config/source hashes; keep one DuckDB writer.
6. Ingest immutable raw references, staging, canonical and derived layers.
7. Normalize URLs and record every non-exact join and confidence cap.
8. Automatically invoke URL clustering; rebuild all path-prefix memberships
   from the current crawl and reuse only confirmed labels/criticality for an
   unchanged pattern. Then select URLs for GSC URL Inspection: every HTML URL
   when there are at most 2,000, otherwise a deterministic cluster-stratified
   selection of at most 2,000 that is never extrapolated as representative.
9. Calculate raw/rendered HTML parity as a shared method for T16, T17 and S18,
   not as a 130th factor.
10. Extract the on-page observations defined in
    `references/on-page-observables.md`, preserving RAW/REN provenance and
    explicit extraction gaps. Attach them to the existing factor evidence,
    then calculate all 129 canonical factor metric records and cluster scopes.
11. Create evidence, findings and deduplicated recommendation candidates.
    Evidence IDs are `GEO-E0001` onwards, unique within the run; do not read or
    write `clients/evidence_registry.md`.
12. Pass every analysis completion invariant, write the immutable analysis
    package and check it with
    `.claude/geo-audit/scripts/validate_analysis_package.py`. End the skill.

## Implemented factor methods

Methods exist for the blocks T, M, O, B, S and C (`references/factor-methods-t.md`, `-m.md`,
`-o.md`, `-b.md`, `-s.md`, `-c.md`). Block C also needs the reviewer exports described in
`references/factor-methods-c.md`: the page texts, the page review and one judgments file per
rubric factor. Export the
inputs with `references/analysis-inputs.sql`, describe the artifacts with
`scripts/analysis/prepare_artifacts.py --run-dir <run> --output
<inputs>/artifacts.json`, then run `scripts/analysis/run_factors.py --inputs
<inputs> --settings <settings.json> --output <output>` and load the rows into the
factor and evidence draft tables. Assemble and validate the package with
`scripts/analysis/build_package.py --run-dir <run> --results <output> --clustering <clustering.json>
--output <run>/output/analysis-package.json`. Concrete observations that the factor
recommendations do not name (a wrong address, a missing notice) go into
`<run>/analysis/reviewer_recommendations.json` as `{factor_id, problem, action,
why_important, effort, risk}` before the build; verify each against the saved page text.
Never replace a factor without a method by a guess.
Findings and recommendations are worded in German from
`.claude/geo-audit/contracts/factor-texts-de.yaml` (factor name, why it matters,
action); write reviewer recommendations in German too.
This repository is public: client names, domains, values and observations never go into
code, tests or references. They belong in the run settings: `factor_notes`
(`{factor_id: [limitation]}`), `package_notes`, `confusable_name_patterns` and
`sentiment_benchmark`.

### SISTRIX model scope and brand facts

Measure all SISTRIX models (`sistrix.models: all_available`). Restrict the
models only when the user says so in chat; a config that restricts them is
raised before preflight and needs an explicit answer.

For the report section on the brand in AI answers, save the `ai_check` reads
listed in `scripts/analysis/brand_facts.py` (one day, with request parameters)
and run it; write `brand-facts.json` next to the analysis package.

## Implemented preflight commands

1. Run `scripts/init_run.py --config <audit.yaml> --run-root <geo/work>`.
   If it returns `WAITING_FOR_CONFIG`, ask only for its `missing_fields`.
2. Make the harmless live MCP reads in `references/mcp-probes.md` and save their
   actual responses under the run's `probes/` directory. Do not use synthetic
   fixtures in a client run.
3. Run `scripts/estimate_sistrix_cost.py` and show its lower/expected/upper
   request and credit bounds before full collection.
4. Read the remaining Ahrefs units and the current `site-explorer-backlinks-stats`
   totals, then run `scripts/estimate_ahrefs_units.py --config
   <config.normalized.json> --live-refdomains <n> --units-available <n>
   --output <plan.json>`. Show the user the expected and upper units and the row
   limits. Rerun with `--confirmed` only after an explicit yes in chat.
5. Build the three response-anchored probe drafts, then run
   `scripts/inspect_mcp_probe.py` for Screaming Frog, SISTRIX and Ahrefs (the
   latter two with `--cost-plan`).
6. Run `scripts/preflight.py --manifest <run-manifest.json> --sf-probe <...>
   --sistrix-probe <...> --ahrefs-probe <...>`, adding `--input-root` for
   uploaded directories/ZIPs.
7. Show the complete 18-row source checklist and every blocking action from the
   manifest. Do not proceed to collection unless the state is `READY` or
   `READY_WITH_GAPS`.

To diagnose one blocked upload on its own, run `scripts/inspect_file.py
--source-code <code> --input <file> --domain <domain> --output <result.json>`
(`SX-SENT` also needs `--brand`).

If this Claude environment does not expose one of the three MCP servers, preserve the resumable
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
- Ahrefs rows are bounded by the configured limits and backlinks are one per
  referring domain; when a read returns as many rows as its limit, record the
  source as a partial sample.
- Site-declared Brand Truth supports consistency checks, not independent legal
  or factual verification.
- Dejan shows access configuration, not actual bot visits.
- Preflight proves availability, scope and parseability only. It establishes no
  factor status, priority, causality, business impact, citation correctness or
  citation absorption.
- Never persist credentials in config, DuckDB, manifests, evidence or logs.

## Completion

Success is only `ANALYSIS_COMPLETE` or `ANALYSIS_COMPLETE_WITH_GAPS` under
`analysis-package.schema.json`. Source-level absence cannot produce the latter.
On success, show the package path, run ID, hashes, source coverage, factor count,
evidence range and limitations; do not score or render it.
