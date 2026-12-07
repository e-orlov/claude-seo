"""Block T factor methods on a small synthetic run."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / ".claude" / "skills" / "seo-geo-audit" / "scripts" / "analysis"))

import analysis_common as common  # noqa: E402
import factors_t  # noqa: E402
import run_factors  # noqa: E402

BASE = "https://www.example.com"
SETTINGS = {
    "intentionally_excluded_path_patterns": ["^/search"],
    "retrieval_agent_categories": ["AI Search", "AI User"],
    "indexed_verdicts": ["URL is on Google"],
    "max_crawl_depth": 3, "min_main_content_words": 5, "min_raw_text_share": 0.9,
    "lighthouse_red_below": 50, "lighthouse_green_from": 90,
    "internal_hosts": ["www.example.com"], "include_subdomains": False,
    "intentional_temporary_redirect_extensions": [".pdf"], "min_unique_inlinks": 1, "approved_url_parameters": ["page"],
}


def redirect(path: str, hops: int = 1, final: str = "200", temporary: bool = False):
    return {"Adresse": BASE + path, "Quelle": BASE + "/c", "Schleife": "false", "Anzahl der Umleitungen": str(hops),
            "Temporäre Umleitung in der Kette": "true" if temporary else "false", "Finaler Status-Code": final,
            "Finaler Indexierbarkeitsstatus": None}


EXPORTS = {
    "sitemap_in": [{"Adresse": BASE + "/a", "Status-Code": 200, "Indexierbarkeit": "Indexierbar", "Inhaltstyp": "text/html"}],
    "sitemap_orphans": [{"Adresse": BASE + "/b"}], "gsc_orphans": [], "gsc_pages": [{"page_url": BASE + "/unknown"}],
    "gai_pages": [], "robots_blocked_inlinks": [], "js_blocked": [],
    "all_redirects": [redirect("/file.pdf", temporary=True), redirect("/old", hops=2), redirect("/dead", final="404")],
}


def url_row(path: str, status: int = 200, indexable: bool = True, canonical: str | None = "self", depth: int = 1, title: str | None = None):
    url = BASE + path
    return {
        "run_id": "geo-x", "normalized_page_url": url, "page_url": url, "is_html": True, "status_code": status,
        "indexability": "Indexierbar" if indexable else "Nicht indexierbar",
        "indexability_status": None if indexable else "Canonicalised",
        "canonical_url": url if canonical == "self" else canonical, "robots_directives": None, "crawl_depth": depth,
        "content_hash": path, "title": title or f"title {path}", "meta_description": f"d {path}", "h1": f"h {path}",
        "source_record_json": {},
    }


def dataset() -> common.Dataset:
    rows = [
        url_row("/a", title="same"), url_row("/b", title="same", depth=5),
        url_row("/c", indexable=False, canonical="https://other.example/c"),
        url_row("/gone", status=404, indexable=False, canonical=None), url_row("/search", indexable=False),
    ]
    urls = {row["normalized_page_url"]: row for row in rows}
    page = {"state": "measured", "word_count": 20, "titles": [{"text": "t"}], "h1": [{"text": "h"}], "meta_robots": []}
    ok = [BASE + p for p in ("/a", "/b", "/c")]
    parity = {u: {"main_text": {"comparison_status": "same", "metric_value": 1.0, "affected": False}} for u in ok}
    parity[BASE + "/b"]["main_text"] = {"comparison_status": "changed", "metric_value": 0.5, "affected": True}
    clusters = {
        u: {"semantic_label": "Key" if u.endswith("/c") else "Other",
            "business_criticality": "critical" if u.endswith("/c") else "low", "pattern_confirmation_status": "confirmed"}
        for u in urls
    }
    for row in rows:
        row["source_record_json"] = {"Einzigartige Inlinks": 0 if row["page_url"].endswith("/b") else 4}
    artifact = {"artifact_id": "x", "sha256": "0" * 64, "confidence_cap": "medium", "limitations": ["waived"]}
    return common.Dataset(
        run_id="geo-x", settings=SETTINGS, exports=EXPORTS,
        artifacts={c: artifact for c in ("SF", "REN", "PSI", "GSC-UI", "DJ", *(f"SF:{n}" for n in (
            "sitemap_in", "sitemap_orphans", "all_redirects", "javascript")))},
        urls=urls, clusters=clusters, vertical={}, memberships={u: ["p-root"] for u in urls},
        html_raw={u: dict(page) for u in ok}, html_rendered={u: dict(page) for u in ok}, parity=parity,
        psi=[{"normalized_page_url": BASE + "/a", "strategy": "mobile", "performance_score": 40.0},
             {"normalized_page_url": BASE + "/b", "strategy": "mobile", "performance_score": 95.0}],
        inspection={BASE + "/a": {"verdict": "URL is on Google", "google_canonical": BASE + "/a"}},
        agents=[
            {"agent_name": "searcher", "robots_result": "Allowed", "result_status": "200", "additional_blocking_result": "HTTP 200; category AI Search; x"},
            {"agent_name": "fetcher", "robots_result": "Disallowed", "result_status": "403", "additional_blocking_result": "HTTP 403; category AI User; x"},
            {"agent_name": "trainer", "robots_result": "Disallowed", "result_status": "403", "additional_blocking_result": "HTTP 403; category AI Training; x"},
        ],
    )


class BlockTTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data = dataset()

    def affected(self, factor: str) -> set[str]:
        return {unit.replace(BASE, "") for unit in factors_t.FACTORS[factor](self.data).affected}

    def test_excluded_paths_leave_the_universe(self) -> None:
        self.assertNotIn(BASE + "/search", self.data.expected_indexable())
        self.assertIn(BASE + "/gone", self.data.expected_indexable())

    def test_predicates(self) -> None:
        expected = {
            "T02": {"/gone"}, "T04": {"fetcher"}, "T06": {"/c"}, "T09": {"/c"}, "T12": {"/b"},
            "T16": {"/b"}, "T21": {"/a"}, "T23": {"/a", "/b"},
        }
        for factor, units in expected.items():
            with self.subTest(factor=factor):
                self.assertEqual(self.affected(factor), units)

    def test_crawl_export_predicates(self) -> None:
        expected = {"T01": {"/unknown"}, "T08": {"/b"}, "T11": {"/old", "/dead"}, "T13": {"/b"}, "T14": {"/b"}}
        for factor, units in expected.items():
            with self.subTest(factor=factor):
                self.assertEqual(self.affected(factor), units)

    def test_unmeasurable_and_inapplicable_factors_claim_nothing(self) -> None:
        for factor, status in (("T18", "not_determined"), ("T20", "not_determined"), ("T22", "not_applicable")):
            with self.subTest(factor=factor):
                table = run_factors.analyse(self.data, [factor])[0]
                self.assertEqual(table["factor_results"][0]["measurement_status"], status)
                self.assertEqual(table["factor_metrics"], [])
                self.assertEqual(table["evidence_drafts"], [])

    def test_training_agents_are_not_counted(self) -> None:
        self.assertNotIn("trainer", factors_t.t04(self.data).universe)

    def test_every_factor_builds_rows_that_match_the_catalog(self) -> None:
        tables = run_factors.analyse(self.data, sorted(factors_t.FACTORS))
        self.assertEqual(len(tables), len(factors_t.FACTORS))
        for table in tables:
            self.assertEqual(len(table["factor_results"]), 1)

    def test_low_coverage_lowers_confidence_and_is_stated(self) -> None:
        table = run_factors.analyse(self.data, ["T10"])[0]
        result = table["factor_results"][0]
        self.assertEqual(result["measurement_status"], "partially_measured")
        self.assertEqual(result["confidence"], "low")
        self.assertTrue(any("below the factor gate" in item for item in result["limitations_json"]))

    def test_critical_cluster_rate_and_content_cluster_rows(self) -> None:
        table = run_factors.analyse(self.data, ["T06"])[0]
        metrics = {row["metric_name"]: row for row in table["factor_metrics"]}
        self.assertEqual(metrics["critical_affected_count"]["integer_value"], 1)
        self.assertEqual(metrics["critical_issue_rate"]["number_value"], 1.0)
        self.assertIn("content:Key", {row["cluster_id"] for row in table["factor_cluster_metrics"]})

    def test_fingerprint_follows_the_settings(self) -> None:
        entry = run_factors.catalog_entries()["T12"]
        first = run_factors.method_fingerprint("T12", entry, SETTINGS)
        second = run_factors.method_fingerprint("T12", entry, {**SETTINGS, "max_crawl_depth": 4})
        self.assertNotEqual(first, second)

    def test_missing_artifact_blocks_the_factor(self) -> None:
        del self.data.artifacts["DJ"]
        with self.assertRaisesRegex(common.AnalysisError, "no collected artifact"):
            run_factors.analyse(self.data, ["T04"])


if __name__ == "__main__":
    unittest.main()
