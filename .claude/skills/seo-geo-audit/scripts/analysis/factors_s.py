#!/usr/bin/env python3
"""Block S: structured data. Methods: references/factor-methods-s.md.

Measures only what the saved markup contains. A node type that does not occur gives an empty universe
(not applicable by the scoring policy); its absence is covered by S01, which compares the markup with the
configured page types.
"""

from __future__ import annotations

import html as entities
import json
import re
from collections import Counter, defaultdict
from typing import Any, Callable

from analysis_common import AnalysisError, Dataset, Measurement, as_object, rate

PAGE_TYPE_NOTE = ("the page type to schema type mapping is an audit proposal that no one has confirmed; "
                  "change it in the run settings")


def rendered(data: Dataset, url: str) -> dict[str, Any]:
    return data.html_rendered.get(url) or {}


def pages(data: Dataset) -> set[str]:
    return {u for u in data.expected_ok() if rendered(data, u).get("state") == "measured"}


def nodes_of(data: Dataset, url: str) -> list[dict[str, Any]]:
    return rendered(data, url).get("jsonld_nodes") or []


def types_on(data: Dataset, url: str) -> set[str]:
    return {t.casefold() for node in nodes_of(data, url) for t in node["types"]}


def sd_rows(data: Dataset) -> dict[str, dict[str, Any]]:
    return {r["Adresse"]: r for r in data.export("sd_all")}


def unit_measurement(data: Dataset, factor_id: str, source: str, grain: str, locator: str, universe: set[str], analyzed: set[str],
                     affected: dict[str, list[str]], observed: dict[str, Any], limitations: list[str], **extra: Any) -> Measurement:
    return Measurement(factor_id, source, grain, locator, universe, analyzed, affected, observed=observed,
                       limitations=limitations, **extra)


def s01(data: Dataset) -> Measurement:
    rules = data.settings["page_type_schema_map"]
    confirmed = bool(data.settings.get("page_type_schema_map_confirmed"))
    scope: dict[str, dict[str, Any]] = {}
    for url in pages(data):
        path = re.sub(r"^https?://[^/]+", "", url).split("?")[0]
        for rule in rules:
            if any(re.search(p, path) for p in rule["patterns"]):
                scope[url] = rule
                break
    affected = {}
    for url, rule in scope.items():
        if not types_on(data, url) & {t.casefold() for t in rule["types"]}:
            affected[url] = [f"no_{'_or_'.join(rule['types'])}"]
    covered = len(scope) - len(affected)
    per_rule = Counter(r["name"] for r in scope.values())
    return Measurement(
        "S01", "REN", "HTML URL of a mapped page type", "geo_html_rendered.jsonld_nodes", set(scope), set(scope), affected,
        metrics={"target_coverage_rate": rate(covered, len(scope))} if scope else None, counts=(covered, len(scope)),
        observed={"page_types": dict(per_rule), "urls_with_any_json_ld": sum(bool(nodes_of(data, u)) for u in pages(data)),
                  "json_ld_types_found": dict(Counter(t for u in pages(data) for t in {x["types"][0] for x in nodes_of(data, u) if x["types"]})),
                  "microdata_urls": len(data.export("sd_microdata")), "rdfa_urls": len(data.export("sd_rdfa")),
                  "rules": [{"name": r["name"], "types": r["types"]} for r in rules]},
        limitations=([] if confirmed else [PAGE_TYPE_NOTE]) + ["JSON-LD, Microdata and RDFa were checked"],
        confidence_cap="medium" if confirmed else "low",
    )


