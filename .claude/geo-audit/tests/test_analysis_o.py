"""Block O factor methods on a small synthetic run."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / ".claude" / "skills" / "seo-geo-audit" / "scripts" / "analysis"))

import analysis_common as common  # noqa: E402
import factors_o  # noqa: E402
import run_factors  # noqa: E402

BASE = "https://www.example.com"
SETTINGS = {
    "intentionally_excluded_path_patterns": [],
    "internal_hosts": ["www.example.com", "example.com"], "own_domains": ["example.com"], "baseline_date": "2026-09-05",
    "risky_anchor_terms": ["backlink", "seo"], "brand_anchor_terms": ["example"], "generic_anchors": ["hier", "more"],
    "market_languages": ["de"], "market_tlds": ["de"], "competitor_domains": ["rival.com"], "affiliated_domains": ["parent.de"],
}


def backlink(row_id: str, domain: str, anchor: str, target: str, languages=("de",)) -> dict:
    return {"row_id": row_id, "referring_domain": domain, "referring_url": f"https://{domain}/x", "target_url": target,
            "anchor": anchor, "link_attributes": "is_dofollow", "first_seen": "2026-10-01T00:00:00",
            "source_record_json": {"languages": list(languages), "link_type": "text"}}


def exports() -> dict[str, list[dict]]:
    return {
        "ahrefs_stats": [
            {"kind": "backlinks_stats", "date": "2026-09-05", "live": 100, "live_refdomains": 50},
            {"kind": "backlinks_stats", "date": "2026-12-04", "live": 120, "live_refdomains": 40},
        ],
        "ah_backlinks": [
            backlink("1", "a.de", "Example GmbH", "http://example.com/a/"),
            backlink("2", "b.shop", "cheap SEO backlinks", BASE + "/b", languages=()),
            backlink("3", "c.com", "", BASE + "/a", languages=("en",)),
            backlink("4", "d.de", "hier", BASE + "/a"),
        ],
        "ah_refdomains": [
            {"referring_domain": "a.de", "backlink_count": 6, "authority_metrics_json": {"domain_rating": 60.0},
             "source_record_json": {"last_seen": None}},
            {"referring_domain": "b.shop", "backlink_count": 2, "authority_metrics_json": {"domain_rating": 0.0},
             "source_record_json": {"last_seen": None}},
        ],
        "ah_broken": [
            {"row_id": "x1", "target_url": BASE + "/gone", "referring_url": "https://a.de/1", "authority_metrics_json": {"domain_rating_source": 50}},
            {"row_id": "x2", "target_url": BASE + "/fixed", "referring_url": "https://a.de/2", "authority_metrics_json": {"domain_rating_source": 40}},
            {"row_id": "x3", "target_url": BASE + "/unknown", "referring_url": "https://a.de/3", "authority_metrics_json": {"domain_rating_source": 30}},
        ],
        "sx_sources": [
            {"source_url": "https://www.example.com/p", "amount": 2, "prompt_count": 1},
            {"source_url": "https://rival.com/q", "amount": 1, "prompt_count": 1},
            {"source_url": "https://news.org/r", "amount": 1, "prompt_count": 1},
            {"source_url": "https://parent.de/s", "amount": 1, "prompt_count": 1},
        ],
        "link_attributes": [
            {"type": "Hyperlink", "host": "www.example.com", "follow": True, "rel": None, "origin": "HTML", "links": 9},
            {"type": "Hyperlink", "host": "other.org", "follow": False, "rel": "nofollow", "origin": "HTML", "links": 1},
        ],
    }


def page(path: str, status: int = 200) -> dict:
    url = BASE + path
    return {"run_id": "geo-x", "normalized_page_url": url, "page_url": url, "is_html": True, "status_code": status,
            "indexability": "Indexierbar", "source_record_json": {}}


def dataset() -> common.Dataset:
    urls = {row["normalized_page_url"]: row for row in (page("/a"), page("/b"), page("/gone", 404), page("/fixed"))}
    clusters = {u: {"semantic_label": "Key" if u.endswith("/a") else "Other",
                    "business_criticality": "critical" if u.endswith("/a") else "low", "pattern_confirmation_status": "confirmed"}
                for u in urls}
    artifact = {"artifact_id": "x", "sha256": "0" * 64, "confidence_cap": "high", "limitations": []}
    return common.Dataset(
        run_id="geo-x", settings=SETTINGS, artifacts={c: artifact for c in ("AH-BL", "AH-RD", "AH-BB", "SX-S", "SF", "SF:all_outlinks")},
        urls=urls, clusters=clusters, vertical={}, memberships={}, html_raw={}, html_rendered={}, parity={}, psi=[],
        inspection={}, agents=[], exports=exports(),
    )


class BlockOTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data = dataset()

    def test_growth_against_the_baseline(self) -> None:
        self.assertAlmostEqual(factors_o.o01(self.data).metrics["change_rate"], 0.2)
        self.assertAlmostEqual(factors_o.o02(self.data).metrics["change_rate"], -0.2)

    def test_missing_baseline_leaves_the_change_out(self) -> None:
        self.data.exports["ahrefs_stats"].pop(0)
        measurement = factors_o.o01(self.data)
        self.assertEqual(measurement.metrics, {"comparable_baseline_available": False})
        table = run_factors.analyse(self.data, ["O01"])[0]
        self.assertEqual(table["factor_results"][0]["measurement_status"], "partially_measured")
        self.assertEqual({row["metric_name"] for row in table["factor_metrics"]}, {"comparable_baseline_available"})

    def test_anchor_classes_and_risky_share(self) -> None:
        kinds = {r["row_id"]: factors_o.classify_anchor(r["anchor"], SETTINGS) for r in self.data.export("ah_backlinks")}
        self.assertEqual(kinds, {"1": "brand", "2": "risky_commercial", "3": "empty", "4": "generic"})
        measurement = factors_o.o05(self.data)
        self.assertEqual((len(measurement.affected), len(measurement.analyzed)), (1, 3))

    def test_broken_links_join_to_the_current_status(self) -> None:
        measurement = factors_o.o06(self.data)
        self.assertEqual(set(measurement.affected), {"x1"})
        self.assertEqual(measurement.analyzed, {"x1", "x2"})
        self.assertEqual(measurement.universe, {"x1", "x2", "x3"})

    def test_target_join_ignores_scheme_host_and_trailing_slash(self) -> None:
        self.assertEqual(factors_o.normalize_target("http://example.com/a/", SETTINGS["internal_hosts"]), BASE + "/a")
        self.assertEqual(factors_o.o07(self.data).metrics["target_coverage_rate"], 1.0)

    def test_concentration_and_market_share(self) -> None:
        self.assertEqual(factors_o.o08(self.data).metrics["top_source_share"], 0.75)
        self.assertAlmostEqual(factors_o.o11(self.data).metrics["relevant_source_share"], 2 / 3)

    def test_source_mix_counts_affiliates_as_owned(self) -> None:
        metrics = factors_o.o14(self.data).metrics
        self.assertEqual(metrics, {"independent_source_share": 0.25, "competitor_source_share": 0.25})

    def test_follow_split_and_inventory_factors_without_grade(self) -> None:
        measurement = factors_o.o04(self.data)
        self.assertEqual(measurement.observed["follow_nofollow"], {"follow": 9, "nofollow": 1})
        for factor in ("O03", "O04", "O09", "O13"):
            with self.subTest(factor=factor):
                self.assertEqual(factors_o.FACTORS[factor](self.data).unavailable, frozenset({"normative_grade"}))

    def test_competitor_gaps_are_not_claimed(self) -> None:
        for factor in ("O12", "O17"):
            with self.subTest(factor=factor):
                table = run_factors.analyse(self.data, [factor])[0]
                self.assertEqual(table["factor_results"][0]["measurement_status"], "not_determined")
                self.assertEqual(table["evidence_drafts"], [])

    def test_every_factor_builds_rows_that_match_the_catalog(self) -> None:
        tables = run_factors.analyse(self.data, sorted(factors_o.FACTORS))
        self.assertEqual(len(tables), 15)


if __name__ == "__main__":
    unittest.main()
