"""Block M factor methods on a small synthetic run."""

from __future__ import annotations

import copy
import datetime as dt
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / ".claude" / "skills" / "seo-geo-audit" / "scripts" / "analysis"))

import analysis_common as common  # noqa: E402
import factors_m  # noqa: E402
import run_factors  # noqa: E402

SETTINGS = {"country": "de", "configured_models": ["chatgpt"], "own_domains": ["example.com"], "own_brand": "Example",
            "trend_window_days": 10}


def response(total: int, models: dict[str, int], countries: dict[str, int]) -> dict:
    return {"counts": [{"prompt_count": total}],
            "models": [{"model": [{"model": m, "prompt_count": c} for m, c in models.items()]}],
            "countries": [{"country": [{"country": k, "prompt_count": v} for k, v in countries.items()]}]}


def overview(scope: str, total: int, models: dict[str, int]) -> dict:
    return {"visibility_scope": scope, "response_json": response(total, models, {"de": total})}


def exports() -> dict[str, list[dict]]:
    today = dt.date(2026, 12, 4)
    return {
        "sx_overview": [overview("brand_all_models", 10, {"chatgpt": 3, "ai_mode": 7}),
                        overview("domain_all_models", 30, {"chatgpt": 5, "ai_mode": 25}),
                        overview("combined_all_models", 12, {"chatgpt": 2, "ai_mode": 10})],
        "sx_models": [{"llm_model": "chatgpt"}, {"llm_model": "ai_mode"}],
        "sx_competitors": [{"competitor_brand": "Example", "country": "de"}, {"competitor_brand": "Example GmbH.", "country": "de"},
                           {"competitor_brand": "Rival", "country": "de"}],
        "sx_prompts": [{"prompt_text": f"p{i}", "llm_model": "chatgpt", "country": "de", "has_answer": True} for i in range(2)],
        "sx_prompt_counts": [{"data_date": str(today - dt.timedelta(days=i)), "country": "de", "llm_model": "chatgpt",
                              "prompt_count": 2, "scope_sha256": "s"} for i in range(8)],
        "sx_sources": [
            {"source_url": "https://www.example.com/a", "amount": 3, "prompt_count": 2, "country": "de", "llm_model": "chatgpt"},
            {"source_url": "https://other.org/b", "amount": 1, "prompt_count": 1, "country": "de", "llm_model": "chatgpt"}],
        "gsc_gai": [{"data_date": f"2026-12-0{d}", "impressions": 10, "dimensions_json": {"sheet": "Chart", "clicks": 1, "ctr": 0.1}} for d in (1, 2)]
        + [{"data_date": None, "country": "Germany", "impressions": 20, "dimensions_json": {"sheet": "Countries", "clicks": 2, "ctr": 0.1}},
           {"data_date": None, "device": "Mobile", "impressions": 20, "dimensions_json": {"sheet": "Devices", "clicks": 2, "ctr": 0.1}},
           {"data_date": None, "page_url": "https://www.example.com/a", "impressions": 15, "dimensions_json": {"sheet": "Pages", "clicks": 1, "ctr": 0.0667}}],
        "sentiment": [
            {"row_id": "overall", "praise_count": 9, "criticism_count": 1, "displayed_score": 80.0, "percentile": 50.0},
            {"row_id": "topic-01", "topic": "Price", "praise_count": 3, "criticism_count": 1, "displayed_score": 50.0},
            {"row_id": "topic-02", "topic": "Support", "praise_count": 6, "criticism_count": 0, "displayed_score": 100.0}],
    }


def dataset(data: dict | None = None) -> common.Dataset:
    artifact = {"artifact_id": "x", "sha256": "0" * 64, "confidence_cap": "high", "limitations": []}
    return common.Dataset(
        run_id="geo-x", settings=SETTINGS, artifacts={c: artifact for c in ("SX-O", "SX-C", "SX-P", "SX-PC", "SX-S", "GSC-GAI", "SX-SENT")},
        urls={}, clusters={}, vertical={}, memberships={}, html_raw={}, html_rendered={}, parity={}, psi=[],
        inspection={}, agents=[], exports=data or exports(),
    )


class BlockMTests(unittest.TestCase):
    def failed(self, factor: str, data: dict | None = None) -> set[str]:
        return set(factors_m.FACTORS[factor](dataset(data)).affected)

    def test_clean_inputs_have_no_failed_check(self) -> None:
        for factor in sorted(set(factors_m.FACTORS) - {"M13"}):
            with self.subTest(factor=factor):
                self.assertEqual(self.failed(factor), set())

    def test_model_sum_mismatch_is_found(self) -> None:
        data = exports()
        data["sx_overview"][0]["response_json"]["models"][0]["model"][0]["prompt_count"] = 4
        self.assertEqual(self.failed("M01", data), {"model_counts_sum_to_total"})

    def test_other_country_breaks_the_scope(self) -> None:
        data = exports()
        data["sx_overview"][2]["response_json"]["countries"][0]["country"].append({"country": "at", "prompt_count": 0})
        self.assertIn("only_the_configured_country", self.failed("M03", data))

    def test_incomplete_prompt_corpus_is_found(self) -> None:
        data = exports()
        data["sx_prompts"].pop()
        self.assertEqual(self.failed("M07", data), {"records_equal_overview_count", "records_equal_latest_daily_count"})

    def test_own_brand_variants_are_deduplicated(self) -> None:
        measurement = factors_m.m06(dataset())
        self.assertEqual(measurement.observed["after_deduplication"], 2)
        self.assertEqual(measurement.observed["competitors_without_own_brand"], 1)

    def test_owned_share_and_concentration(self) -> None:
        owned = factors_m.m11(dataset()).observed
        self.assertEqual(owned["amount_share"], 0.75)
        top = factors_m.m12(dataset()).observed["amount_by_domain"]
        self.assertEqual(top["top1"], 0.75)

    def test_trend_counts_missing_days_in_the_window(self) -> None:
        measurement = factors_m.m13(dataset())
        self.assertEqual(measurement.metrics["valid_daily_points"], 8)
        self.assertAlmostEqual(measurement.metrics["missing_day_rate"], 0.2)
        self.assertEqual(measurement.metrics["scope_break_count"], 0)

    def test_generative_ai_totals_must_reconcile(self) -> None:
        data = exports()
        data["gsc_gai"][3].update(impressions=21, dimensions_json={"sheet": "Devices", "clicks": 2.1, "ctr": 0.1})
        self.assertEqual(self.failed("M14", data), {"daily_total_equals_device_total"})
        self.assertEqual(self.failed("M15", data), {"device_total_equals_daily_total"})

    def test_sentiment_arithmetic(self) -> None:
        data = exports()
        data["sentiment"][1]["displayed_score"] = 60.0
        self.assertEqual(self.failed("M17", data), {"balance_matches_Price"})
        data = copy.deepcopy(exports())
        data["sentiment"][0]["displayed_score"] = 70.0
        self.assertEqual(self.failed("M16", data), {"displayed_score_matches_the_counts"})

    def test_every_factor_builds_rows_that_match_the_catalog(self) -> None:
        tables = run_factors.analyse(dataset(), sorted(factors_m.FACTORS))
        self.assertEqual(len(tables), 17)
        for table in tables:
            names = {row["metric_name"] for row in table["factor_metrics"]}
            self.assertTrue(names <= {"validation_error_count", "partial_record_rate", "valid_daily_points",
                                      "scope_break_count", "missing_day_rate"})


if __name__ == "__main__":
    unittest.main()
