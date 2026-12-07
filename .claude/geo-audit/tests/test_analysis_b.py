"""Block B factor methods on a small synthetic run."""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / ".claude" / "skills" / "seo-geo-audit" / "scripts" / "analysis"))

import analysis_common as common  # noqa: E402
import factors_b  # noqa: E402
import run_factors  # noqa: E402

SETTINGS = {
    "country": "de", "configured_models": ["chatgpt"], "own_domains": ["example.com"], "own_brand": "Example",
    "internal_hosts": ["www.example.com"], "baseline_date": "2026-09-05", "brand_terms": ["example"], "competitor_names": ["rival"],
    "sentiment_critical_topics": [], "site_truth_available": False, "confusable_name_patterns": ["exmple"], "intentionally_excluded_path_patterns": [],
}


def response(total: int, models: dict[str, int]) -> dict:
    return {"counts": [{"prompt_count": total}], "models": [{"model": [{"model": m, "prompt_count": c} for m, c in models.items()]}],
            "countries": [{"country": [{"country": "de", "prompt_count": total}]}]}


def overview_row(scope: str, total: int, chatgpt: int, series: list | None = None) -> dict:
    body = {"count": series} if series is not None else response(total, {"chatgpt": chatgpt, "ai_mode": total - chatgpt})
    return {"visibility_scope": scope, "brand": "Example", "domain": "example.com", "prompt_count": chatgpt if series is not None else total,
            "response_json": body}


def sentiment_rows() -> list[dict]:
    def row(rid: str, **kw) -> dict:
        return {"row_id": rid, "brand": "Example", "platform": None, "topic": None, "praise_count": None, "criticism_count": None,
                "displayed_score": None, "percentile": None, "quote_text": None, "source_url": None, "source_type": None, **kw}
    return [
        row("overall", praise_count=9, criticism_count=1, displayed_score=80.0, percentile=60.0),
        row("platform-ai-mode", platform="AI Mode", displayed_score=50.0),
        row("topic-01", topic="Price", praise_count=20, criticism_count=1, displayed_score=90.0),
        row("topic-02", topic="Support", praise_count=0, criticism_count=2, displayed_score=-100.0),
        row("theme-strength-01", topic="Trusted", praise_count=2),
        row("example-strength-01-01", topic="Trusted", platform="AI Mode", quote_text="Example is a trusted provider"),
        row("example-strength-01-02", topic="Trusted", platform="ChatGPT", quote_text="Example offers trust services"),
        row("source-strength-01-01", topic="Trusted", praise_count=1, source_url="news.org/a", source_type="Medien"),
        row("theme-weakness-01", topic="Slow", criticism_count=1),
        row("example-weakness-01-01", topic="Slow", platform="AI Mode", quote_text="Example support is slow"),
        row("source-weakness-01-01", topic="Slow", criticism_count=1, source_url="exmplecycles.test/shop", source_type="Medien"),
    ]


def exports() -> dict[str, list[dict]]:
    series = [{"date": "2026-12-06", "prompt_count": 5}, {"date": "2026-09-05", "prompt_count": 10}]
    prompt = [{"row_id": f"p-{i}", "prompt_text": q, "llm_model": "chatgpt", "country": "de", "has_answer": True,
               "answer_text": f"<p>{a}</p>"} for i, (q, a) in enumerate([
                   ("Best signature?", "Rival and Example are providers. Example is first."),
                   ("Example login", "Example offers cards for doctors.")], 1)]
    return {
        "sx_overview": [overview_row("brand_all_models", 8, 5), overview_row("domain_all_models", 10, 9),
                        overview_row("combined_all_models", 12, 5), overview_row("brand_prompt_count_series", 0, 5, series),
                        overview_row("domain_prompt_count_series", 0, 7, series)],
        "sx_prompts": prompt, "sx_answers": prompt, "sx_prompt_counts": [{"data_date": "2026-12-06", "llm_model": "chatgpt", "prompt_count": 5},
                                                                         {"data_date": "2026-09-05", "llm_model": "chatgpt", "prompt_count": 10}],
        "sx_competitors": [{"competitor_brand": "Rival"}], "sx_sources": [{"row_id": "s1", "source_url": "https://news.org/a", "amount": 2, "prompt_count": 1, "country": "de", "llm_model": "chatgpt"}],
        "sentiment": sentiment_rows(),
        "gsc_gai": [{"data_date": f"2026-12-0{d}", "page_url": None, "impressions": 10, "dimensions_json": {"sheet": "Chart", "clicks": 1, "ctr": 0.1}} for d in (1, 2)]
        + [{"data_date": None, "page_url": "https://www.example.com/a/", "impressions": 5, "dimensions_json": {"sheet": "Pages", "clicks": 0, "ctr": 0}}],
        "judgments_b10": [{"unit_id": "p-1", "excerpt": "Example is first", "scores": {"B10-R1": 1, "B10-R2": 1, "B10-R3": .5, "B10-R4": None},
                           "reasons": {"B10-R3": "no use case"}},
                          {"unit_id": "p-2", "excerpt": "cards for doctors", "scores": {"B10-R1": 1, "B10-R2": 1, "B10-R3": 1, "B10-R4": 1}, "reasons": {}}],
        "judgments_b14": [{"unit_id": "p-1", "excerpt": "Example is first", "prominent": True, "reason": "first"},
                          {"unit_id": "p-2", "excerpt": "Example offers cards", "prominent": False, "reason": "not in lead"}],
        "judgments_b13": [{"unit_id": "p-1", "excerpt": "Rival and Example", "scores": {"B13-R1": 1, "B13-R2": 0, "B13-R3": 1, "B13-R4": 1},
                           "reasons": {"B13-R2": "no criterion"}}],
        "judgments_b16": [{"unit_id": "p-1", "excerpt": "Rival and Example", "scores": {"B16-R1": 0, "B16-R2": 1, "B16-R3": None, "B16-R4": 1},
                           "reasons": {"B16-R1": "no criterion"}}],
        "judgments_b15": [{"unit_id": "strength-01", "excerpt": "trusted provider", "scope_score": 0.5, "reason": "no product"},
                          {"unit_id": "weakness-01", "excerpt": "support is slow", "scope_score": 1, "reason": ""}],
        "judgments_b22": [{"unit_id": "weakness-01", "excerpt": "support is slow", "critical": True, "reason": "service"}],
    }


