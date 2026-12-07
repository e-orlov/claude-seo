"""Block S factor methods on a small synthetic run."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / ".claude" / "skills" / "seo-geo-audit" / "scripts" / "analysis"))

import analysis_common as common  # noqa: E402
import factors_s  # noqa: E402
import run_factors  # noqa: E402

BASE = "https://www.example.com"
SETTINGS = {
    "intentionally_excluded_path_patterns": [],
    "page_type_schema_map": [
        {"name": "start pages", "patterns": ["^/?$"], "types": ["Organization", "WebSite"]},
        {"name": "solution pages", "patterns": ["^/solutions/."], "types": ["Service", "Product"]},
    ],
}


def url_row(path: str) -> dict:
    url = BASE + path
    return {"run_id": "geo-x", "normalized_page_url": url, "page_url": url, "is_html": True, "status_code": 200,
            "indexability": "Indexierbar", "indexability_status": None, "canonical_url": url, "robots_directives": None,
            "crawl_depth": 1, "content_hash": path, "title": path, "meta_description": "d", "h1": "h", "source_record_json": {}}


def node(types: list[str], **extra) -> dict:
    return {"types": types, "keys": list(extra), "id": extra.get("id")}


def faq(name: str, answer: str, name_visible: bool = True, answer_visible: bool = True) -> dict:
    return {"name": name, "has_answer": bool(answer), "name_visible": name_visible, "answer_visible": answer_visible}


def rendered(nodes=None, faqs=None, jsonld=None, breadcrumb=False) -> dict:
    return {"state": "measured", "jsonld_nodes": nodes or [], "faq_items": faqs or [], "jsonld": jsonld, "jsonld_blocks": len(nodes or []),
            "jsonld_sha256": str(jsonld), "breadcrumb": {"visible": breadcrumb, "link_count": 1 if breadcrumb else 0}}


def dataset(pages: dict[str, dict], raw: dict[str, dict] | None = None) -> common.Dataset:
    artifact = {"artifact_id": "x", "sha256": "0" * 64, "confidence_cap": "high", "limitations": []}
    return common.Dataset(
        run_id="geo-x", settings=SETTINGS, artifacts={c: artifact for c in ("SF", "REN", "RAW")},
        urls={BASE + p: url_row(p) for p in pages}, clusters={}, vertical={}, memberships={},
        html_raw=raw if raw is not None else {BASE + p: v for p, v in pages.items()}, html_rendered={BASE + p: v for p, v in pages.items()},
        parity={}, psi=[], inspection={}, agents=[],
        exports={"sd_all": [], "sd_microdata": [], "sd_rdfa": []},
    )


class BlockSTests(unittest.TestCase):
    def test_page_type_coverage(self) -> None:
        data = dataset({"/": rendered([node(["Organization"])]), "/solutions/a": rendered([node(["FAQPage"])]), "/other": rendered()})
        measurement = factors_s.s01(data)
        self.assertEqual(measurement.counts, (1, 2))
        self.assertEqual(set(measurement.affected), {BASE + "/solutions/a"})
        self.assertEqual(measurement.confidence_cap, "low")
        data.settings = {**SETTINGS, "page_type_schema_map_confirmed": True}
        self.assertEqual(factors_s.s01(data).confidence_cap, "medium")

    def test_faq_visibility(self) -> None:
        data = dataset({"/a": rendered([node(["FAQPage"])], [faq("Q1?", "A1", True, False), faq("Q2?", "A2")])})
        measurement = factors_s.s12(data)
        self.assertEqual(measurement.affected, {BASE + "/a": ["answer_not_visible"]})
        self.assertEqual(factors_s.s19(data).metrics["affected_count"], 1)
        self.assertEqual(factors_s.s19(data).metrics["analyzed_count"], 4)

    def test_faq_markup_without_visible_question(self) -> None:
        data = dataset({"/a": rendered([node(["FAQPage"])], [faq("Q?", "A", False, False)])})
        self.assertEqual(set(factors_s.s03(data).affected), {BASE + "/a"})

    def test_entity_encoding_is_not_a_javascript_change(self) -> None:
        page = rendered([node(["FAQPage"])], jsonld={"a": "Tom &amp; Jerry"})
        changed = rendered([node(["FAQPage"])], jsonld={"a": "Tom & Jerry"})
        changed["jsonld_sha256"] = "other"
        data = dataset({"/a": changed, "/b": rendered([node(["FAQPage"])], jsonld={"a": "x"})},
                       raw={BASE + "/a": page, BASE + "/b": rendered([node(["FAQPage"])], jsonld={"a": "y"})})
        measurement = factors_s.s18(data)
        self.assertEqual(set(measurement.affected), {BASE + "/b"})
        self.assertEqual(measurement.observed["graphs_identical_after_decoding_entities"], 1)

    def test_duplicate_questions(self) -> None:
        data = dataset({"/a": rendered([node(["FAQPage"]), node(["FAQPage"])], [faq("Q?", "A"), faq("Q?", "B")])})
        self.assertEqual(factors_s.s20(data).affected[BASE + "/a"], ["several_faq_page_nodes", "duplicate_question"])

    def test_missing_node_types_are_not_applicable_but_nodes_must_not_be_ignored(self) -> None:
        data = dataset({"/a": rendered([node(["FAQPage"])])})
        self.assertEqual(factors_s.s04(data).universe, set())
        data = dataset({"/a": rendered([node(["Organization"])])})
        with self.assertRaises(common.AnalysisError):
            factors_s.s04(data)

    def test_every_factor_builds_rows_that_match_the_catalog(self) -> None:
        data = dataset({"/": rendered([node(["FAQPage"])], [faq("Q?", "A")], breadcrumb=True)})
        tables = run_factors.analyse(data, sorted(factors_s.FACTORS))
        self.assertEqual(len(tables), 20)


if __name__ == "__main__":
    unittest.main()
