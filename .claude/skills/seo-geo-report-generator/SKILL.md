---
name: seo-geo-report-generator
description: >
  Validate a completed GEO analysis package, apply the frozen deterministic
  129-factor scoring and priority policy, and generate the dedicated German GEO
  audit report in DOCX and PDF with a red-only summary and complete factor table.
user-invocable: true
disable-model-invocation: true
argument-hint: "[clients/<domain>/<date>/geo/output/analysis-package.json]"
license: MIT
metadata:
  version: "0.1.0"
  category: geo-audit
  release-stage: contracts
---

# SEO GEO Report Generator

## Purpose

Turn one completed, contract-valid GEO analysis package into deterministic
scored outputs and a dedicated GEO report. This skill evaluates and renders; it
does not collect data or perform new analysis.

## Invocation boundary

- Run only after the user explicitly invokes `/seo-geo-report-generator`.
- Never invoke it automatically from `seo-geo-audit`.
- Read only the supplied analysis package, `.claude/geo-audit/contracts/` and,
  when it lies next to the package, `brand-facts.json` (pass it to `render.py
  --brand-facts`). It holds measured values on the brand in AI answers over all
  SISTRIX models, shown without rating.
- Do not call Screaming Frog, SISTRIX or another MCP/API; do not open Ahrefs,
  Dejan, GSC, MHTML, crawl HTML, DuckDB or arbitrary notes to fill a gap.

## Load first

Read in full:

1. `.claude/geo-audit/contracts/README.md`
2. `.claude/geo-audit/contracts/analysis-package.schema.json`
3. `.claude/geo-audit/contracts/report-contract.yaml`
4. `.claude/geo-audit/contracts/report-package.schema.json`
5. the global policy sections:
   `.claude/geo-audit/scripts/show_contract.py policy --globals`

German factor names (column `Formulierung`), reasons and actions come from
`.claude/geo-audit/contracts/factor-texts-de.yaml`; the catalog labels are not
client-facing.

The column `Quellen` comes only from `.claude/geo-audit/contracts/factor-sources.yaml`:
authoritative pages with a verbatim quote that name the diagnosed state as a
problem or require the opposite. A red or yellow factor without an entry is left
out of the document; `render.py` lists it as `without_source`, and you tell the
user. Add an entry only after reading the quote on the page itself.

Never read `scoring-matrix.yaml` or `factor-catalog.yaml` as whole files; they
are too large, and the validator below checks them. Do not score by hand. Run
`scripts/score.py <analysis-package.json> --output <run>/output/scored-model.json`;
it applies the policy with the reference functions of the policy validator and
documents in its docstring how it derives the inputs the policy does not define.
To explain a result, print its rule with
`show_contract.py policy --factor <ID>` (at most four at a time). This skill's
`README.md` is the human-readable rendering of the same policy; do not load it.

Run `.claude/geo-audit/scripts/validate_contracts.py`. If it is absent or does
not return PASS, stop. Then run
`.claude/geo-audit/scripts/validate_analysis_package.py <analysis-package.json>`. If
version, fingerprint, hashes, source count, factor inventory, evidence or
completion gate fails, stop with repair actions; never infer a replacement.

## Deterministic scoring order

1. Evaluate factor applicability and no-data state.
2. Apply the exact status conditions from policy `1.0.0`.
3. Apply coverage and confidence conditions.
4. Calculate Betroffenheit from the declared numerator/denominator.
5. Apply base priority, Betroffenheit, confirmed criticality, veto floors and
   factor/evidence/scope/confidence ceilings in the frozen order.
6. Deduplicate recommendations by root cause without deleting individual factor
   rows or evidence traces.
7. Apply each block roll-up and the overall roll-up without numeric averaging.
8. Emit a byte-stable normalized scored-factor model before rendering.

No model judgment may modify a threshold, status, priority, ceiling, veto,
dependency, roll-up or order. Effort never raises issue importance.

## Report contract

`.claude/geo-audit/contracts/report-contract.yaml` defines the report parts,
columns, sort order, wording rules and forbidden claims; follow it exactly. The
default language is German, the outputs are landscape-A4 DOCX and PDF. ND and NA
are explicit states, not negative findings, and green never means unmeasured.

## Completion

Run `scripts/render.py <analysis-package.json> <scored-model.json> --domain <domain>
--date-label <label> --output-dir <run>/output/report` (PDF export needs Microsoft
Word), look at every page, then run it again with `--visual-passed`.

Write a report package conforming to `report-package.schema.json`, run content
checks, render DOCX/PDF, render pages for visual inspection and pass visual QA.
Only then report both output paths, policy fingerprint and validation result.
