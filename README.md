# SEO Audit Skills for Claude Code

This package contains a project-level `CLAUDE.md` and a modular
`.claude/skills/` structure for SEO audits. Work runs through standalone skills,
each with its own data contract.

## Core Design

The data basis is defined in `CLAUDE.md` (Non-Negotiable Operating Mode), which
is authoritative. In short:

- **Uploaded and local files**, plus artifacts derived from them (for example Ahrefs, GSC, GA4, WebPageTest, Lighthouse or HAR exports)
- **Screaming Frog MCP** (`seospider`) for live crawl data, including the GSC, Analytics and PageSpeed Insights fields connected within Screaming Frog
- **SISTRIX MCP and Ahrefs MCP** outside the GEO audit only when the user explicitly asks for them in the current request
- **`/seo-geo-audit`** has a closed source list in `.claude/geo-audit/contracts/source-catalog.yaml` and reads its `SX-*` sources through SISTRIX MCP and its backlink (`AH-*`) sources through Ahrefs MCP

DuckDB MCP is infrastructure for staging and querying tabular data. chrome-devtools
MCP is not an audit data source; the user may invoke it for a specific one-off
task, and its output becomes evidence only if the user asks for that.

Other live APIs, crawlers and hidden automation are not allowed.

## Included Files

```text
CLAUDE.md

.claude/skills/
  seo-url-clustering/
    SKILL.md

  seo-geo-audit/
    SKILL.md
    references/
    scripts/

  seo-geo-report-generator/
    SKILL.md
    README.md

  seo-helpful-content-audit/
    SKILL.md
    references/

  seo-report-generator/
    SKILL.md
    report_renderer.py
    docx_helpers.py
    report_config.py

  redirect-map-builder/
    SKILL.md
```

## Recommended Project Structure

```text
seo-analysis-framework/
  CLAUDE.md
  .claude/
    skills/
      ...
  clients/
    example.com/
      2026-05-technical-audit/
        input/
        work/
        output/
```

## Main Workflow

The active skills are listed above; each has its own data contract (see
`CLAUDE.md`, Skill Invocation Rules). The earlier shared file-audit pipeline
(data foundation, orchestrator, diagnosis and scoring skills) is archived on
branch `archive/legacy-file-audit-skills`.

1. Stage uploaded exports or Screaming Frog MCP data in DuckDB.
2. Invoke the skill that fits the task (e.g. `/seo-helpful-content-audit`, `/seo-geo-audit`, `/seo-url-clustering`, `/redirect-map-builder`).
3. Render confirmed findings with `/seo-report-generator` (or `/seo-geo-report-generator` for GEO) as a separate, manual step.

## Standalone Helpful Content Audit

`/seo-helpful-content-audit` audits one URL, an explicit URL list, or every
eligible page in a domain crawl against Google's helpful, reliable,
people-first content guidance and the Search Quality Rater Guidelines. It uses
Screaming Frog MCP data and stored rendered HTML as its only site evidence,
infers each page's focus and user task automatically, and adds a
purpose-dependent content-recency assessment based on observed date and temporal
signals. Seer's 2026 AI-citation study is used only as empirical context, not as
a pass/fail benchmark or prediction. The skill keeps its independent working
data, evidence, assessments and findings in skill-local DuckDB tables.
The skill ends after its SQL completion gate with a validated `run_id`; CSV and
NDJSON snapshots are produced only when explicitly requested.

This skill is independent of the main audit workflow. It does not invoke or
write to the data-foundation, clustering, diagnosis, scoring or orchestration
contracts. It does not generate reports or invoke `seo-report-generator`.
Report generation is a separate task started manually by the user.

## Standalone GEO Audit

`/seo-geo-audit` and `/seo-geo-report-generator` are an independent two-skill
workflow for 18 mandatory sources and 129 canonical GEO factors. The analytical
skill owns preflight, collection, URL clustering, measurements, evidence and
recommendation candidates. The report skill later applies the frozen
deterministic traffic-light/priority policy and renders the dedicated report;
it cannot read primary sources or improvise scoring.

Implementation status: the contracts, the scoring policy, input preflight and the
package checks exist as code. Collection, staging, factor analysis, scoring and
report rendering are described but have no code yet. Open tasks are listed in
`methodology/geo-backlog.md`. Gate B remains open until harmless
production reads from the connected Screaming Frog and SISTRIX MCP servers
validate their actual callable names and response schemas.

## Key Rule

Missing data is not a negative SEO finding.

Missing data affects:
- coverage
- confidence
- non-computable metrics

Observed defects affect:
- health score
- priority
- recommendations
