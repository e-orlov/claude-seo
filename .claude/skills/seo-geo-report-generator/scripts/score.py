#!/usr/bin/env python3
"""Score a GEO analysis package with the frozen policy. Reads the package and the contracts only.

Conditions, coverage gate, Betroffenheit bands, priority and roll-ups are the reference functions of
geo-audit/scripts/validate_scoring_policy.py, which the boundary fixtures test. This file only feeds them from the
package. Where the policy names an input without defining how to derive it, the derivation is stated here:

* Affected count: the evidence numerator. For share-of-success metrics (SUCCESS_METRICS) a numerator that equals the
  metric counts the good units, so the affected count is denominator minus numerator.
* Betroffenheit of a model/country factor is `material` (complete configured scope); its units are not URLs.
* Confidence: the lowest of the package value, the rule base and every rule cap whose control value the package holds.
  A control the package does not hold does not trigger a cap; the analysis already capped for source freshness.
* Criticality uplift: only for URL-cluster rules with a positive critical-cluster count in the metrics.
* Block coverage: factors with red, yellow or green divided by applicable factors (all but NA).
* "Material" in a roll-up means Betroffenheit material or broad.

    python score.py <analysis-package.json> --output <scored-model.json>
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

GEO = Path(__file__).resolve().parents[3] / "geo-audit"
sys.path.insert(0, str(GEO / "scripts"))

import validate_scoring_policy as policy_functions  # noqa: E402
from geo_common import canonical_sha256  # noqa: E402
from validate_analysis_package import validate_package  # noqa: E402

SUCCESS_METRICS = ("target_coverage_rate", "record_coverage_rate", "nonempty_text_rate", "prominent_answer_rate", "relevant_source_share")
CONFIDENCE = ["high", "medium", "low"]
BLOCKS = ["T", "B", "C", "S", "O", "M"]
VISIBLE = ("red", "yellow", "green")
MATERIAL = ("material", "broad")


def affected_counts(result: dict, evidence: dict | None) -> tuple[int | None, int | None]:
    metrics = result["metrics"]
    if "affected_count" in metrics and "analyzed_count" in metrics:
        return metrics["affected_count"], metrics["analyzed_count"]
    if not evidence or evidence["numerator"] is None or not evidence["denominator"]:
        return None, None
    numerator, denominator = int(evidence["numerator"]), int(evidence["denominator"])
    counts_good = any(abs(metrics[name] - numerator / denominator) < 1e-9 for name in SUCCESS_METRICS if name in metrics)
    return (denominator - numerator if counts_good else numerator), denominator


def betroffenheit_of(policy: dict, rule: dict, status: str, affected: int | None, analyzed: int | None) -> str:
    if status in ("NA", "ND"):
        return status
    if rule["criticality_modifiers"]["profile"] == "model_country":
        return "material" if status in ("red", "yellow") else "none"
    return policy_functions.calculate_betroffenheit(policy["coverage_policy"], affected, analyzed)


def confidence_of(rule: dict, result: dict, analyzed: int | None) -> str:
    controls: dict[str, Any] = {**result["metrics"], "coverage_rate": result["coverage_rate"], "scope_type": result["scope_type"]}
    if analyzed is not None:
        controls["material_record_count"] = analyzed
    values = [result["confidence"], rule["confidence_rule"]["base"]]
    values += [cap["maximum"] for cap in rule["confidence_rule"]["caps"] if policy_functions.evaluate_condition(cap["when"], controls)]
    return max(values, key=CONFIDENCE.index)


def score_factor(policy: dict, rule: dict, result: dict, evidence: dict | None) -> tuple[dict, dict]:
    affected, analyzed = affected_counts(result, evidence)
    measured = result["measurement_status"] in ("measured", "partially_measured")
    if result["measurement_status"] == "not_applicable" or result["applicability"] == "not_applicable":
        status, forced = "NA", None
    elif not measured:
        status, forced = "ND", None
    else:
        preliminary = policy_functions.preliminary_status(rule, result["metrics"])
        status, forced = policy_functions.apply_coverage(preliminary, result["coverage_rate"], rule["coverage_gate"])
    confidence = "ND"
    if status in VISIBLE:
        confidence = confidence_of(rule, result, analyzed)
        confidence = forced or confidence
    band = betroffenheit_of(policy, rule, status, affected, analyzed)
    critical = any(name.startswith("critical") and name.endswith("count") and value for name, value in result["metrics"].items())
    priority = None
    if not rule["recommendation_trigger"]["informational_only"]:
        priority = policy_functions.apply_priority_case({
            "status": status, "base": rule["base_priority"], "betroffenheit": band, "confidence": confidence,
            "criticality": "critical" if critical else None,
            "confirmed_mapping": critical and rule["criticality_modifiers"]["profile"] == "url_cluster",
            "criticality_maximum_uplift_steps": rule["criticality_modifiers"]["maximum_uplift_steps"],
            "veto_role": rule["veto_role"], "factor_ceiling": rule["priority_ceiling"], "evidence_grade": rule["evidence_grade"],
            "dependency_role": rule["dependency_role"], "scope_type": result["scope_type"],
        })
    scored = {
        "factor_id": rule["factor_id"], "status": status, "priority": priority, "confidence": confidence, "betroffenheit": band,
        "coverage_rate": result["coverage_rate"], "rule_fingerprint": canonical_sha256(rule), "evidence_ids": result["evidence_ids"],
        "recommendation_ids": result["recommendation_ids"] if status in ("red", "yellow") else [],
    }
    return scored, {"affected_count": affected, "analyzed_count": analyzed}


def block_values(factors: list[dict], rules: dict) -> dict[str, Any]:
    applicable = [f for f in factors if f["status"] != "NA"]
    red = [f for f in factors if f["status"] == "red"]
    yellow = [f for f in factors if f["status"] == "yellow"]
    material_red = [f for f in red if f["betroffenheit"] in MATERIAL]
    return {
        "coverage_rate": sum(f["status"] in VISIBLE for f in applicable) / len(applicable) if applicable else 0.0,
        "red_count": len(red), "yellow_count": len(yellow),
        "high_confidence_red_veto_count": sum(f["confidence"] == "high" and rules[f["factor_id"]]["veto_role"] != "none" for f in red),
        "material_red_gate_or_outcome_count": sum(rules[f["factor_id"]]["dependency_role"] != "supporting_driver" for f in material_red),
        "material_red_supporting_count": sum(rules[f["factor_id"]]["dependency_role"] == "supporting_driver" for f in material_red),
        "red_low_confidence_count": sum(f["confidence"] == "low" for f in red),
        "material_yellow_count": sum(f["betroffenheit"] in MATERIAL for f in yellow),
        "high_confidence_overall_veto_red_count": sum(f["confidence"] == "high" and rules[f["factor_id"]]["veto_role"] == "overall" for f in red),
    }


def score(package: dict, policy: dict) -> dict:
    rules = {rule["factor_id"]: rule for rule in policy["rules"]}
    evidence = {item["factor_id"]: item for item in package["evidence"]}
    scored, counts = [], {}
    for result in package["factor_results"]:
        factor_id = result["factor_id"]
        row, counts[factor_id] = score_factor(policy, rules[factor_id], result, evidence.get(factor_id))
        scored.append(row)
    blocks = []
    for block in BLOCKS:
        values = block_values([f for f in scored if f["factor_id"][0] == block], rules)
        status = policy_functions.evaluate_rollup(policy["block_rollups"][block], values)
        trace = ", ".join(f"{name}={value:.3f}" if name == "coverage_rate" else f"{name}={value}" for name, value in sorted(values.items()) if value)
        blocks.append({"block_id": block, "status": status, "coverage_rate": values["coverage_rate"], "rule_trace": trace or "no counts"})
    totals = block_values(scored, rules)
    block_count = Counter(b["status"] for b in blocks)
    overall = policy_functions.evaluate_rollup(policy["overall_rollup"], {
        "coverage_rate": totals["coverage_rate"], "high_confidence_overall_veto_red_count": totals["high_confidence_overall_veto_red_count"],
        "red_block_count": block_count["red"], "yellow_block_count": block_count["yellow"], "green_block_count": block_count["green"],
    })
    return {
        "run_id": package["run_id"], "analysis_package_sha256": package["package_sha256"],
        "policy": {"version": policy["policy_version"], "fingerprint": policy["policy_fingerprint"]["digest"]},
        "scored_factors": sorted(scored, key=lambda f: (BLOCKS.index(f["factor_id"][0]), f["factor_id"])),
        "block_statuses": blocks, "overall_status": overall, "counts": counts,
    }


def summary_order(model: dict, policy: dict) -> list[dict]:
    """The red factors in the order of the report contract."""
    rules = {rule["factor_id"]: rule for rule in policy["rules"]}
    veto = {"overall": 0, "block": 1, "none": 2}
    role = {"eligibility_gate": 0, "direct_observed_outcome": 1, "supporting_driver": 2}
    band = {"broad": 0, "material": 1, "limited": 2, "isolated": 3, "none": 4, "ND": 5}
    return sorted((f for f in model["scored_factors"] if f["status"] == "red"), key=lambda f: (
        f["priority"] or "P9", veto[rules[f["factor_id"]]["veto_role"]], role[rules[f["factor_id"]]["dependency_role"]],
        band[f["betroffenheit"]], -(model["counts"][f["factor_id"]]["affected_count"] or 0), f["factor_id"]))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    package = json.loads(args.package.read_text(encoding="utf-8"))
    validate_package(package)
    policy = yaml.safe_load((GEO / "contracts" / "scoring-matrix.yaml").read_text(encoding="utf-8"))
    model = score(package, policy)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(model, ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({
        "status": "PASS", "overall": model["overall_status"], "blocks": {b["block_id"]: b["status"] for b in model["block_statuses"]},
        "factors": dict(Counter(f["status"] for f in model["scored_factors"])),
        "priorities": dict(sorted(Counter(f["priority"] for f in model["scored_factors"] if f["priority"]).items())),
        "model_sha256": canonical_sha256(model),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