def dataset(data: dict | None = None) -> common.Dataset:
    artifact = {"artifact_id": "x", "sha256": "0" * 64, "confidence_cap": "high", "limitations": []}
    return common.Dataset(
        run_id="geo-x", settings=SETTINGS, artifacts={c: artifact for c in ("SX-O", "SX-P", "SX-S", "SX-C", "SX-PC", "SX-SENT", "GSC-GAI")},
        urls={}, clusters={}, vertical={}, memberships={}, html_raw={}, html_rendered={}, parity={}, psi=[], inspection={}, agents=[],
        exports=data or exports(),
    )


class BlockBTests(unittest.TestCase):
    def test_counts_and_baselines(self) -> None:
        data = dataset()
        brand = factors_b.b02(data)
        self.assertEqual(brand.metrics, {"observed_count": 5, "comparable_baseline_available": True, "change_rate": -0.5})
        domain = factors_b.b03(data)
        self.assertEqual(domain.metrics, {"observed_count": 9, "comparable_baseline_available": False})
        self.assertEqual(domain.unavailable, frozenset({"change_rate"}))

    def test_scope_warnings_are_not_mismatches(self) -> None:
        measurement = factors_b.b01(dataset())
        self.assertEqual(measurement.metrics["scope_mismatch_count"], 0)
        self.assertGreaterEqual(measurement.metrics["scope_warning_count"], 2)

    def test_rubric_scores_and_bands(self) -> None:
        measurement = factors_b.b10(dataset())
        self.assertEqual(measurement.observed["unit_scores"], {"p-1": 83.3, "p-2": 100.0})
        self.assertEqual(measurement.metrics["warning_rate"], 0.0)
        self.assertEqual(factors_b.b13(dataset()).metrics["median_rubric_score"], 75.0)

    def test_excerpt_must_occur_in_the_source(self) -> None:
        data = exports()
        data["judgments_b10"][0]["excerpt"] = "something the answer never says"
        with self.assertRaisesRegex(common.AnalysisError, "does not occur"):
            factors_b.b10(dataset(data))

    def test_score_below_one_needs_a_reason(self) -> None:
        data = exports()
        data["judgments_b10"][0]["reasons"] = {}
        with self.assertRaisesRegex(common.AnalysisError, "without a reason"):
            factors_b.b10(dataset(data))

    def test_prominence_and_sentiment(self) -> None:
        data = dataset()
        self.assertEqual(factors_b.b14(data).metrics, {"prominent_answer_rate": 0.5})
        lower, upper = factors_b.wilson(9, 10)
        measurement = factors_b.b18(data)
        self.assertAlmostEqual(measurement.metrics["wilson_lower_95"], lower)
        self.assertAlmostEqual(measurement.metrics["wilson_upper_95"], upper)
        self.assertEqual(factors_b.b21(data).metrics["reliably_positive_group_rate"], 0.5)

    def test_weak_themes_and_source_check(self) -> None:
        data = dataset()
        self.assertEqual(factors_b.b22(data).metrics, {"weak_theme_count": 1, "weak_theme_share": 0.5, "critical_weak_theme_count": 1})
        self.assertEqual(factors_b.b24(data).observed["sources_that_seem_to_concern_another_company"], ["exmplecycles.test/shop"])
        self.assertEqual(factors_b.b15(data).observed["unit_scores"], {"strength-01": 87.5, "weakness-01": 75.0})

    def test_google_ai_pages_cover_critical_landing_pages(self) -> None:
        data = dataset()
        data.urls = {"https://www.example.com/a": {"is_html": True, "status_code": 200, "indexability": "Indexierbar"}}
        data.clusters = {"https://www.example.com/a": {"business_criticality": "critical", "pattern_confirmation_status": "confirmed"}}
        self.assertEqual(factors_b.b27(data).metrics["target_coverage_rate"], 1.0)

    def test_undeterminable_factors_claim_nothing(self) -> None:
        for factor in ("B17", "B19"):
            with self.subTest(factor=factor):
                table = run_factors.analyse(dataset(), [factor])[0]
                self.assertEqual(table["factor_results"][0]["measurement_status"], "not_determined")
                self.assertEqual(table["evidence_drafts"], [])

    def test_every_factor_builds_rows_that_match_the_catalog(self) -> None:
        data = dataset()
        data.urls = {"https://www.example.com/a": {"is_html": True, "status_code": 200, "indexability": "Indexierbar"}}
        tables = run_factors.analyse(data, sorted(factors_b.FACTORS))
        self.assertEqual(len(tables), 26)


if __name__ == "__main__":
    unittest.main()
