"""Scoring of an analysis package with the frozen policy."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / ".claude" / "skills" / "seo-geo-report-generator" / "scripts"))

import render  # noqa: E402  (puts seo-report-generator on the path)
import docx_helpers  # noqa: E402
import report_renderer  # noqa: E402
import score  # noqa: E402

POLICY = yaml.safe_load((REPO_ROOT / ".claude" / "geo-audit" / "contracts" / "scoring-matrix.yaml").read_text(encoding="utf-8"))
RULES = {rule["factor_id"]: rule for rule in POLICY["rules"]}


def result(factor_id: str, metrics: dict, status: str = "measured", coverage: float = 1.0, confidence: str = "medium", scope: str = "full") -> dict:
    return {"factor_id": factor_id, "applicability": "applicable", "measurement_status": status, "scope_type": scope, "coverage_rate": coverage,
            "metrics": metrics, "confidence": confidence, "evidence_ids": ["GEO-E0001"], "recommendation_ids": ["R-" + factor_id + "-001"]}


def package(overrides: dict[str, dict], evidence: list[dict]) -> dict:
    rows = [overrides.get(f, result(f, {}, status="not_determined", confidence="ND")) for f in RULES]
    return {"run_id": "geo-x", "package_sha256": "0" * 64, "factor_results": rows, "evidence": evidence}


T02_BAD = {"affected_count": 20, "analyzed_count": 100, "issue_rate": 0.2, "critical_affected_count": 0, "critical_issue_rate": 0.0}


class ScoreTests(unittest.TestCase):
    def test_red_factor_gets_priority_and_keeps_its_recommendation(self) -> None:
        row, counts = score.score_factor(POLICY, RULES["T02"], result("T02", T02_BAD), None)
        self.assertEqual((row["status"], row["betroffenheit"], row["priority"]), ("red", "broad", "P1"))
        self.assertEqual(row["recommendation_ids"], ["R-T02-001"])
        self.assertEqual(counts, {"affected_count": 20, "analyzed_count": 100})

    def test_not_determined_has_no_priority_and_no_recommendation(self) -> None:
        row, _ = score.score_factor(POLICY, RULES["T02"], result("T02", {}, status="not_determined", confidence="ND"), None)
        self.assertEqual((row["status"], row["priority"], row["confidence"], row["recommendation_ids"]), ("ND", None, "ND", []))

    def test_success_share_is_turned_into_affected_units(self) -> None:
        affected, analyzed = score.affected_counts(result("S01", {"target_coverage_rate": 0.25}), {"numerator": 25, "denominator": 100})
        self.assertEqual((affected, analyzed), (75, 100))

    def test_numerator_that_already_counts_affected_units_is_kept(self) -> None:
        affected, _ = score.affected_counts(result("O07", {"target_coverage_rate": 0.1}), {"numerator": 90, "denominator": 100})
        self.assertEqual(affected, 90)

    def test_below_the_coverage_gate_a_confirmed_red_stays_with_low_confidence(self) -> None:
        row, _ = score.score_factor(POLICY, RULES["T02"], result("T02", T02_BAD, status="partially_measured", coverage=0.5), None)
        self.assertEqual((row["status"], row["confidence"], row["priority"]), ("red", "low", "P2"))

    def test_all_factors_not_determined_give_not_determined_blocks(self) -> None:
        model = score.score(package({}, []), POLICY)
        self.assertEqual(len(model["scored_factors"]), 129)
        self.assertEqual({b["status"] for b in model["block_statuses"]}, {"ND"})
        self.assertEqual(model["overall_status"], "ND")

    def test_same_input_gives_the_same_model_and_summary_holds_only_red(self) -> None:
        data = package({"T02": result("T02", T02_BAD)}, [])
        first, second = score.score(data, POLICY), score.score(data, POLICY)
        self.assertEqual(first, second)
        self.assertEqual([f["factor_id"] for f in score.summary_order(first, POLICY)], ["T02"])


class RenderRowTests(unittest.TestCase):
    def test_every_factor_once_and_red_rows_carry_reason_and_recommendation(self) -> None:
        texts = yaml.safe_load((REPO_ROOT / ".claude" / "geo-audit" / "contracts" / "factor-texts-de.yaml").read_text(encoding="utf-8"))["factors"]
        item = {"evidence_id": "GEO-E0001", "factor_id": "T02", "source_code": "SF", "numerator": 20, "denominator": 100}
        data = {**package({"T02": result("T02", T02_BAD)}, [item]), "findings": [], "recommendations": [
            {"recommendation_id": "R-T02-001", "problem": "p", "action": texts["T02"]["action"]}]}
        data["factor_results"] = [{**r, "evidence_ids": r["evidence_ids"] if r["factor_id"] == "T02" else [], "recommendation_ids": r["recommendation_ids"] if r["factor_id"] == "T02" else []}
                                  for r in data["factor_results"]]
        model = score.score(data, POLICY)
        problems = yaml.safe_load((REPO_ROOT / ".claude" / "geo-audit" / "contracts" / "factor-problems-de.yaml").read_text(encoding="utf-8"))
        sources = yaml.safe_load((REPO_ROOT / ".claude" / "geo-audit" / "contracts" / "factor-sources.yaml").read_text(encoding="utf-8"))["factors"]
        rows = render.build_rows(data, model, POLICY, texts, problems, sources)
        red = [r for r in rows if r["status"] == "red"]
        self.assertEqual(render.content_checks(data, rows, red, red), [])
        self.assertIn("20 von 100 URLs liefern", red[0]["rating_explanation"])
        self.assertIn("Schwellenwert:", red[0]["why_important"])
        self.assertTrue(red[0]["sources"])
        without = [{**red[0], "sources": []}]
        self.assertIn("a shown diagnosis has no source", render.content_checks(data, rows, red, without))
        self.assertIn("ab 1", render.threshold_rows(POLICY, red)[0][1])
        rows_in = [{"factor_id": i, "priority": p, "status": s} for i, p, s in
                   (("T01", "P2", "red"), ("T02", "P1", "red"), ("T03", "P1", "yellow"), ("T04", "P1", "red"))]
        counts = {"T01": {"affected_count": 10, "analyzed_count": 10}, "T02": {"affected_count": 30, "analyzed_count": 500},
                  "T03": {"affected_count": 2, "analyzed_count": 10}, "T04": {"affected_count": None, "analyzed_count": None}}
        self.assertEqual([(r["factor_id"], r["rank"]) for r in render.rank_rows(rows_in, counts)],
                         [("T03", "P1.1"), ("T02", "P1.2"), ("T04", "P1.3"), ("T01", "P2.1")])
        self.assertEqual([r["factor_id"] for r in red], ["T02"])
        self.assertIn("Rot, weil", red[0]["rating_explanation"])
        self.assertEqual(red[0]["recommendation"], texts["T02"]["action"])


class FactSectionTests(unittest.TestCase):
    def test_a_fact_table_without_evidence_column_is_rejected(self) -> None:
        facts = {"title": "t", "intro": "i", "tables": [{"title": "x", "note": "n", "columns": ["Evidenz", "a"], "widths": [1, 1], "rows": [["e", "1"]]}]}
        with self.assertRaises(ValueError):
            render.fact_section(render.Document(), facts)


class ProblemTextTests(unittest.TestCase):
    def test_every_factor_is_either_excluded_or_says_what_is_wrong(self) -> None:
        problems = yaml.safe_load((REPO_ROOT / ".claude" / "geo-audit" / "contracts" / "factor-problems-de.yaml").read_text(encoding="utf-8"))
        excluded = set(problems["not_in_report"])
        self.assertEqual(excluded | set(problems["problems"]), set(RULES))
        self.assertEqual(excluded & set(problems["problems"]), set())
        self.assertTrue(all(len(v) == 4 for v in problems["dimensions"].values()))


class SourceTests(unittest.TestCase):
    def test_every_source_has_title_link_and_quote_for_a_known_factor(self) -> None:
        sources = yaml.safe_load((REPO_ROOT / ".claude" / "geo-audit" / "contracts" / "factor-sources.yaml").read_text(encoding="utf-8"))["factors"]
        self.assertLessEqual(set(sources), set(RULES))
        for entries in sources.values():
            docx_helpers.check_sources(entries)
            self.assertTrue(any("(Branchenmeinung)" not in entry["title"] for entry in entries), "a vendor opinion cannot stand alone")

    def test_report_renderer_rejects_a_diagnosis_without_source(self) -> None:
        source = [{"title": "t", "url": "https://example.com/", "quote": "q"}]
        row = lambda cell, bg="LRED": [{"bg": bg, "cells": ["x", cell, "E-001"]}]
        report_renderer.check_table_sources(["Befund", "Quellen", "Evidenz"], row(source))
        report_renderer.check_table_sources(["Quelle", "Stand", "Evidenz"], row("x", "WHITE"))
        for columns, rows in ((["Befund", "Anzahl", "Evidenz"], row("1")), (["Befund", "Quellen", "Evidenz"], row([])),
                              (["Befund", "Quellen", "Evidenz"], row("siehe Google")), (["Quellen", "Befund", "Evidenz"], row(source))):
            with self.assertRaises(ValueError):
                report_renderer.check_table_sources(columns, rows)


if __name__ == "__main__":
    unittest.main()
