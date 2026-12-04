#!/usr/bin/env python3
"""Regression tests for the standalone GEO contract layer."""

from __future__ import annotations

import copy
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]
GEO_DIR = REPO_ROOT / ".claude" / "geo-audit"
sys.path.insert(0, str(GEO_DIR / "scripts"))

from geo_common import canonical_sha256  # noqa: E402

VALIDATOR = GEO_DIR / "scripts" / "validate_contracts.py"
BUILDER = GEO_DIR / "scripts" / "build_stage1_contracts.py"
GENERATED = (
    GEO_DIR / "contracts" / "source-catalog.yaml",
    GEO_DIR / "contracts" / "factor-catalog.yaml",
    GEO_DIR / "fixtures" / "minimal-complete" / "audit-config.json",
    GEO_DIR / "fixtures" / "minimal-complete" / "analysis-package.json",
    GEO_DIR / "fixtures" / "minimal-complete" / "report-package.json",
    GEO_DIR / "fixtures" / "negative" / "contract-mutations.yaml",
    GEO_DIR / "fixtures" / "over-2000-urls" / "gsc-selection-case.yaml",
)


def run(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(path)], cwd=REPO_ROOT, capture_output=True, text=True, check=False)


class ContractTests(unittest.TestCase):
    def test_all_contracts_and_negative_fixtures(self) -> None:
        result = run(VALIDATOR)
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "PASS")
        self.assertEqual(payload["sources"], 18)
        self.assertEqual(payload["factors"], 129)
        self.assertEqual(payload["ddl_tables"], 41)
        self.assertEqual(payload["negative_fixtures_rejected"], 11)

    def test_contract_generation_is_byte_stable(self) -> None:
        before = {path: path.read_bytes() for path in GENERATED}
        first = run(BUILDER)
        self.assertEqual(first.returncode, 0, first.stderr or first.stdout)
        after_first = {path: path.read_bytes() for path in GENERATED}
        second = run(BUILDER)
        self.assertEqual(second.returncode, 0, second.stderr or second.stdout)
        after_second = {path: path.read_bytes() for path in GENERATED}
        self.assertEqual(before, after_first)
        self.assertEqual(after_first, after_second)

    def test_contract_extraction_selects_factors(self) -> None:
        script = GEO_DIR / "scripts" / "show_contract.py"
        for contract in ("catalog", "policy"):
            result = subprocess.run(
                [sys.executable, str(script), contract, "--factor", "T01", "M17"],
                capture_output=True, encoding="utf-8", check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(re.findall(r"^- factor_id: (\w+)", result.stdout, re.MULTILINE), ["T01", "M17"])

    def test_analysis_package_check(self) -> None:
        script = GEO_DIR / "scripts" / "validate_analysis_package.py"
        fixture = GEO_DIR / "fixtures" / "minimal-complete" / "analysis-package.json"
        original = json.loads(fixture.read_text(encoding="utf-8"))

        def check(package: dict) -> subprocess.CompletedProcess[str]:
            package["package_sha256"] = canonical_sha256(package, "package_sha256")
            with tempfile.TemporaryDirectory() as temporary:
                path = Path(temporary) / "analysis-package.json"
                path.write_text(json.dumps(package), encoding="utf-8")
                return subprocess.run([sys.executable, str(script), str(path)], capture_output=True, text=True, check=False)

        accepted = check(copy.deepcopy(original))
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        mutations = {
            "another factor catalog fingerprint": lambda p: p["contract"].update(factor_catalog_fingerprint="0" * 64),
            "unresolved evidence": lambda p: p["factor_results"][0].update(evidence_ids=["GEO-E0001"]),
            "unresolved recommendation": lambda p: p["factor_results"][0].update(recommendation_ids=["R-T01-001"]),
            "vertical_row_count": lambda p: p["clustering"].update(vertical_row_count=2),
        }
        for expected, mutate in mutations.items():
            package = copy.deepcopy(original)
            mutate(package)
            rejected = check(package)
            self.assertEqual(rejected.returncode, 1, expected)
            self.assertIn(expected, rejected.stderr)


if __name__ == "__main__":
    unittest.main()
