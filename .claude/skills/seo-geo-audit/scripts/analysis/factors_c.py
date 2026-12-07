#!/usr/bin/env python3
"""Block C: content quality. Methods: references/factor-methods-c.md.

Three kinds of method:
- rubric factors use reviewed judgments (`export_judgments_c<NN>.ndjson`) about pages whose text a reviewer read in full
  (`export_page_text.ndjson`, `export_page_review.ndjson`). The code checks that every excerpt occurs in the saved text,
  that every score below 1 has a reason, resolves the two dimensions that come from crawl data, and computes the metrics;
- prevalence factors are computed from the crawl data (titles, dates, images, duplicates) or from the saved texts;
- factors without a data basis are reported as not determined or not applicable.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from typing import Any, Callable
from urllib.parse import urlsplit

from analysis_common import AnalysisError, Dataset, Measurement, as_object, canonical_sha256, rate

SCORES = (0, 0.5, 1, None)
REVIEWER_NOTE = ("rubric judgments by a reviewer who read the saved page text; every excerpt occurs in that text; "
                 "one reason per judgment applies to each dimension scored below 1")
DEMAND_NOTE = "page demand is the Google Search Console impression total of the export; query text is not part of the export"
# SF readability class -> score of C26-R1. Specialist German text is often HARD in the Flesch based class, so only the two
# hardest classes lower the score.
READABILITY = {"VERY_EASY": 1, "EASY": 1, "FAIRLY_EASY": 1, "NORMAL": 1, "FAIRLY_HARD": 1, "HARD": 0.5, "VERY_HARD": 0}
EDITORIAL_KINDS = {"article", "news", "press", "case", "interview", "study", "guide", "project"}


def rendered(data: Dataset, url: str) -> dict[str, Any]:
    return data.html_rendered.get(url) or {}


def sf_record(data: Dataset, url: str) -> dict[str, Any]:
    return as_object(data.urls[url].get("source_record_json")) or {}


def is_indexable(data: Dataset, url: str) -> bool:
    return data.urls[url].get("indexability") == "Indexierbar"


def is_german(url: str) -> bool:
    path = urlsplit(url).path
    return path == "/de" or path.startswith("/de/")


def squash(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def reviewed(data: Dataset) -> dict[str, dict[str, Any]]:
    """Pages a reviewer read in full."""
    rows = {r["unit_id"]: r for r in data.export("page_review")}
    unknown = [u for u in rows if u not in data.urls or u not in data.html_rendered]
    if unknown:
        raise AnalysisError(f"page review for URLs outside the crawl: {unknown[:3]}")
    return rows


def page_texts(data: Dataset) -> dict[str, str]:
    texts = {r["normalized_page_url"]: r["text"] for r in data.export("page_text")}
    if set(texts) != set(reviewed(data)):
        raise AnalysisError("page text and page review must cover the same URLs")
    return texts


def scope_note(data: Dataset) -> str:
    return (f"{len(reviewed(data))} of {len(data.expected_ok())} HTML pages with status 200 were read (all pages of the critical "
            "clusters, indexable or not); the other pages were not read")


def critical(data: Dataset, urls: set[str] | dict[str, Any]) -> set[str]:
    return {u for u in urls if data.is_critical(u)}


# ---------------------------------------------------------------- rubric factors

def auto_breadcrumb(data: Dataset, url: str) -> tuple[float, str]:
    crumb = rendered(data, url).get("breadcrumb") or {}
    return (1, "") if crumb.get("visible") and crumb.get("link_count", 0) >= 1 else (0.5, "no visible breadcrumb on the page")


def auto_readability(data: Dataset, url: str) -> tuple[float | None, str]:
    value = sf_record(data, url).get("Lesbarkeit")
    if value is None:
        return None, ""
    if value not in READABILITY:
        raise AnalysisError(f"C26: unknown readability class {value!r}")
    return READABILITY[value], f"Screaming Frog readability class {value}"


AUTO: dict[tuple[str, str], Callable[[Dataset, str], tuple[float | None, str]]] = {
    ("C03", "C03-R4"): auto_breadcrumb, ("C26", "C26-R1"): auto_readability,
}


def band(score: float) -> str:
    return "pass" if score >= 80 else "warning" if score >= 50 else "fail"


def median(values: list[float]) -> float | None:
    ordered = sorted(values)
    mid = len(ordered) // 2
    return None if not ordered else ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def query_rows(data: Dataset) -> list[dict[str, Any]]:
    """Search Console rows by page and query (gsc MCP) that reach the impression threshold of the run."""
    minimum = data.settings["min_query_impressions"]
    return [r for r in data.export("gsc_page_query") if r["impressions"] >= minimum]


def query_pages(data: Dataset) -> set[str]:
    """Read pages with at least one such query. Fragment URLs count for their page."""
    pages = {r["page"].split("#")[0].rstrip("/") for r in query_rows(data)}
    return {u for u in reviewed(data) if u.rstrip("/") in pages}


def rubric(data: Dataset, factor_id: str, mode: str, grain: str) -> Measurement:
    """mode: judged = the reviewer decided which pages apply; all = every read page; german = every read page of the market."""
    review, texts = reviewed(data), page_texts(data)
    rows = {r["unit_id"]: r for r in data.export(f"judgments_{factor_id.lower()}")}
    universe = {"judged": lambda: set(rows), "all": lambda: set(review), "german": lambda: {u for u in review if is_german(u)},
                "mapped": lambda: query_pages(data)}[mode]()
    if set(rows) - universe:
        raise AnalysisError(f"{factor_id}: judgments for pages outside the universe: {sorted(set(rows) - universe)[:3]}")
    dimensions = [f"{factor_id}-R{i}" for i in range(1, 5)]
    scores: dict[str, float] = {}
    values: dict[str, dict[str, float | None]] = {}
    reasons_of: dict[str, dict[str, str]] = {}
    for url, row in rows.items():
        if squash(row["excerpt"]) not in squash(texts[url]):
            raise AnalysisError(f"{factor_id}: excerpt of {url} does not occur in the page text")
        if list(row["scores"]) != dimensions:
            raise AnalysisError(f"{factor_id}: {url} must score {dimensions}")
        resolved, reasons = {}, dict(row.get("reasons") or {})
        for dimension, value in row["scores"].items():
            if value == "auto":
                if (factor_id, dimension) not in AUTO:
                    raise AnalysisError(f"{factor_id}: {dimension} cannot be computed from crawl data")
                value, why = AUTO[(factor_id, dimension)](data, url)
                if value in (0, 0.5):
                    reasons[dimension] = why
            if value not in SCORES:
                raise AnalysisError(f"{factor_id}: score outside 0, 0.5, 1 or not applicable in {url}")
            if value in (0, 0.5) and not reasons.get(dimension):
                raise AnalysisError(f"{factor_id}: {url} {dimension} below 1 without a reason")
            resolved[dimension] = value
        applicable = [v for v in resolved.values() if v is not None]
        if not applicable:
            raise AnalysisError(f"{factor_id}: {url} has no applicable dimension")
        scores[url], values[url], reasons_of[url] = 100 * sum(applicable) / len(applicable), resolved, reasons
    weak = {u: [band(s)] + [d for d, v in values[u].items() if v in (0, 0.5)] for u, s in scores.items() if s < 80}
    fails = {u for u, r in weak.items() if r[0] == "fail"}
    ordered = list(scores.values())
    metrics = None
    if ordered:
        metrics = {"median_rubric_score": median(ordered), "fail_rate": rate(len(fails), len(scores)),
                   "warning_rate": rate(len(weak) - len(fails), len(scores)), "critical_fail_count": len(critical(data, fails))}
    indexable = [s for u, s in scores.items() if is_indexable(data, u)]
    dimension_means = {d: round(sum(v[d] for v in values.values() if v[d] is not None) / n, 3)
                       for d in dimensions if (n := sum(v[d] is not None for v in values.values()))}
    weakest = sorted(scores, key=lambda u: (scores[u], u))[:10]
    limitations = [REVIEWER_NOTE, scope_note(data)]
    if mode == "judged":
        limitations.append("applicability was decided by the reviewer: a page without a judgment for this factor does not apply")
    if factor_id == "C26":
        limitations.append("C26-R1 comes from the Screaming Frog readability class (Flesch based): HARD scores 0.5, VERY_HARD scores 0")
    extra: dict[str, Any] = {}
    if mode == "mapped":
        extra = {"queries": len({r["query"] for r in query_rows(data)}), "mapped_pages": len(universe),
                 "min_query_impressions": data.settings["min_query_impressions"],
                 "gsc_page_query_sha256": canonical_sha256(sorted(data.export("gsc_page_query"), key=lambda r: (r["page"], r["query"])))}
        limitations.append("the queries are Search Console rows by page and query of the past 12 months with at least the configured impressions; Google omits rare queries, and a page without such a query is not in the universe")
    if factor_id == "C25":
        limitations.append("only pages under /de/ are localized pages of the configured market; English pages are translations and are excluded")
    return Measurement(
        factor_id, "REN", grain, f"export_judgments_{factor_id.lower()}", universe, set(scores), weak, scope_type="snapshot",
        metrics=metrics, observed={
            "judged_units": len(scores), "universe_units": len(universe), "band_counts": dict(Counter(band(s) for s in ordered)),
            "dimension_means": dimension_means, "indexable_units": len(indexable), "median_indexable": median(indexable),
            "judgments_sha256": canonical_sha256(sorted(rows.values(), key=lambda r: r["unit_id"])), **extra,
            "weakest": [{"url": u, "score": round(scores[u], 1), "reasons": {d: reasons_of[u][d] for d in weak.get(u, [])[1:]}}
                        for u in weakest if u in weak],
        },
        limitations=limitations, confidence_cap="medium",
    )


def rubric_factory(factor_id: str, mode: str, grain: str) -> Callable[[Dataset], Measurement]:
    return lambda data: rubric(data, factor_id, mode, grain)


# ---------------------------------------------------------------- dates and freshness

def date_relevant(data: Dataset) -> dict[str, dict[str, Any]]:
    return {u: r for u, r in reviewed(data).items() if r["volatility"] in ("medium", "high")}


def dating_observed(data: Dataset, universe: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return {"volatility": dict(Counter(r["volatility"] for r in universe.values())),
            "with_visible_publication_date": sum(bool(r["published"]) for r in universe.values()),
            "with_overdue_statement": sum(bool(r["overdue"]) for r in universe.values()),
            "page_review_sha256": canonical_sha256(sorted(reviewed(data).values(), key=lambda r: r["unit_id"]))}


def overdue_measurement(data: Dataset, factor_id: str, universe: dict[str, dict[str, Any]], extra: dict[str, Any], limitations: list[str]) -> Measurement:
    affected = {u: ["stale_statement"] + ([] if r["published"] else ["no_visible_publication_date"]) for u, r in universe.items() if r["overdue"]}
    metrics = {"overdue_rate": rate(len(affected), len(universe)), "critical_overdue_count": len(critical(data, affected))} if universe else None
    return Measurement(
        factor_id, "REN", "date-relevant HTML URL", "export_page_review", set(universe), set(universe), affected, scope_type="snapshot",
        metrics=metrics, observed={**dating_observed(data, universe), **extra},
        limitations=[
            REVIEWER_NOTE.split(";")[0] + "; a page is overdue when its text states a deadline, date or plan that has passed or a status that is out of date",
            "the volatility class (low, medium, high) of each page is the reviewer's; pages of class medium or high are date relevant",
            scope_note(data), *limitations,
        ],
        confidence_cap="medium",
    )


def c19(data: Dataset) -> Measurement:
    return overdue_measurement(data, "C19", date_relevant(data), {}, [
        "the confirmed-critical count is not limited to pages with current demand; C29 relates overdue pages to demand"])


def gsc_impressions(data: Dataset) -> dict[str, float]:
    out: dict[str, float] = defaultdict(float)
    for row in data.export("gsc_pages"):
        url = row["page_url"]
        url = url if url in data.urls else url.rstrip("/")
        if url in data.urls:
            out[url] += float(row["impressions"] or 0)
    return out


def c29(data: Dataset) -> Measurement:
    demand = gsc_impressions(data)
    universe = {u: r for u, r in date_relevant(data).items() if demand.get(u, 0) > 0}
    return overdue_measurement(data, "C29", universe, {"date_relevant_pages": len(date_relevant(data)), "pages_with_demand": len(universe),
                                                       "impressions_of_overdue_pages": round(sum(demand[u] for u, r in universe.items() if r["overdue"]))},
                               [DEMAND_NOTE, "SISTRIX prompt matches were not used"])


# ---------------------------------------------------------------- crawl based prevalence factors

def indexable_pages(data: Dataset) -> set[str]:
    return {u for u in data.expected_ok() if is_indexable(data, u) and rendered(data, u).get("state") == "measured"}


def first_text(items: list[Any]) -> str:
    return squash((items[0].get("text") if isinstance(items[0], dict) else items[0]) or "") if items else ""


def c04(data: Dataset) -> Measurement:
    universe = indexable_pages(data)
    titles = {u: first_text(rendered(data, u).get("titles") or []) for u in universe}
    descriptions = {u: first_text(rendered(data, u).get("meta_description") or []) for u in universe}
    title_count, description_count = Counter(t for t in titles.values() if t), Counter(d for d in descriptions.values() if d)
    affected: dict[str, list[str]] = {}
    for url in universe:
        reasons = []
        if not titles[url]:
            reasons.append("missing_title")
        elif title_count[titles[url]] > 1:
            reasons.append("duplicate_title")
        if (rendered(data, url).get("title_count") or 0) > 1:
            reasons.append("several_titles")
        if not descriptions[url]:
            reasons.append("missing_description")
        elif description_count[descriptions[url]] > 1:
            reasons.append("duplicate_description")
        if (data.parity.get(url) or {}).get("title", {}).get("affected"):
            reasons.append("title_differs_raw_rendered")
        raw = data.html_raw.get(url) or {}
        if raw.get("state", "measured") == "measured" and first_text(raw.get("meta_description") or []) != descriptions[url]:
            reasons.append("description_differs_raw_rendered")
        if reasons:
            affected[url] = reasons
    return Measurement(
        "C04", "REN", "indexable HTML URL", "geo_html_rendered.titles and meta_description, geo_html_parity.title", universe, set(universe), affected,
        observed={"pages_in_universe": len(universe)},
        limitations=["unique, matching and clear titles are checked by the mechanical rules missing, duplicate, several and raw/rendered difference; "
                     "whether a title matches the search intent was not judged", "GSC query text is not part of the export"],
        confidence_cap="medium",
    )


def c17(data: Dataset) -> Measurement:
    universe = {u for u, r in reviewed(data).items() if r["kind"] in EDITORIAL_KINDS}
    affected = {}
    for url in universe:
        page = rendered(data, url)
        in_markup = any("author" in {k.casefold() for k in n["keys"]} for n in page.get("jsonld_nodes") or [])
        if not (page.get("author_blocks") or page.get("author_links_isolated") or in_markup):
            affected[url] = ["no_author_marker"]
    return Measurement(
        "C17", "REN", "editorial HTML URL", "geo_html_rendered.author_blocks and jsonld_nodes", universe, set(universe), affected,
        observed={"kinds": dict(Counter(reviewed(data)[u]["kind"] for u in universe)), "page_review_sha256": canonical_sha256(sorted(reviewed(data).values(), key=lambda r: r["unit_id"]))},
        limitations=["markers searched: author blocks, author links and the author property of JSON-LD; a byline written as plain text is not detected",
                     "press contacts and named quote givers are not authors", "editorial pages are those the reviewer typed as article, news, press, case, interview, study, guide or project", scope_note(data)],
        confidence_cap="medium",
    )


def c27(data: Dataset) -> Measurement:
    universe = {u for u in indexable_pages(data) if (rendered(data, u).get("image_count") or 0) > 0}
    affected = {u: ["image_without_alt_attribute"] for u in universe if (rendered(data, u).get("images_without_alt") or 0) > 0}
    return Measurement(
        "C27", "REN", "indexable HTML URL with images", "geo_html_rendered.image_count and images_without_alt", universe, set(universe), affected,
        observed={"images": sum(rendered(data, u)["image_count"] for u in universe), "images_without_alt": sum(rendered(data, u)["images_without_alt"] or 0 for u in universe),
                  "images_with_empty_alt": sum(rendered(data, u).get("images_empty_alt") or 0 for u in universe)},
        limitations=["only a missing alt attribute counts; an empty alt (decorative image) is valid and the meaning of the alt text was not judged",
                     "video and PSI findings on media were not used"],
        confidence_cap="medium",
    )


def c28(data: Dataset) -> Measurement:
    universe = indexable_pages(data)
    minimum = data.settings["min_main_content_words"]
    hashes = Counter(data.urls[u].get("content_hash") for u in universe if data.urls[u].get("content_hash"))
    affected = {}
    for url in universe:
        reasons = []
        if (rendered(data, url).get("word_count") or 0) < minimum:
            reasons.append("thin_main_content")
        if hashes.get(data.urls[url].get("content_hash"), 0) > 1:
            reasons.append("identical_content_hash")
        if (sf_record(data, url).get("Anzahl der Nahduplikate") or 0) > 0:
            reasons.append("near_duplicate")
        if reasons:
            affected[url] = reasons
    return Measurement(
        "C28", "SF", "indexable HTML URL", "geo_html_rendered.word_count, urls.content_hash, SF near-duplicate count", universe, set(universe), affected,
        observed={"minimum_main_content_words": minimum}, confidence_cap="medium",
        limitations=["template pages with near-identical text and different dates are only found when the content hash or the SF near-duplicate value shows them"],
    )


# ---------------------------------------------------------------- consistency of repeated facts (C23)

SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")


def family_values(family: dict[str, Any], sentence: str) -> set[str]:
    """Values one fact family finds in a sentence. A family is configured, not coded: see factor-methods-c.md."""
    if not all(re.search(p, sentence, re.I) for p in family.get("sentence_must_match", [])):
        return set()
    if any(re.search(p, sentence, re.I) for p in family.get("sentence_must_not_match", [])):
        return set()
    found = set()
    for pattern in family["values"]:
        for m in re.finditer(pattern["regex"], sentence, re.I):
            value = pattern["value"].format(*[m.group(0), *m.groups()])
            found.add(value.lower() if pattern.get("lower") else value)
    return found


def c23(data: Dataset) -> Measurement:
    families = data.settings["consistency_fact_families"]
    pages_of: dict[str, dict[str, set[str]]] = {f["id"]: defaultdict(set) for f in families}
    for url, text in page_texts(data).items():
        number = reviewed(data)[url]["page_no"]
        for sentence in SENTENCE.split(text):
            for family in families:
                for value in family_values(family, sentence):
                    pages_of[family["id"]][value].add(number)
    universe, affected, detail = set(), {}, {}
    for family in families:
        values = pages_of[family["id"]]
        if len(set().union(*values.values()) if values else ()) < 2:
            continue
        universe.add(family["id"])
        detail[family["id"]] = {"label": family["label"], "values": {v: sorted(p) for v, p in sorted(values.items())}}
        if len(values) > 1:
            affected[family["id"]] = ["divergent_values"]
    return Measurement(
        "C23", "REN", "fact family stated on at least two pages", "export_page_text, fact families of the run settings", universe, set(universe), affected,
        url_units=False, scope_type="snapshot", observed={"families": detail, "families_configured": len(families)},
        limitations=["only the configured fact families were extracted by pattern; a family set made of observed conflicts plus control families gives no site-wide rate",
                     "a family counts as divergent when two pages state different values for it, whatever the year or product variant", scope_note(data)],
        confidence_cap="low",
    )


# ---------------------------------------------------------------- not determined and not applicable

def undetermined(factor_id: str, universe: set[str], grain: str, locator: str, reason: str, *, url_units: bool = True) -> Measurement:
    return Measurement(factor_id, "REN", grain, locator, universe, set(), {}, url_units=url_units, scope_type="snapshot",
                       observed={"reason": reason}, limitations=[reason])


def c13(data: Dataset) -> Measurement:
    urls = {u for u, r in reviewed(data).items() if r["kind"] in ("product", "solution")}
    return undetermined("C13", urls, "commercial URL mapped to a competitor comparison", "none",
                        "no mapping of competitor comparisons to pages exists; the competitor answers of block B carry no URL")


def c22(data: Dataset) -> Measurement:
    """One judgment for the whole site, made on the imprint, contact, privacy, terms, support, accessibility and complaint pages."""
    rows = data.exports.get("judgments_c22")
    pages = {r["normalized_page_url"]: r for r in data.exports.get("site_pages") or []}
    if not rows or not pages:
        return undetermined("C22", {"site"}, "site-level surface", "none",
                            "the site-level legal, contact and policy pages were not read (no export_site_pages and no judgment)", url_units=False)
    if len(rows) != 1 or rows[0]["unit_id"] != "site":
        raise AnalysisError("C22: exactly one judgment for the unit 'site' is expected")
    row, dimensions = rows[0], [f"C22-R{i}" for i in range(1, 5)]
    if list(row["scores"]) != dimensions or any(v not in SCORES for v in row["scores"].values()):
        raise AnalysisError(f"C22: scores must cover {dimensions} with 0, 0.5, 1 or null")
    unknown = [u for u in pages if u not in data.urls]
    if unknown:
        raise AnalysisError(f"C22: site pages outside the crawl: {unknown[:3]}")
    for dimension, value in row["scores"].items():
        if value in (0, 0.5) and not (row.get("reasons") or {}).get(dimension):
            raise AnalysisError(f"C22: {dimension} below 1 without a reason")
        for item in (row.get("evidence") or {}).get(dimension, []):
            if item["url"] not in pages or squash(item["excerpt"]) not in squash(pages[item["url"]]["text"]):
                raise AnalysisError(f"C22: excerpt of {dimension} does not occur in the text of {item['url']}")
        if not (row.get("evidence") or {}).get(dimension):
            raise AnalysisError(f"C22: {dimension} has no excerpt")
    applicable = [v for v in row["scores"].values() if v is not None]
    if not applicable:
        raise AnalysisError("C22: no applicable dimension")
    score = 100 * sum(applicable) / len(applicable)
    weak = {"site": [band(score)] + [d for d, v in row["scores"].items() if v in (0, 0.5)]} if score < 80 else {}
    metrics = {"median_rubric_score": score, "fail_rate": float(score < 50), "warning_rate": float(50 <= score < 80), "critical_fail_count": 0}
    return Measurement(
        "C22", "REN", "site-level surface", "export_site_pages and export_judgments_c22", {"site"}, {"site"}, weak, url_units=False, metrics=metrics,
        scope_type="snapshot", confidence_cap="medium",
        observed={"score": round(score, 1), "pages": {u: r["role"] for u, r in pages.items()}, "scores": row["scores"], "reasons": row.get("reasons") or {},
                  "judgments_sha256": canonical_sha256(row)},
        limitations=[REVIEWER_NOTE.split(";")[0] + "; the site-level legal, contact and policy pages of export_site_pages were read",
                     "the site is one unit, so the fail and warning rates are 0 or 1"],
    )


def c24(data: Dataset) -> Measurement:
    return undetermined("C24", {"site"}, "site-level brand truth category", "none",
                        "the audit configuration declares no site-declared brand truth set", url_units=False)


def c18(data: Dataset) -> Measurement:
    profiles = [u for u in reviewed(data) if rendered(data, u).get("author_blocks")]
    if profiles:
        raise AnalysisError("C18: author blocks exist but no scoring method is implemented")
    return Measurement("C18", "REN", "identified author or editor profile", "geo_html_rendered.author_blocks", set(), set(), {}, url_units=False,
                       observed={"author_blocks": 0}, limitations=["no page names an author or editor, so no profile exists to assess; see C17"])


FACTORS: dict[str, Callable[[Dataset], Measurement]] = {
    "C01": rubric_factory("C01", "mapped", "read HTML URL with Search Console queries"), "C02": rubric_factory("C02", "judged", "question- or task-intent HTML URL"),
    "C03": rubric_factory("C03", "all", "HTML URL"), "C04": c04,
    "C05": rubric_factory("C05", "mapped", "read HTML URL with Search Console queries"),
    "C06": rubric_factory("C06", "judged", "HTML URL that introduces terms"),
    "C07": rubric_factory("C07", "judged", "HTML URL with material facts"),
    "C08": rubric_factory("C08", "judged", "HTML URL with comparison intent"),
    "C09": rubric_factory("C09", "judged", "HTML URL that describes a process"),
    "C10": rubric_factory("C10", "judged", "HTML URL with question intent"),
    "C11": rubric_factory("C11", "judged", "brand, organization, product or service HTML URL"),
    "C12": rubric_factory("C12", "judged", "commercial product or service HTML URL"),
    "C13": c13, "C14": rubric_factory("C14", "judged", "HTML URL with claims about price, eligibility, terms or risk"),
    "C17": c17, "C18": c18, "C19": c19,
    "C20": rubric_factory("C20", "judged", "HTML URL with material factual claims"),
    "C21": rubric_factory("C21", "judged", "editorial, advisory or case HTML URL"),
    "C22": c22, "C23": c23, "C24": c24,
    "C25": rubric_factory("C25", "german", "localized HTML URL of the configured market"),
    "C26": rubric_factory("C26", "all", "HTML URL with readable main text"),
    "C27": c27, "C28": c28, "C29": c29,
}
