#!/usr/bin/env python3
"""Assemble the immutable GEO analysis package from the factor rows of one run and check it.

Findings state the measured result of a factor that shows affected units. Recommendation candidates are
derived from them, one per root cause group; the wording of the action is generic unless SPECIFIC names the
factor. A reviewer can add concrete recommendations for single observations in
<run-dir>/analysis/reviewer_recommendations.json; each is tied to the evidence of its factor.
Nothing here scores or prioritizes; that is the report skill's task.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections import defaultdict
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
GEO = HERE.parents[3] / "geo-audit"
sys.path.insert(0, str(GEO / "scripts"))

from geo_common import canonical_sha256  # noqa: E402
from validate_analysis_package import validate_package  # noqa: E402

SPECIFIC = {
    "C19": ("Update or retire pages whose text states passed deadlines, dates or plans; show a visible publication or review date on date-relevant pages.",
            "Dated and current statements are what retrieval systems quote; outdated deadlines are repeated as if they were current.", "medium", "low"),
    "C29": ("Start the update with the overdue pages that still receive search impressions.", "Pages with demand are read most often, so stale statements reach most readers.", "medium", "low"),
    "C20": ("Add an adjacent, named source (law, standard, certificate number, study) to each material claim and drop unsupported superlatives.",
            "Claims without a source cannot be checked and are less likely to be cited.", "medium", "low"),
    "C23": ("Fix each diverging fact at its source, so that every page states the same value, and keep it in one shared text module.",
            "Contradicting values on different pages make every value unreliable for readers and retrieval systems.", "low", "low"),
    "C17": ("Name an author or editorial team and a review date on editorial pages (articles, news, press, case studies).", "Readers and quality raters expect to see who is responsible for a statement.", "medium", "low"),
    "C07": ("State facts with subject, unit, period and date, and add the source next to numbers and deadlines.", "Complete facts can be extracted without guessing.", "medium", "low"),
    "C14": ("State price scope, eligibility, exclusions and the route to current terms next to each benefit or deadline claim.", "Conditions that sit away from the claim are lost when a passage is quoted.", "medium", "low"),
}
GENERIC = ("Correct the cause on the affected URLs, starting with the confirmed critical clusters, and use the examples of the evidence as the first check.",
           "The affected share lowers the reliability of this factor for retrieval systems and readers.", "medium", "low")


def load_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def metric_value(row: dict):
    for key in ("number_value", "integer_value", "boolean_value", "string_value"):
        if row[key] is not None:
            return row[key]
    return None


def reviewer_recommendations(run_dir: Path, entries: dict, by_factor: dict, rec_of: dict) -> dict:
    """Concrete observations of the reviewer: a list of {factor_id, problem, action, why_important, effort, risk}."""
    path = run_dir / "analysis" / "reviewer_recommendations.json"
    added = {}
    for item in json.loads(path.read_text(encoding="utf-8")) if path.exists() else []:
        factor = item["factor_id"]
        if not by_factor.get(factor):
            raise ValueError(f"reviewer recommendation for {factor}, which has no evidence")
        rid = f"R-{factor}-{len(rec_of[factor]) + 1:03d}"
        added[rid] = {
            "recommendation_id": rid, "factor_ids": [factor], "root_cause_key": entries[factor]["root_cause_group"],
            "problem": item["problem"], "why_important": item["why_important"], "action": item["action"],
            "expected_effect": "The named observation no longer occurs.", "effort": item["effort"], "risk": item["risk"],
            "validation_method": "Check the named URLs in a new crawl.", "evidence_ids": list(by_factor[factor]),
        }
        rec_of[factor].append(rid)
    return added


def build(run_dir: Path, results: Path, clustering: dict) -> dict:
    manifest = json.loads((run_dir / "run-manifest.json").read_text(encoding="utf-8"))
    catalog = yaml.safe_load((GEO / "contracts" / "factor-catalog.yaml").read_text(encoding="utf-8"))
    entries = {f["factor_id"]: f for f in catalog["factors"]}
    sources = yaml.safe_load((GEO / "contracts" / "source-catalog.yaml").read_text(encoding="utf-8"))
    run_id = manifest["run_id"]
    factor_rows = {r["factor_id"]: r for r in load_rows(results / "factor_results.ndjson")}
    metrics: dict[str, dict] = defaultdict(dict)
    for row in load_rows(results / "factor_metrics.ndjson"):
        metrics[row["factor_id"]][row["metric_name"]] = metric_value(row)
    drafts = sorted(load_rows(results / "evidence_drafts.ndjson"), key=lambda e: (e["factor_id"], e["evidence_uuid"]))
    evidence, by_factor = [], defaultdict(list)
    for number, draft in enumerate(drafts, 1):
        evidence_id = f"GEO-E{number:04d}"
        by_factor[draft["factor_id"]].append(evidence_id)
        evidence.append({
            "evidence_id": evidence_id, "factor_id": draft["factor_id"], "source_code": draft["source_code"], "artifact_id": draft["artifact_id"],
            "artifact_sha256": draft["artifact_sha256"], "locator": draft["locator"], "method_id": draft["method_id"],
            "method_fingerprint": draft["method_fingerprint"], "grain": draft["grain"], "numerator": draft["numerator"], "denominator": draft["denominator"],
            "observed_value": draft["observed_value_json"], "examples": [str(x) for x in draft["examples_json"]][:3], "confidence": draft["confidence"],
            "limitations": draft["limitations_json"],
        })
    findings, recommendations, rec_of = [], {}, defaultdict(list)
    for item in evidence:
        reasons = item["observed_value"].get("reasons")
        if not reasons:
            continue
        factor = item["factor_id"]
        top = ", ".join(f"{k} ({v})" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])[:4])
        counted = f"{item['numerator']:g} of {item['denominator']:g} analyzed units show a weakness" if item["denominator"] else "weaknesses were found"
        findings.append({
            "finding_id": f"F-{factor}-001", "factor_id": factor, "evidence_ids": [item["evidence_id"]],
            "statement": f"{factor} {entries[factor]['label']}: {counted}; most frequent reasons: {top}.",
            "root_cause_group": entries[factor]["root_cause_group"],
        })
        action, why, effort, risk = SPECIFIC.get(factor, GENERIC)
        rid = f"R-{factor}-001"
        recommendations[rid] = {
            "recommendation_id": rid, "factor_ids": [factor], "root_cause_key": entries[factor]["root_cause_group"],
            "problem": findings[-1]["statement"], "why_important": why, "action": action,
            "expected_effect": "The affected share of this factor falls in the next measurement.", "effort": effort, "risk": risk,
            "validation_method": f"Re-run the method {entries[factor]['analysis_method_id']} on a new crawl and compare the canonical metrics with this run.",
            "evidence_ids": [item["evidence_id"]],
        }
        rec_of[factor].append(rid)
    recommendations.update(reviewer_recommendations(run_dir, entries, by_factor, rec_of))
    check = {s["source_code"]: s for s in manifest["source_checks"]}
    manifest_sources = []
    for artifact in manifest["artifacts"]:
        code = artifact["source_code"]
        limitations = list((check[code].get("details") or {}).get("limitations") or [])
        manifest_sources.append({
            "source_code": code, "source_level_status": "ready", "artifact_id": artifact["artifact_id"], "artifact_sha256": artifact["sha256"],
            "scope_status": "match", "freshness_status": check[code]["freshness_status"], "record_count": artifact["record_count"],
            "valid_empty": artifact["valid_empty"], "limitations": limitations,
        })
    factor_results = []
    for factor_id in sorted(entries):
        row = factor_rows[factor_id]
        factor_results.append({
            "factor_id": factor_id, "applicability": row["applicability"], "measurement_status": row["measurement_status"], "scope_type": row["scope_type"],
            "coverage_rate": row["coverage_rate"], "metrics": metrics.get(factor_id, {}), "confidence": row["confidence"],
            "evidence_ids": by_factor.get(factor_id, []), "recommendation_ids": rec_of.get(factor_id, []),
            "limitations": [x for x in row["limitations_json"] if x],
        })
    not_determined = sorted(f["factor_id"] for f in factor_results if f["measurement_status"] == "not_determined")
    stale = sorted(code for code, c in check.items() if c.get("freshness_status") == "stale")
    settings_path = run_dir / "analysis" / "settings.json"
    notes = json.loads(settings_path.read_text(encoding="utf-8")).get("package_notes", []) if settings_path.exists() else []
    limitations = [
        *([f"Used beyond their freshness limit with the user's approval, confidence capped at medium: {', '.join(stale)}."] if stale else []),
        *notes,
        f"Factors not determined for lack of a data basis: {', '.join(not_determined) or 'none'}.",
        "Block C judgments describe the pages a reviewer read; they are not a statement about the whole site.",
        "Findings state measured results only; they carry no priority or score, and no causal or business effect is claimed.",
    ]
    package = {
        "package_type": "geo_analysis_package", "schema_version": 1, "run_id": run_id, "run_state": "ANALYSIS_COMPLETE_WITH_GAPS",
        "created_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "config_sha256": manifest["config"]["sha256"],
        "contract": {"source_catalog_version": sources["catalog_version"], "source_catalog_fingerprint": sources["catalog_fingerprint"],
                     "factor_catalog_version": catalog["catalog_version"], "factor_catalog_fingerprint": catalog["catalog_fingerprint"]},
        "policy": {"version": "1.0.0", "fingerprint": catalog["scoring_policy_fingerprint"]},
        "source_manifest": manifest_sources, "clustering": clustering, "factor_results": factor_results, "evidence": evidence, "findings": findings,
        "recommendations": list(recommendations.values()), "limitations": limitations,
        "completion_gate": {"passed": True, "check_count": 7, "failed_checks": []}, "package_sha256": "",
    }
    checks = [
        len(factor_results) == 129, len(manifest_sources) == 18,
        all(set(f["evidence_ids"]) <= {e["evidence_id"] for e in evidence} for f in factor_results),
        all(f["evidence_ids"] for f in factor_results if f["measurement_status"] in ("measured", "partially_measured")),
        all(r["evidence_ids"] for r in recommendations.values()), clustering["unresolved_count"] == 0,
        all(f["measurement_status"] in ("measured", "partially_measured", "not_determined", "not_applicable") for f in factor_results),
    ]
    package["completion_gate"] = {"passed": all(checks), "check_count": len(checks), "failed_checks": [] if all(checks) else ["see checks"]}
    package["package_sha256"] = canonical_sha256(package, "package_sha256")
    return package


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--results", required=True, type=Path, help="directory with the NDJSON output of run_factors.py")
    parser.add_argument("--clustering", required=True, type=Path, help="JSON object of the clusteringResult of the package schema")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        package = build(args.run_dir, args.results, json.loads(args.clustering.read_text(encoding="utf-8")))
        validate_package(package)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(package, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 - report any contract failure plainly
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"status": "PASS", "package_sha256": package["package_sha256"], "evidence": len(package["evidence"]),
                      "findings": len(package["findings"]), "recommendations": len(package["recommendations"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
