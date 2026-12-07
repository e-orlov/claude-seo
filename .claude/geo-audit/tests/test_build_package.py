"""Reviewer recommendations in the analysis package."""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / ".claude" / "skills" / "seo-geo-audit" / "scripts" / "analysis"))

import build_package  # noqa: E402

ITEM = {"factor_id": "C19", "problem": "p", "action": "a", "why_important": "w", "effort": "low", "risk": "low"}
ENTRIES = {"C19": {"root_cause_group": "content-freshness"}}


class ReviewerRecommendationTests(unittest.TestCase):
    def run_with(self, items: list | None, by_factor: dict) -> tuple[dict, dict]:
        rec_of = defaultdict(list, {"C19": ["R-C19-001"]})
        with tempfile.TemporaryDirectory() as folder:
            if items is not None:
                (Path(folder) / "analysis").mkdir()
                (Path(folder) / "analysis" / "reviewer_recommendations.json").write_text(json.dumps(items), encoding="utf-8")
            return build_package.reviewer_recommendations(Path(folder), ENTRIES, by_factor, rec_of), rec_of

    def test_numbered_after_the_factor_recommendation_and_tied_to_evidence(self) -> None:
        added, rec_of = self.run_with([ITEM, ITEM], {"C19": ["GEO-E0001"]})
        self.assertEqual(list(added), ["R-C19-002", "R-C19-003"])
        self.assertEqual(added["R-C19-002"]["evidence_ids"], ["GEO-E0001"])
        self.assertEqual(rec_of["C19"], ["R-C19-001", "R-C19-002", "R-C19-003"])

    def test_missing_file_adds_nothing(self) -> None:
        self.assertEqual(self.run_with(None, {})[0], {})

    def test_factor_without_evidence_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.run_with([ITEM], {})


class AffectedUnitTests(unittest.TestCase):
    def test_a_numerator_of_good_units_is_turned_around(self) -> None:
        item = {"numerator": 25, "denominator": 100, "observed_value": {"metrics": {"target_coverage_rate": 0.25}}}
        self.assertEqual(build_package.affected_units(item), 75)
        self.assertEqual(build_package.affected_units({**item, "observed_value": {"metrics": {"target_coverage_rate": 0.75}}}), 25)


class GermanTextTests(unittest.TestCase):
    def test_every_catalog_factor_has_name_reason_and_action(self) -> None:
        contracts = REPO_ROOT / ".claude" / "geo-audit" / "contracts"
        catalog = yaml.safe_load((contracts / "factor-catalog.yaml").read_text(encoding="utf-8"))["factors"]
        texts = yaml.safe_load(build_package.TEXTS.read_text(encoding="utf-8"))["factors"]
        self.assertEqual(sorted(texts), sorted(f["factor_id"] for f in catalog))
        for factor_id, text in texts.items():
            self.assertEqual(sorted(text), ["action", "name", "why_important"], factor_id)
            self.assertTrue(all(value.strip() for value in text.values()), factor_id)
            self.assertIsNone(re.search("[а-яА-Я]", "".join(text.values())), factor_id)


if __name__ == "__main__":
    unittest.main()