def s02(data: Dataset) -> Measurement:
    sd = sd_rows(data)
    universe = {u for u in pages(data) if nodes_of(data, u) or (sd.get(u) or {}).get("Typen insgesamt")}
    affected = {}
    for url in universe:
        row, reasons = sd.get(url) or {}, []
        if row.get("Fehler"):
            reasons.append("validation_errors")
        if row.get("Warnungen"):
            reasons.append("validation_warnings")
        if row.get("Rich-Result-Fehler"):
            reasons.append("rich_result_errors")
        if row.get("Rich-Result-Warnungen"):
            reasons.append("rich_result_warnings")
        if rendered(data, url).get("jsonld_parse_errors"):
            reasons.append("json_ld_syntax_error")
        if any(not (q["name"] and q["has_answer"]) for q in rendered(data, url).get("faq_items") or []):
            reasons.append("faq_item_without_name_or_answer")
        if reasons:
            affected[url] = reasons
    return unit_measurement(
        data, "S02", "SF", "URL with structured data", "Screaming Frog structured data validation and JSON-LD syntax", universe, set(universe), affected,
        {"urls_in_universe": len(universe), "sf_rows": len(sd)},
        ["validation by the Screaming Frog validators; recommended properties are included when they raise warnings"], confidence_cap="medium",
    )


def faq_pages(data: Dataset) -> set[str]:
    return {u for u in pages(data) if rendered(data, u).get("faq_items")}


def s03(data: Dataset) -> Measurement:
    universe = {u for u in pages(data) if nodes_of(data, u)}
    affected = {}
    for url in universe:
        items = rendered(data, url).get("faq_items") or []
        if "faqpage" in types_on(data, url) and not any(q["name_visible"] for q in items):
            affected[url] = ["faq_markup_without_a_visible_question"]
    return unit_measurement(
        data, "S03", "REN", "URL with structured data", "geo_html_rendered.jsonld_nodes and visible text", universe, set(universe), affected,
        {"types_found": dict(Counter(t for u in universe for t in types_on(data, u)))},
        ["a FAQPage type fits a page that shows at least one of the marked questions"], confidence_cap="medium",
    )


def empty_universe(data: Dataset, factor_id: str, types: set[str], note: str, count_urls: str | None = None) -> Measurement:
    found = [(u, n) for u in pages(data) for n in nodes_of(data, u) if {t.casefold() for t in n["types"]} & types]
    if found:
        raise AnalysisError(f"{factor_id}: nodes of {sorted(types)} exist but no scoring method is implemented")
    return Measurement(factor_id, "REN", "entity node", "geo_html_rendered.jsonld_nodes", set(), set(), {}, url_units=False,
                       observed={"nodes_of_the_types": 0, "types_searched": sorted(types), "note": note},
                       limitations=[f"no {'/'.join(sorted(types))} node exists in the markup of any page; whether a page type should "
                                    "carry one is covered by S01"])


def s04(data: Dataset) -> Measurement: return empty_universe(data, "S04", {"organization", "corporation", "governmentorganization"}, "Organization")
def s05(data: Dataset) -> Measurement: return empty_universe(data, "S05", {"website"}, "WebSite")
def s06(data: Dataset) -> Measurement: return empty_universe(data, "S06", {"webpage", "article", "newsarticle", "blogposting"}, "WebPage and Article")
def s07(data: Dataset) -> Measurement: return empty_universe(data, "S07", {"product", "offer"}, "Product and Offer")
def s08(data: Dataset) -> Measurement: return empty_universe(data, "S08", {"service"}, "Service")
def s09(data: Dataset) -> Measurement: return empty_universe(data, "S09", {"localbusiness"}, "LocalBusiness")
def s10(data: Dataset) -> Measurement: return empty_universe(data, "S10", {"person"}, "Person")
def s13(data: Dataset) -> Measurement: return empty_universe(data, "S13", {"review", "aggregaterating"}, "Review and AggregateRating")
def s17(data: Dataset) -> Measurement: return empty_universe(data, "S17", {"imageobject", "videoobject"}, "ImageObject and VideoObject")


def s14(data: Dataset) -> Measurement:
    with_identity = [(u, n) for u in pages(data) for n in nodes_of(data, u) if n["id"] or "sameAs" in n["keys"]]
    if with_identity:
        raise AnalysisError("S14: entity nodes with identifiers exist but no scoring method is implemented")
    return Measurement("S14", "REN", "entity node", "geo_html_rendered.jsonld_nodes", set(), set(), {}, url_units=False,
                       observed={"nodes_with_id_or_sameas": 0},
                       limitations=["no node carries an @id or sameAs value"])


