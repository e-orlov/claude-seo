#!/usr/bin/env python3
"""Check a completed GEO analysis package before it is handed to scoring."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml

# Keep the sibling import working however this file is run or loaded.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from validate_contracts import (  # noqa: E402
    CONTRACT_DIR,
    SOURCE_ORDER,
    ContractFailure,
    factor_ids,
    load_json,
    load_yaml,
    require,
    validate_analysis_invariants,
    validate_with_schema,
)


def require_unique(values: list[str], label: str) -> set[str]:
    require(len(values) == len(set(values)), f"Duplicate {label} ID")
    return set(values)


def validate_package(package: dict[str, Any]) -> None:
    """Raise ContractFailure unless the package matches the installed contracts."""
    validate_with_schema(package, "analysis-package.schema.json")
    sources = load_yaml(CONTRACT_DIR / "source-catalog.yaml")
    factors = load_yaml(CONTRACT_DIR / "factor-catalog.yaml")
    for prefix, catalog in (("source", sources), ("factor", factors)):
        for field in ("version", "fingerprint"):
            require(
                package["contract"][f"{prefix}_catalog_{field}"] == catalog[f"catalog_{field}"],
                f"Package was built against another {prefix} catalog {field}",
            )
    validate_analysis_invariants(package, set(SOURCE_ORDER), set(factor_ids(factors["factors"])))

    evidence = {item["evidence_id"] for item in package["evidence"]}
    recommendations = require_unique(
        [item["recommendation_id"] for item in package["recommendations"]], "recommendation"
    )
    require_unique([item["finding_id"] for item in package["findings"]], "finding")
    for result in package["factor_results"]:
        require(set(result["evidence_ids"]) <= evidence, f"{result['factor_id']}: unresolved evidence")
        require(
            set(result["recommendation_ids"]) <= recommendations,
            f"{result['factor_id']}: unresolved recommendation",
        )

    clustering = package["clustering"]
    for field in ("vertical_row_count", "horizontal_row_count"):
        require(clustering[field] == clustering["html_url_count"], f"Clustering {field} differs from html_url_count")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path, help="path to analysis-package.json")
    args = parser.parse_args()
    try:
        package = load_json(args.package)
        validate_package(package)
    except (OSError, ContractFailure, KeyError, TypeError, ValueError, yaml.YAMLError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({
        "status": "PASS",
        "run_id": package["run_id"],
        "run_state": package["run_state"],
        "package_sha256": package["package_sha256"],
        "sources": len(package["source_manifest"]),
        "factors": len(package["factor_results"]),
        "evidence": len(package["evidence"]),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
