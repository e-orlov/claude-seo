# GEO Audit Contracts

Contract version: `2.0.0`  
Scoring policy version: `1.0.0`  
Scoring policy fingerprint: `sha256:77da1451409845f6ba53d97f90071c92a4b26cc248f8d6b2bbc5634aaebe89ed`

These files are the standalone interface between `seo-geo-audit` and
`seo-geo-report-generator`.

## Authoritative files

| File | Role |
|---|---|
| `source-catalog.yaml` | Closed registry of 18 mandatory sources and preflight boundaries |
| `source-catalog.schema.json` | Schema for the source catalog |
| `factor-catalog.yaml` | Closed registry of 129 factors and their analysis/evidence contracts |
| `factor-catalog.schema.json` | Schema for the factor catalog |
| `scoring-matrix.yaml` | Frozen executable status, confidence, priority and roll-up policy |
| `scoring-rule.schema.json` | Schema for the scoring policy |
| `audit-config.schema.json` | User/project configuration contract |
| `analysis-package.schema.json` | Only permitted analytical handoff to the report skill |
| `report-package.schema.json` | Deterministically scored report/output contract |
| `report-contract.yaml` | Required report sections, wording and blocking invariants |
| `duckdb-schema.sql` | Versioned analytical database DDL |
| `run-manifest.schema.json` | Resumable run state, source checklist and immutable checkpoints |
| `mcp-probe.schema.json` | Response-anchored Screaming Frog/SISTRIX live-probe package |

## Sources and generators

All paths are relative to `.claude/geo-audit/` unless stated otherwise.

| Edit | Then run | It writes |
|---|---|---|
| `scripts/build_scoring_policy.py` and `source/GEO_audit_sources_and_factor_matrix_FINAL.md` | `scripts/build_scoring_policy.py`, `scripts/validate_scoring_policy.py` | `contracts/scoring-matrix.yaml`, `fixtures/scoring-policy/boundary-cases.yaml`, `.claude/skills/seo-geo-report-generator/README.md` |
| the same factor matrix, the scoring policy or `scripts/build_stage1_contracts.py` | `scripts/build_stage1_contracts.py`, `scripts/validate_contracts.py` | `contracts/source-catalog.yaml`, `contracts/factor-catalog.yaml`, the contract fixtures |

The skills do not load the two large contracts whole.
`scripts/show_contract.py` prints the global sections or selected factor entries.
`scripts/validate_analysis_package.py` checks a completed analysis package
against the installed contracts.

Do not edit generated files by hand. `contracts/scoring-rule.schema.json` is
maintained by hand. A change to a condition, threshold, rubric, priority,
ceiling, veto or roll-up needs a policy version bump, a written rationale, a new
fingerprint, updated boundary fixtures and a passing regression suite.

## Versioning and compatibility

- Patch: clarification that changes neither accepted values nor interpretation.
- Minor: backward-compatible optional field or table addition.
- Major: changed required field, status semantics, grain, key, denominator,
  source set, factor set or incompatible table change.
- A package is accepted only when its declared catalog and policy versions and
  fingerprints match the locally installed contracts exactly.
- Readers may support older major versions only through an explicit, tested
  migration. There is no implicit best-effort parsing.
- Database migrations are additive and transactional. Never edit a completed
  audit database in place: copy it, record the source hash, migrate the copy,
  increment the run revision and append a migration event.
- Policy changes follow their own immutable semantic version and regression
  suite; a catalog version bump cannot silently alter scoring.

## Source catalog 2.0.0

The SISTRIX MCP connector offers no `ai.models` call. `SX-M` is therefore read
from the model breakdown of `ai.check.overview`. It lists only models with
results for the audited brand, domain and country, so it cannot show which other
models SISTRIX offers. A configured model without results stays unproven and
blocks the run. The factor catalog and the scoring policy are unchanged.

## Source-level gate

All 18 source codes are required. The gate and valid-empty rules are defined in
`.claude/skills/seo-geo-audit/references/preflight-rules.md`. For a valid empty
artifact the factor-specific zero-denominator rule decides ND, NA, or green.

## Runtime boundary

The analytical skill may read primary sources and write the analysis package.
The report skill reads that validated package and frozen contracts only. It must
not call MCPs, open uploaded source files, query DuckDB for new analysis, or
invent a missing metric, evidence item, recommendation, status, or priority.