def s15(data: Dataset) -> Measurement:
    structured = [u for u in pages(data) for n in nodes_of(data, u) if {"author", "publisher", "datepublished", "datemodified"} & {k.casefold() for k in n["keys"]}]
    if structured:
        raise AnalysisError("S15: author or date properties exist but no comparison method is implemented")
    return Measurement("S15", "REN", "authored URL with structured and visible values", "geo_html_rendered.jsonld_nodes", set(), set(), {},
                       observed={"nodes_with_author_publisher_or_date": 0},
                       limitations=["no structured author, publisher or date value exists to compare with the visible page"])


def s16(data: Dataset) -> Measurement:
    structured = [u for u in pages(data) for n in nodes_of(data, u) if {"offers", "price", "pricecurrency", "availability"} & {k.casefold() for k in n["keys"]}]
    if structured:
        raise AnalysisError("S16: offer properties exist but no comparison method is implemented")
    return Measurement("S16", "REN", "URL with structured and visible offer", "geo_html_rendered.jsonld_nodes", set(), set(), {},
                       observed={"nodes_with_offer_properties": 0},
                       limitations=["no structured offer exists to compare with the visible page"])


def s11(data: Dataset) -> Measurement:
    universe = {u for u in pages(data) if data.urls[u]["indexability"] in ("Indexierbar", "Indexable")}
    visible = {u for u in universe if (rendered(data, u).get("breadcrumb") or {}).get("visible")}
    marked = {u for u in universe if "breadcrumblist" in types_on(data, u)}
    return Measurement(
        "S11", "REN", "indexable HTML URL with a trail", "visible breadcrumb elements and BreadcrumbList nodes", visible | marked, marked, {},
        observed={"urls_with_visible_trail": len(visible), "urls_with_breadcrumb_markup": len(marked), "indexable_urls": len(universe)},
        limitations=["no BreadcrumbList markup exists, so completeness, order and URLs of a marked-up trail cannot be checked; "
                     "whether a trail needs markup is covered by S01 only for the configured page types"],
    )


def s12(data: Dataset) -> Measurement:
    universe = faq_pages(data)
    affected = {}
    for url in universe:
        reasons = set()
        for q in rendered(data, url)["faq_items"]:
            if not (q["name"] and q["has_answer"]):
                reasons.add("incomplete_question")
            if not q["name_visible"]:
                reasons.add("question_not_visible")
            if not q["answer_visible"]:
                reasons.add("answer_not_visible")
        if reasons:
            affected[url] = sorted(reasons)
    items = [q for u in universe for q in rendered(data, u)["faq_items"]]
    return unit_measurement(
        data, "S12", "REN", "URL with FAQPage markup", "geo_html_rendered.faq_items", universe, set(universe), affected,
        {"faq_items": len(items), "items_not_fully_visible": sum(not (q["name_visible"] and q["answer_visible"]) for q in items),
         "urls_with_visible_faq_or_accordion_but_no_markup": "not measured"},
        ["answers are matched by their first 120 characters in the visible text",
         "pages with a visible FAQ and no markup are not part of the universe"], confidence_cap="medium",
    )


def normalise_strings(value: Any) -> Any:
    if isinstance(value, str):
        text = value
        for _ in range(3):
            decoded = entities.unescape(text)
            if decoded == text:
                break
            text = decoded
        return " ".join(text.replace(" ", " ").split())
    if isinstance(value, list):
        return [normalise_strings(v) for v in value]
    if isinstance(value, dict):
        return {k: normalise_strings(v) for k, v in value.items()}
    return value


