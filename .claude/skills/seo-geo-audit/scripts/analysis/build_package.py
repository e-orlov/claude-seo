#!/usr/bin/env python3
"""Assemble the immutable GEO analysis package from the factor rows of one run and check it.

Findings state the measured result of a factor that shows affected units. Recommendation candidates are
derived from them, one per factor, worded by contracts/factor-texts-de.yaml. A reviewer can add concrete recommendations for single observations in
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

TEXTS = GEO / "contracts" / "factor-texts-de.yaml"  # German name, reason and action per factor, valid for every client
LOW_EFFORT = {"C23"}
SUCCESS_METRICS = ("target_coverage_rate", "record_coverage_rate", "nonempty_text_rate", "prominent_answer_rate", "relevant_source_share")


def load_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def metric_value(row: dict):
    for key in ("number_value", "integer_value", "boolean_value", "string_value"):
        if row[key] is not None:
            return row[key]
    return None


def affected_units(item: dict) -> float:
    """The evidence numerator counts the good units when it equals a share-of-success metric."""
    metrics = item["observed_value"].get("metrics", {})
    share = item["numerator"] / item["denominator"]
    counts_good = any(abs(metrics[name] - share) < 1e-9 for name in SUCCESS_METRICS if name in metrics)
    return item["denominator"] - item["numerator"] if counts_good else item["numerator"]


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
            "expected_effect": "Die genannte Beobachtung tritt nicht mehr auf.", "effort": item["effort"], "risk": item["risk"],
            "validation_method": "Die genannten URLs in einem neuen Crawl prüfen.", "evidence_ids": list(by_factor[factor]),
        }
        rec_of[factor].append(rid)
    return added


def build(run_dir: Path, results: Path, clustering: dict) -> dict:
    manifest = json.loads((run_dir / "run-manifest.json").read_text(encoding="utf-8"))
    catalog = yaml.safe_load((GEO / "contracts" / "factor-catalog.yaml").read_text(encoding="utf-8"))
    entries = {f["factor_id"]: f for f in catalog["factors"]}
    texts = yaml.safe_load(TEXTS.read_text(encoding="utf-8"))["factors"]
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
        text = texts[factor]
        counted = (f"bei {affected_units(item):g} von {item['denominator']:g} geprüften Einheiten besteht eine Schwäche"
                   if item["denominator"] else "es wurden Schwächen festgestellt")
        findings.append({
            "finding_id": f"F-{factor}-001", "factor_id": factor, "evidence_ids": [item["evidence_id"]],
            "statement": f"{text['name']}: {counted}.", "root_cause_group": entries[factor]["root_cause_group"],
        })
        rid = f"R-{factor}-001"
        recommendations[rid] = {
            "recommendation_id": rid, "factor_ids": [factor], "root_cause_key": entries[factor]["root_cause_group"],
            "problem": findings[-1]["statement"], "why_important": text["why_important"], "action": text["action"],
            "expected_effect": "Der Anteil betroffener Einheiten sinkt in der nächsten Messung.",
            "effort": "low" if factor in LOW_EFFORT else "medium", "risk": "low",
            "validation_method": f"Methode {entries[factor]['analysis_method_id']} mit neuen Daten erneut ausführen und die Kennzahlen mit diesem Lauf vergleichen.",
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
        *([f"Über ihre Aktualitätsgrenze hinaus verwendet, mit Zustimmung und höchstens mittlerer Konfidenz: {', '.join(stale)}."] if stale else []),
        *notes,
        f"Mangels Datenbasis nicht bestimmbare Faktoren: {', '.join(not_determined) or 'keine'}.",
        "Inhaltliche Bewertungen beschreiben die gelesenen Seiten; sie sind keine Aussage über die gesamte Website.",
        "Befunde nennen Messergebnisse; ein ursächlicher oder wirtschaftlicher Effekt wird nicht behauptet.",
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
