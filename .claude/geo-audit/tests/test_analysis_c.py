"""Block C factor methods on a small synthetic run."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / ".claude" / "skills" / "seo-geo-audit" / "scripts" / "analysis"))

import analysis_common as common  # noqa: E402
import factors_c  # noqa: E402
import run_factors  # noqa: E402

BASE = "https://www.example.com"
SETTINGS = {"intentionally_excluded_path_patterns": [], "min_main_content_words": 50, "min_query_impressions": 10, "consistency_fact_families": [{"id": "card_delivery_time", "label": "delivery time of the membership card", "sentence_must_match": ["Kundenkarte|membership card", "Lieferzeit|Auslieferung|delivery time|delivery times|Nach etwa|dispatch"], "sentence_must_not_match": ["Firmenkarte"], "values": [{"regex": "\\b(?:zehn|ten|10)\\s+(?:Tage|days)\\b", "value": "10 days"}, {"regex": "\\b(?:14|vierzehn|fourteen)\\s+(?:Tage|days)\\b|\\b(?:zwei|two)\\s+(?:Wochen|weeks)\\b", "value": "14 days"}]}, {"id": "sales_email", "label": "sales e-mail address", "values": [{"regex": "\\bvertrie\\w*@x-muster\\.(?:net|de)\\b", "value": "{0}", "lower": True}]}, {"id": "company_name_letter", "label": "first letter of the company name X-Muster", "values": [{"regex": "\\b([A-Za-z])-Muster\\b", "value": "{1}", "lower": True}]}, {"id": "consultation_frequency", "label": "frequency of the consultation hours", "values": [{"regex": "Wir unterstützen Sie (\\d)x wöchentlich", "value": "{1}x weekly"}]}]}
TEXTS = {
    "/de/a": "# Titel\nDie Lieferzeit für die Kundenkarte beträgt etwa zehn Tage. Wir unterstützen Sie 2x wöchentlich bei allen Fragen.\nTeam: vertrieb@x-muster.net",
    "/de/b": "# Zweiter Titel\nDie Lieferzeit für die Kundenkarte beträgt aktuell etwa 14 Tage. Wir unterstützen Sie 1x wöchentlich bei allen Fragen.\nTeam: vertrieb@x-muster.de",
    "/en/c": "# Third\nA text without any author line.",
}


def url_row(path: str) -> dict:
    url = BASE + path
    return {"run_id": "geo-x", "normalized_page_url": url, "page_url": url, "is_html": True, "status_code": 200, "indexability": "Indexierbar",
            "content_hash": "same" if path != "/en/c" else "other", "source_record_json": {"Lesbarkeit": "VERY_HARD", "Anzahl der Nahduplikate": 0}}


def page(title: str, description: str = "d", breadcrumb: bool = True, images: int = 2, without_alt: int = 0, words: int = 120) -> dict:
    return {"state": "measured", "titles": [{"text": title}], "title_count": 1, "meta_description": [description] if description else [],
            "breadcrumb": {"visible": breadcrumb, "link_count": 1 if breadcrumb else 0}, "image_count": images, "images_without_alt": without_alt,
            "word_count": words, "author_blocks": [], "author_links_isolated": [], "jsonld_nodes": []}


def review(path: str, kind: str = "article", volatility: str = "high", overdue: bool = False, published: str | None = None) -> dict:
    return {"run_id": "geo-x", "unit_id": BASE + path, "page_no": "P" + path[-1], "kind": kind, "volatility": volatility, "published": published,
            "stale_excerpt": None, "overdue": overdue}


def judgment(path: str, scores: dict, excerpt: str, reasons: dict | None = None) -> dict:
    return {"run_id": "geo-x", "unit_id": BASE + path, "excerpt": excerpt, "scores": scores, "reasons": reasons or {}}


def dataset(extra: dict | None = None) -> common.Dataset:
    artifact = {"artifact_id": "x", "sha256": "0" * 64, "confidence_cap": "high", "limitations": []}
    pages = {"/de/a": page("Same"), "/de/b": page("Same", "d2", breadcrumb=False), "/en/c": page("Other", "", without_alt=1, words=10)}
    exports = {
        "page_text": [{"run_id": "geo-x", "normalized_page_url": BASE + p, "page_no": "P" + p[-1], "text": t} for p, t in TEXTS.items()],
        "page_review": [review("/de/a", overdue=True, published="2024-01-01"), review("/de/b", kind="hub", volatility="low"), review("/en/c", kind="news", volatility="medium", overdue=True)],
        "gsc_pages": [{"page_url": BASE + "/de/a", "impressions": 10}, {"page_url": BASE + "/de/b", "impressions": 5}],
        "judgments_c03": [judgment(p, {f"C03-R{i}": 1 if i < 4 else "auto" for i in range(1, 5)}, "Titel") for p in ("/de/a",)]
        + [judgment("/de/b", {"C03-R1": 1, "C03-R2": 1, "C03-R3": 1, "C03-R4": "auto"}, "Zweiter Titel")],
        "judgments_c25": [judgment("/de/a", {f"C25-R{i}": 1 for i in range(1, 5)}, "Titel")],
    }
    exports.update(extra or {})
    return common.Dataset(
        run_id="geo-x", settings=SETTINGS, artifacts={c: artifact for c in ("SF", "REN", "RAW", "GSC-SA")},
        urls={BASE + p: url_row(p) for p in pages}, clusters={}, vertical={}, memberships={},
        html_raw={BASE + p: {**v, "meta_description": v["meta_description"]} for p, v in pages.items()},
        html_rendered={BASE + p: v for p, v in pages.items()}, parity={BASE + "/de/b": {"title": {"affected": True}}},
        psi=[], inspection={}, agents=[], exports=exports,
    )


class BlockCTests(unittest.TestCase):
    def test_automatic_dimensions_come_from_the_crawl(self) -> None:
        measurement = factors_c.FACTORS["C03"](dataset())
        self.assertEqual(measurement.analyzed, {BASE + "/de/a", BASE + "/de/b"})
        self.assertEqual(measurement.universe, {BASE + p for p in ("/de/a", "/de/b", "/en/c")})
        self.assertEqual(measurement.metrics["median_rubric_score"], 93.75)
        self.assertEqual(set(measurement.affected), set())

    def test_rubric_errors(self) -> None:
        bad_excerpt = dataset({"judgments_c25": [judgment("/de/a", {f"C25-R{i}": 1 for i in range(1, 5)}, "steht nicht im Text")]})
        with self.assertRaises(common.AnalysisError):
            factors_c.FACTORS["C25"](bad_excerpt)
        no_reason = dataset({"judgments_c25": [judgment("/de/a", {"C25-R1": 0.5, "C25-R2": 1, "C25-R3": 1, "C25-R4": 1}, "Titel")]})
        with self.assertRaises(common.AnalysisError):
            factors_c.FACTORS["C25"](no_reason)
        outside = dataset({"judgments_c25": [judgment("/en/c", {f"C25-R{i}": 1 for i in range(1, 5)}, "Third")]})
        with self.assertRaises(common.AnalysisError):
            factors_c.FACTORS["C25"](outside)

    def test_weak_units_are_classified(self) -> None:
        scores = {"C25-R1": 0, "C25-R2": 0.5, "C25-R3": 0, "C25-R4": None}
        data = dataset({"judgments_c25": [judgment("/de/a", scores, "Titel", {"C25-R1": "r", "C25-R2": "r", "C25-R3": "r"})]})
        measurement = factors_c.FACTORS["C25"](data)
        self.assertEqual(measurement.affected[BASE + "/de/a"], ["fail", "C25-R1", "C25-R2", "C25-R3"])
        self.assertEqual(measurement.metrics["fail_rate"], 1.0)

    def test_overdue_pages_and_demand(self) -> None:
        data = dataset()
        c19 = factors_c.FACTORS["C19"](data)
        self.assertEqual(c19.universe, {BASE + "/de/a", BASE + "/en/c"})
        self.assertEqual(c19.affected[BASE + "/en/c"], ["stale_statement", "no_visible_publication_date"])
        self.assertEqual(c19.metrics["overdue_rate"], 1.0)
        c29 = factors_c.FACTORS["C29"](data)
        self.assertEqual(c29.universe, {BASE + "/de/a"})

    def test_title_description_and_duplicates(self) -> None:
        measurement = factors_c.FACTORS["C04"](dataset())
        self.assertEqual(measurement.affected[BASE + "/de/a"], ["duplicate_title"])
        self.assertEqual(measurement.affected[BASE + "/de/b"], ["duplicate_title", "title_differs_raw_rendered"])
        self.assertEqual(measurement.affected[BASE + "/en/c"], ["missing_description"])

    def test_images_thin_and_duplicate_pages(self) -> None:
        data = dataset()
        self.assertEqual(set(factors_c.FACTORS["C27"](data).affected), {BASE + "/en/c"})
        thin = factors_c.FACTORS["C28"](data).affected
        self.assertEqual(thin[BASE + "/en/c"], ["thin_main_content"])
        self.assertEqual(thin[BASE + "/de/a"], ["identical_content_hash"])

    def test_authorship(self) -> None:
        measurement = factors_c.FACTORS["C17"](dataset())
        self.assertEqual(set(measurement.affected), {BASE + "/de/a", BASE + "/en/c"})
        data = dataset()
        data.html_rendered[BASE + "/de/a"]["author_blocks"] = [{"text": "A. Autor"}]
        self.assertEqual(set(factors_c.FACTORS["C17"](data).affected), {BASE + "/en/c"})
        with self.assertRaises(common.AnalysisError):
            factors_c.FACTORS["C18"](data)

    def test_divergent_facts_across_pages(self) -> None:
        measurement = factors_c.FACTORS["C23"](dataset())
        self.assertEqual(measurement.universe, {"card_delivery_time", "sales_email", "consultation_frequency", "company_name_letter"})
        self.assertEqual(set(measurement.affected), {"card_delivery_time", "sales_email", "consultation_frequency"})
        values = measurement.observed["families"]["card_delivery_time"]["values"]
        self.assertEqual(values, {"10 days": ["Pa"], "14 days": ["Pb"]})
        self.assertEqual(measurement.confidence_cap, "low")

    def test_factors_without_data_are_not_determined(self) -> None:
        data = dataset()
        for factor in ("C13", "C22", "C24"):  # C22 without a site review
            measurement = factors_c.FACTORS[factor](data)
            self.assertEqual(measurement.analyzed, set())
            self.assertTrue(measurement.observed["reason"])
        self.assertEqual(factors_c.FACTORS["C18"](data).universe, set())

    def test_site_level_trust_judgment(self) -> None:
        page = BASE + "/de/a"
        judgment_row = {"unit_id": "site", "scores": {"C22-R1": 0.5, "C22-R2": 1, "C22-R3": 1, "C22-R4": 1}, "reasons": {"C22-R1": "r"},
                        "evidence": {d: [{"url": page, "excerpt": "Titel"}] for d in ("C22-R1", "C22-R2", "C22-R3", "C22-R4")}}
        data = dataset({"judgments_c22": [judgment_row], "site_pages": [{"normalized_page_url": page, "role": "imprint", "text": TEXTS["/de/a"]}]})
        measurement = factors_c.FACTORS["C22"](data)
        self.assertEqual(measurement.metrics["median_rubric_score"], 87.5)
        self.assertEqual(measurement.analyzed, {"site"})
        bad = dict(judgment_row, evidence={**judgment_row["evidence"], "C22-R2": [{"url": page, "excerpt": "nicht da"}]})
        data.exports["judgments_c22"] = [bad]
        with self.assertRaises(common.AnalysisError):
            factors_c.FACTORS["C22"](data)

    def test_query_data_from_search_console(self) -> None:
        rows = [{"page": BASE + "/de/a/#x", "query": "lieferzeit", "impressions": 12}, {"page": BASE + "/de/b", "query": "selten", "impressions": 2}]
        scores = {f"C01-R{i}": 1 for i in range(1, 5)}
        data = dataset({"gsc_page_query": rows, "judgments_c01": [judgment("/de/a", scores, "Titel")]})
        measurement = factors_c.FACTORS["C01"](data)
        self.assertEqual(measurement.universe, {BASE + "/de/a"})
        self.assertEqual(measurement.observed["queries"], 1)
        data.exports["judgments_c01"] = [judgment("/de/b", scores, "Zweiter Titel")]
        with self.assertRaises(common.AnalysisError):
            factors_c.FACTORS["C01"](data)
        del data.exports["gsc_page_query"]
        with self.assertRaises(common.AnalysisError):
            factors_c.FACTORS["C05"](data)

    def test_every_factor_builds_rows_that_match_the_catalog(self) -> None:
        data = dataset({f"judgments_c{n:02d}": [judgment("/de/a", {f"C{n:02d}-R{i}": 1 for i in range(1, 5)}, "Titel")]
                        for n in (1, 2, 5, 6, 7, 8, 9, 10, 11, 12, 14, 20, 21, 26)}
                       | {"gsc_page_query": [{"page": BASE + "/de/a", "query": "q", "impressions": 50}]})
        tables = run_factors.analyse(data, sorted(factors_c.FACTORS))
        self.assertEqual(len(tables), 27)
        status = {t["factor_results"][0]["factor_id"]: t["factor_results"][0]["measurement_status"] for t in tables}
        self.assertEqual(status["C18"], "not_applicable")
        self.assertEqual(status["C22"], "not_determined")


if __name__ == "__main__":
    unittest.main()