def s18(data: Dataset) -> Measurement:
    raw, ren = data.html_raw, data.html_rendered
    universe = {u for u in pages(data) if (raw.get(u) or {}).get("jsonld_blocks") or (rendered(data, u).get("jsonld_blocks"))}
    affected, serialization = {}, 0
    for url in universe:
        a, b = raw.get(url) or {}, ren.get(url) or {}
        if a.get("jsonld_sha256") == b.get("jsonld_sha256"):
            continue
        if json.dumps(normalise_strings(a.get("jsonld")), sort_keys=True) == json.dumps(normalise_strings(b.get("jsonld")), sort_keys=True):
            serialization += 1
            continue
        reasons = []
        if not a.get("jsonld_blocks"):
            reasons.append("added_by_javascript")
        elif not b.get("jsonld_blocks"):
            reasons.append("removed_by_javascript")
        else:
            reasons.append("changed_by_javascript")
        affected[url] = reasons
    return unit_measurement(
        data, "S18", "REN", "URL with a structured data graph", "geo_html_raw and geo_html_rendered jsonld", universe, set(universe), affected,
        {"graphs_identical_after_decoding_entities": serialization,
         "graphs_byte_identical": len(universe) - serialization - len(affected)},
        ["strings are compared after decoding HTML entities: the rendered copy escapes the ampersand of entities inside JSON-LD, "
         "which is a serialization difference, not a change by JavaScript"], confidence_cap="medium",
    )


def s19(data: Dataset) -> Measurement:
    units, affected, critical_units = set(), {}, set()
    for url in faq_pages(data):
        for index, q in enumerate(rendered(data, url)["faq_items"], 1):
            for prop, visible in (("name", q["name_visible"]), ("acceptedAnswer", q["answer_visible"])):
                unit = f"{url}#q{index}.{prop}"
                units.add(unit)
                if data.is_critical(url):
                    critical_units.add(unit)
                if not visible:
                    affected[unit] = [f"{prop}_not_in_visible_text"]
    hit = critical_units & set(affected)
    return Measurement(
        "S19", "REN", "structured property", "geo_html_rendered.faq_items", units, set(units), affected, url_units=False,
        metrics={"affected_count": len(affected), "analyzed_count": len(units), "issue_rate": rate(len(affected), len(units)),
                 "critical_affected_count": len(hit), "critical_issue_rate": rate(len(hit), len(critical_units)) or 0.0},
        observed={"pages": len(faq_pages(data)), "examples": sorted(affected)[:3]},
        limitations=["the material claims checked are FAQPage questions and answers",
                     "a question is visible when its text occurs in the visible page text; an answer when its first 120 characters do"],
        confidence_cap="medium",
    )


def s20(data: Dataset) -> Measurement:
    units, affected = set(), {}
    for url in pages(data):
        nodes = nodes_of(data, url)
        if not nodes:
            continue
        units.add(url)
        reasons = []
        if sum("FAQPage" in n["types"] for n in nodes) > 1:
            reasons.append("several_faq_page_nodes")
        names = [q["name"] for q in rendered(data, url).get("faq_items") or []]
        if len(names) != len(set(names)):
            reasons.append("duplicate_question")
        ids = [n["id"] for n in nodes if n["id"]]
        if len(ids) != len(set(ids)):
            reasons.append("duplicate_entity_id")
        if reasons:
            affected[url] = reasons
    return unit_measurement(
        data, "S20", "REN", "URL with an entity graph", "geo_html_rendered.jsonld_nodes", units, set(units), affected,
        {"urls_with_graph": len(units)}, ["no entity has an @id, so conflicts between ids cannot occur"], confidence_cap="medium",
    )


FACTORS: dict[str, Callable[[Dataset], Measurement]] = {
    "S01": s01, "S02": s02, "S03": s03, "S04": s04, "S05": s05, "S06": s06, "S07": s07, "S08": s08, "S09": s09, "S10": s10,
    "S11": s11, "S12": s12, "S13": s13, "S14": s14, "S15": s15, "S16": s16, "S17": s17, "S18": s18, "S19": s19, "S20": s20,
}
