#!/usr/bin/env python3
"""Technical factors (block T). The predicates are documented in references/factor-methods-t.md."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Callable
from urllib.parse import parse_qsl, urlsplit

from analysis_common import AnalysisError, Dataset, Measurement, as_object, rate

INDEXABLE = {"Indexierbar", "Indexable"}
BLOCKING_DIRECTIVES = ("noindex", "none", "nosnippet", "max-snippet:0")


def record(data: Dataset, url: str) -> dict[str, Any]:
    return as_object(data.urls[url].get("source_record_json")) or {}


def directives(data: Dataset, url: str) -> set[str]:
    row, source = data.urls[url], record(data, url)
    values = [row.get("robots_directives"), source.get("X-Robots-Tag 1")]
    rendered = data.html_rendered.get(url, {})
    values += rendered.get("meta_robots") or []
    return {part.strip().lower().replace(" ", "") for value in values if value for part in value.split(",")}


def canonical_state(data: Dataset, url: str) -> str:
    target = data.urls[url].get("canonical_url")
    if not target:
        return "missing"
    if target == url:
        return "self"
    host = target.split("/")[2] if "//" in target else ""
    own = url.split("/")[2]
    return f"points_to_other_host:{host}" if host and host != own else "points_to_other_url"


def t02(data: Dataset) -> Measurement:
    universe = data.expected_indexable()
    statuses: dict[str, int] = defaultdict(int)
    affected = {}
    for url in universe:
        code = data.urls[url]["status_code"] or 0
        statuses[f"{code // 100}xx" if code else "no_response"] += 1
        if not code or code >= 400:
            affected[url] = [f"status_{code or 'no_response'}"]
    unlabelled = [u for u in affected if not (data.clusters.get(u) or {}).get("semantic_label")]
    limitations = []
    if unlabelled:
        limitations.append(
            f"{len(unlabelled)} of {len(affected)} affected URLs have no content cluster; "
            "the critical-cluster values do not cover them"
        )
    return Measurement("T02", "SF", "expected-indexable internal HTML URL", "geo_sf_urls.status_code",
                       universe, set(universe), affected, observed={"status_classes": dict(sorted(statuses.items()))},
                       limitations=limitations, confidence_cap="medium" if unlabelled else "high")


def t04(data: Dataset) -> Measurement:
    categories = set(data.settings["retrieval_agent_categories"])
    universe, affected = set(), {}
    for agent in data.agents:
        detail = agent.get("additional_blocking_result") or ""
        category = detail.split("category ", 1)[1].split(";")[0] if "category " in detail else ""
        if category not in categories:
            continue
        name = agent["agent_name"]
        universe.add(name)
        reasons = []
        if "disallow" in (agent.get("robots_result") or "").lower() or "blocked" in (agent.get("robots_result") or "").lower():
            reasons.append("blocked_by_robots")
        if not str(agent["result_status"]).startswith("2"):
            reasons.append(f"http_{agent['result_status']}")
        if reasons:
            affected[name] = reasons
    return Measurement("T04", "DJ", "AI agent", "geo_dejan_agents", universe, set(universe), affected,
                       scope_type="snapshot", url_units=False, observed={"categories": sorted(categories)},
                       limitations=["access configuration test of the start page, not observed bot visits",
                                    "critical cluster metrics do not apply to agents and are zero"])


def t05(data: Dataset) -> Measurement:
    universe = data.expected_ok()
    affected = {}
    for url in universe:
        found = directives(data, url)
        reasons = [f"directive_{name}" for name in BLOCKING_DIRECTIVES if name in found]
        if ("noindex" in found or "none" in found) and canonical_state(data, url) not in ("self", "missing"):
            reasons.append("noindex_conflicts_with_canonical")
        if data.parity.get(url, {}).get("meta_robots", {}).get("affected"):
            reasons.append("meta_robots_differs_between_raw_and_rendered")
        if reasons:
            affected[url] = reasons
    return Measurement("T05", "SF", "expected-indexable HTML URL with status 200", "geo_sf_urls robots fields and rendered meta robots",
                       universe, set(universe), affected)


def t06(data: Dataset) -> Measurement:
    universe = data.expected_ok()
    affected = {
        url: [(data.urls[url].get("indexability_status") or "reason_not_reported")]
        for url in universe if data.urls[url]["indexability"] not in INDEXABLE
    }
    return Measurement("T06", "SF", "expected-indexable HTML URL with status 200", "geo_sf_urls.indexability",
                       universe, set(universe), affected)


def t09(data: Dataset) -> Measurement:
    universe = data.expected_ok()
    affected = {}
    states: dict[str, int] = defaultdict(int)
    for url in universe:
        state = canonical_state(data, url)
        states[state] += 1
        reasons = [] if state == "self" else [state]
        target = data.urls[url].get("canonical_url")
        if state not in ("self", "missing") and target in data.urls:
            row = data.urls[target]
            if row["status_code"] != 200:
                reasons.append("internal_target_not_200")
            elif row["indexability"] not in INDEXABLE:
                reasons.append("internal_target_not_indexable")
        if data.parity.get(url, {}).get("canonical", {}).get("affected"):
            reasons.append("canonical_differs_between_raw_and_rendered")
        if reasons:
            affected[url] = reasons
    return Measurement("T09", "SF", "expected-indexable HTML URL with status 200", "geo_sf_urls.canonical_url",
                       universe, set(universe), affected, observed={"canonical_states": dict(sorted(states.items()))},
                       limitations=["status of canonical targets on other hosts is not part of this measurement"])


def t10(data: Dataset) -> Measurement:
    universe = data.expected_ok()
    analyzed = universe & set(data.inspection)
    affected = {}
    for url in analyzed:
        row = data.inspection[url]
        reasons = []
        if row.get("verdict") not in data.settings["indexed_verdicts"]:
            reasons.append(f"verdict_{row.get('verdict')}")
        google = row.get("google_canonical")
        if google and google != url:
            reasons.append("google_selected_another_canonical")
        if reasons:
            affected[url] = reasons
    return Measurement("T10", "GSC-UI", "inspected URL", "geo_gsc_url_inspection", universe, analyzed, affected,
                       scope_type="diagnostic_sample",
                       limitations=["only inspections stored in the saved crawl; not a deterministic full inspection"])


def t12(data: Dataset) -> Measurement:
    universe = data.expected_ok()
    analyzed = {u for u in universe if data.urls[u].get("crawl_depth") is not None}
    limit = data.settings["max_crawl_depth"]
    affected = {u: [f"depth_{data.urls[u]['crawl_depth']}"] for u in analyzed if data.urls[u]["crawl_depth"] > limit}
    depths: dict[str, int] = defaultdict(int)
    for url in analyzed:
        depths[str(data.urls[url]["crawl_depth"])] += 1
    return Measurement("T12", "SF", "expected-indexable HTML URL with status 200", "geo_sf_urls.crawl_depth",
                       universe, analyzed, affected, observed={"max_depth_allowed": limit, "depth_distribution": dict(depths)})


def t15(data: Dataset) -> Measurement:
    universe = data.expected_ok()
    analyzed = {u for u in universe if data.html_rendered.get(u, {}).get("state") == "measured"}
    minimum = data.settings["min_main_content_words"]
    affected = {}
    for url in analyzed:
        page = data.html_rendered[url]
        reasons = []
        if page["word_count"] < minimum:
            reasons.append("main_content_below_minimum")
        if not any(item["text"] for item in page["titles"]):
            reasons.append("title_missing")
        if not any(item["text"] for item in page["h1"]):
            reasons.append("h1_missing_in_main")
        if reasons:
            affected[url] = reasons
    return Measurement("T15", "REN", "rendered HTML URL", "geo_html_rendered.extracted_fields_json",
                       universe, analyzed, affected, observed={"min_main_content_words": minimum})


def paired(data: Dataset) -> tuple[set[str], set[str]]:
    universe = data.expected_ok()
    analyzed = {
        u for u in universe
        if data.parity.get(u, {}).get("main_text", {}).get("comparison_status") not in (None, "not_comparable")
    }
    return universe, analyzed


def t16(data: Dataset) -> Measurement:
    universe, analyzed = paired(data)
    minimum = data.settings["min_raw_text_share"]
    affected = {}
    shares = []
    for url in analyzed:
        parity = data.parity[url]
        share = parity["main_text"].get("metric_value")
        reasons = []
        if share is not None:
            shares.append(share)
            if share < minimum:
                reasons.append("main_text_depends_on_javascript")
        for dimension in ("h1", "headings"):
            if parity.get(dimension, {}).get("comparison_status") == "added":
                reasons.append(f"{dimension}_only_after_rendering")
        if reasons:
            affected[url] = reasons
    shares.sort()
    return Measurement("T16", "REN", "URL with paired original and rendered HTML", "geo_html_parity",
                       universe, analyzed, affected,
                       observed={"min_raw_text_share": minimum,
                                 "median_raw_text_share": shares[len(shares) // 2] if shares else None})


def t17(data: Dataset) -> Measurement:
    universe, analyzed = paired(data)
    affected = {}
    for url in analyzed:
        parity, raw, rendered = data.parity[url], data.html_raw[url], data.html_rendered[url]
        reasons = [
            f"{dimension}_{parity[dimension]['comparison_status']}"
            for dimension in ("title", "h1", "canonical", "meta_robots", "jsonld", "content_links")
            if parity.get(dimension, {}).get("affected")
        ]
        for name in ("meta_description", "hreflang"):
            if raw.get(name) != rendered.get(name):
                reasons.append(f"{name}_changed")
        if reasons:
            affected[url] = reasons
    return Measurement("T17", "REN", "URL with paired original and rendered HTML", "geo_html_parity and extracted metadata",
                       universe, analyzed, affected,
                       limitations=["structured data is compared by type counts, links by number of content links"])


def t21(data: Dataset) -> Measurement:
    universe = data.expected_ok()
    red, yellow = data.settings["lighthouse_red_below"], data.settings["lighthouse_green_from"]
    scores = {
        row["normalized_page_url"]: row["performance_score"]
        for row in data.psi if row["strategy"] == "mobile" and row["performance_score"] is not None
    }
    analyzed = universe & set(scores)
    affected = {u: ["red" if scores[u] < red else "yellow"] for u in analyzed if scores[u] < yellow}
    reds = {u for u, r in affected.items() if r == ["red"]}
    metrics = None
    if analyzed:
        metrics = {
            "red_url_rate": rate(len(reds), len(analyzed)),
            "yellow_url_rate": rate(len(affected) - len(reds), len(analyzed)),
            "critical_red_count": sum(data.is_critical(u) for u in reds),
        }
    ordered = sorted(scores[u] for u in analyzed)
    return Measurement("T21", "PSI", "URL and mobile Lighthouse lab run", "geo_psi_lab.performance_score",
                       universe, analyzed, affected, metrics=metrics,
                       observed={"red_below": red, "green_from": yellow,
                                 "median_score": ordered[len(ordered) // 2] if ordered else None},
                       limitations=["mobile lab runs only"],
                       confidence_cap="medium")


def t23(data: Dataset) -> Measurement:
    universe = {u for u in data.expected_ok() if data.urls[u]["indexability"] in INDEXABLE}
    affected: dict[str, list[str]] = defaultdict(list)
    for column in ("content_hash", "title", "meta_description", "h1"):
        groups: dict[str, list[str]] = defaultdict(list)
        for url in universe:
            value = (data.urls[url].get(column) or "").strip()
            if value:
                groups[value].append(url)
        for members in groups.values():
            if len(members) > 1:
                for url in members:
                    affected[url].append(f"duplicate_{column}")
    return Measurement("T23", "SF", "indexable HTML URL", "geo_sf_urls hash, title, meta description and H1",
                       universe, set(universe), dict(affected),
                       limitations=["exact duplicates only; near duplicates are not part of this measurement"],
                       confidence_cap="medium")


HREFLANG_CODE = re.compile(r"^(x-default|[a-z]{2,3}(-[a-z]{4})?(-([a-z]{2}|[0-9]{3}))?)$", re.IGNORECASE)
# Large-site limits of the T22 applicability rule in the scoring policy.
T22_ALWAYS_LARGE, T22_LARGE_IF_DAILY, T22_NOT_INDEXED = 1_000_000, 10_000, 0.1


def addresses(data: Dataset, export: str) -> set[str]:
    return {row["Adresse"] for row in data.export(export)}


def unique_inlinks(data: Dataset, url: str) -> int | None:
    value = record(data, url).get("Einzigartige Inlinks")
    return None if value is None else int(value)


def t01(data: Dataset) -> Measurement:
    crawl = set(data.urls)
    html_hosts = {urlsplit(u).hostname for u in data.html_urls()}
    allowed = set(data.settings["internal_hosts"])
    outside = sorted(h for h in html_hosts if h not in allowed)
    scope_error = bool(outside) and not data.settings["include_subdomains"]
    listed = addresses(data, "sitemap_in") | addresses(data, "gsc_orphans") | {
        r["page_url"] for r in data.export("gsc_pages") if urlsplit(r["page_url"]).hostname in allowed}
    missing = listed - crawl
    union = crawl | listed
    generative = {r["page_url"] for r in data.export("gai_pages") if urlsplit(r["page_url"]).hostname in allowed}
    return Measurement(
        "T01", "SF", "inventory URL", "geo_sf_urls, sitemap and Search Console URL lists", union, union,
        {u: ["listed_but_not_crawled"] for u in missing}, url_units=False,
        metrics={"scope_error": scope_error, "inventory_gap_rate": rate(len(missing), len(union))},
        observed={"hosts_outside_scope": outside, "crawl_urls": len(crawl), "listed_urls": len(listed),
                  "generative_ai_pages_on_scope": len(generative),
                  "generative_ai_pages_not_in_crawl": sorted(generative - crawl)[:20],
                  "generative_ai_pages_not_in_crawl_count": len(generative - crawl)},
        limitations=["sitemap and Search Console lists come from the same saved crawl, which adds their URLs itself; "
                     "the gap cannot show URLs unknown to all of them"],
        confidence_cap="low", artifact="SF:sitemap_in",
    )


def t03(data: Dataset) -> Measurement:
    universe = data.expected_indexable()
    affected = {}
    for url in universe:
        reasons = []
        if "robots" in (data.urls[url].get("indexability_status") or "").lower():
            reasons.append("blocked_for_the_crawler")
        if str((data.inspection.get(url) or {}).get("robots_txt_state")).lower() == "no":
            reasons.append("google_reports_crawling_not_allowed")
        if reasons:
            affected[url] = reasons
    return Measurement(
        "T03", "SF", "expected-indexable HTML URL", "geo_sf_urls.indexability_status and URL Inspection robots state",
        universe, set(universe), affected,
        observed={"urls_with_google_robots_statement": len(universe & set(data.inspection)),
                  "robots_blocked_inlink_rows": len(data.export("robots_blocked_inlinks"))},
        limitations=["the robots.txt file is not part of the crawl; sitemap directives and conflicting rules are not assessed"],
        confidence_cap="medium",
    )


def t08(data: Dataset) -> Measurement:
    universe = {u for u in data.expected_ok()
                if data.urls[u]["indexability"] in INDEXABLE and canonical_state(data, u) == "self"}
    listed = data.export("sitemap_in")
    in_sitemap = {r["Adresse"] for r in listed}
    html = [r for r in listed if str(r.get("Inhaltstyp", "")).startswith("text/html")]
    return Measurement(
        "T08", "SF", "indexable self-canonical HTML URL", "Screaming Frog sitemap filter",
        universe, set(universe), {u: ["missing_in_sitemap"] for u in universe - in_sitemap},
        observed={"sitemap_urls": len(listed), "sitemap_html_urls": len(html),
                  "sitemap_urls_not_200": sum(r.get("Status-Code") != 200 for r in listed),
                  "sitemap_urls_200_not_indexable": sum(
                      r.get("Status-Code") == 200 and r.get("Indexierbarkeit") not in INDEXABLE for r in listed)},
        limitations=["XML validity of the sitemap file is not assessed"], artifact="SF:sitemap_in",
    )


def t11(data: Dataset) -> Measurement:
    hosts = set(data.settings["internal_hosts"])
    intentional = tuple(data.settings["intentional_temporary_redirect_extensions"])
    redirects: dict[str, dict[str, Any]] = {}
    sources: dict[str, set[str]] = defaultdict(set)
    for row in data.export("all_redirects"):
        url = row["Adresse"]
        if urlsplit(url).hostname not in hosts:
            continue
        redirects[url] = row
        if row.get("Quelle"):
            sources[url].add(row["Quelle"])
    affected: dict[str, list[str]] = {}
    finals: dict[str, int] = defaultdict(int)
    kept = 0
    for url, row in redirects.items():
        temporary = row["Temporäre Umleitung in der Kette"] == "true"
        wanted = temporary and urlsplit(url).path.lower().endswith(intentional)
        kept += wanted
        finals[str(row.get("Finaler Indexierbarkeitsstatus"))] += 1
        reasons = []
        if row["Schleife"] == "true":
            reasons.append("redirect_loop")
        if int(row["Anzahl der Umleitungen"]) > 1:
            reasons.append("redirect_chain")
        if str(row["Finaler Status-Code"]) != "200":
            reasons.append("final_status_not_200")
        if temporary and not wanted:
            reasons.append("temporary_redirect")
        if sources[url] and not wanted:
            reasons.append("linked_internally")
        if reasons:
            affected[url] = reasons
    critical = {u for u in redirects if any(data.is_critical(s) for s in sources[u])}
    hit = critical & set(affected)
    metrics = None
    if redirects:
        metrics = {"affected_count": len(affected), "analyzed_count": len(redirects),
                   "issue_rate": rate(len(affected), len(redirects)), "critical_affected_count": len(hit),
                   "critical_issue_rate": rate(len(hit), len(critical)) or 0.0}
    return Measurement(
        "T11", "SF", "internal redirecting URL", "Screaming Frog report of all redirects",
        set(redirects), set(redirects), affected, url_units=False, metrics=metrics,
        observed={"intentional_temporary_file_redirects": kept, "final_indexability_status": dict(finals)},
        limitations=["a redirect counts for a critical cluster when a page of that cluster links to it"],
        artifact="SF:all_redirects",
    )


def t13(data: Dataset) -> Measurement:
    universe = {u for u in data.expected_ok() if data.urls[u]["indexability"] in INDEXABLE}
    analyzed = {u for u in universe if unique_inlinks(data, u) is not None}
    minimum = data.settings["min_unique_inlinks"]
    affected = {u: ["too_few_unique_inlinks"] for u in analyzed if unique_inlinks(data, u) < minimum}
    return Measurement("T13", "SF", "indexable HTML URL", "geo_sf_urls unique inlinks", universe, analyzed, affected,
                       observed={"min_unique_inlinks": minimum},
                       limitations=["anchor texts and link positions are not part of this measurement"],
                       confidence_cap="medium")


def t14(data: Dataset) -> Measurement:
    universe = data.expected_ok()
    sitemap_orphans, search_orphans = addresses(data, "sitemap_orphans"), addresses(data, "gsc_orphans")
    affected = {}
    for url in universe:
        reasons = []
        if url in sitemap_orphans:
            reasons.append("only_in_sitemap")
        if url in search_orphans:
            reasons.append("only_in_search_console")
        if unique_inlinks(data, url) == 0 and (url in addresses(data, "sitemap_in") or url in data.inspection):
            reasons.append("no_internal_inlink")
        if reasons:
            affected[url] = reasons
    return Measurement("T14", "SF", "expected-indexable HTML URL with status 200", "Screaming Frog orphan filters",
                       universe, set(universe), affected,
                       observed={"sitemap_orphan_rows": len(sitemap_orphans), "search_console_orphan_rows": len(search_orphans)},
                       artifact="SF:sitemap_orphans")


def t18(data: Dataset) -> Measurement:
    universe = data.expected_ok()
    return Measurement("T18", "SF", "rendered HTML URL", "Screaming Frog JavaScript exports", universe, set(), {},
                       observed={"blocked_resource_rows": len(data.export("js_blocked"))},
                       limitations=["JavaScript and request errors need a stored browser console log, which this method does not read"],
                       artifact="SF:javascript")


def t19(data: Dataset) -> Measurement:
    annotated = {u: data.html_rendered[u]["hreflang"] for u in data.expected_ok()
                 if data.html_rendered.get(u, {}).get("hreflang")}
    affected = {}
    for url, pairs in annotated.items():
        reasons = set()
        codes = [code.lower() for code, _ in pairs]
        if any(not HREFLANG_CODE.match(code) for code in codes):
            reasons.add("invalid_language_code")
        if len(codes) != len(set(codes)):
            reasons.add("duplicate_language_code")
        if canonical_state(data, url) != "self":
            reasons.add("hreflang_on_page_with_foreign_or_missing_canonical")
        for _, target in pairs:
            if target == url:
                continue
            row = data.urls.get(target)
            if row is None:
                continue
            if row["status_code"] != 200:
                reasons.add("alternate_not_200")
                continue
            back = data.html_rendered.get(target, {}).get("hreflang") or []
            if url not in {item for _, item in back}:
                reasons.add("return_link_missing")
        if reasons:
            affected[url] = sorted(reasons)
    return Measurement("T19", "REN", "HTML URL with hreflang annotations", "rendered hreflang annotations",
                       set(annotated), set(annotated), affected,
                       observed={"pages_without_x_default": sum(
                           "x-default" not in [c.lower() for c, _ in p] for p in annotated.values())},
                       limitations=["alternates outside the crawl are not checked"])


def t20(data: Dataset) -> Measurement:
    universe = data.expected_ok()
    by_strategy = {s: {r["normalized_page_url"] for r in data.psi if r["strategy"] == s} for s in ("mobile", "desktop")}
    both = universe & by_strategy["mobile"] & by_strategy["desktop"]
    if both:
        raise AnalysisError("T20: desktop results exist but no comparison method is implemented")
    return Measurement("T20", "PSI", "URL with mobile and desktop lab run", "geo_psi_lab", universe, set(), {},
                       limitations=["no desktop lab runs in this crawl; the scoring policy treats T20 as applicable "
                                    "only when both strategies exist"])


def t22(data: Dataset) -> Measurement:
    inventory = len(data.urls)
    states = [str(row.get("coverage_state") or "") for row in data.inspection.values()]
    discovered = rate(sum(s.startswith("Discovered") for s in states), len(states)) or 0.0
    daily = bool(data.settings.get("site_changes_daily"))
    applies = (inventory >= T22_ALWAYS_LARGE or (inventory >= T22_LARGE_IF_DAILY and daily)
               or discovered > T22_NOT_INDEXED)
    if applies:
        raise AnalysisError("T22: the site meets the applicability rule but no risk method is implemented")
    return Measurement("T22", "SF", "crawlable URL", "geo_sf_urls inventory size", set(), set(), {}, url_units=False,
                       limitations=[f"not applicable: {inventory} URLs, discovered-not-indexed rate {discovered:.1%}"])


def band(value: float, good: float, partial: float) -> float:
    return 1.0 if value <= good else 0.5 if value <= partial else 0.0


def efficiency_dimensions(data: Dataset, url: str) -> dict[str, float | None]:
    row, source = data.urls[url], record(data, url)
    parameters = [name for name, _ in parse_qsl(urlsplit(url).query, keep_blank_values=True)]
    approved = set(data.settings["approved_url_parameters"])
    if len(url) > 200 or any(name not in approved for name in parameters):
        address = 0.0
    else:
        address = 0.5 if len(url) > 115 or parameters else 1.0
    response, transferred = row.get("response_time_ms"), source.get("Übertragen (Bytes)")
    total = source.get("Gesamtgröße der Seite (Bytes)")
    return {
        "url": address,
        "response_time": None if response is None else band(response, 800, 1500),
        "html_size": None if transferred is None else band(float(transferred), 500 * 1024, 1024 * 1024),
        "page_weight": None if total is None else band(float(total), 2 * 1024 * 1024, 5 * 1024 * 1024),
    }


def t24(data: Dataset) -> Measurement:
    universe = data.expected_ok()
    scores, affected = {}, {}
    for url in universe:
        values = {k: v for k, v in efficiency_dimensions(data, url).items() if v is not None}
        scores[url] = 100 * sum(values.values()) / len(values)
        if scores[url] < 75:
            level = "fail" if scores[url] < 40 else "warning"
            affected[url] = [level] + [f"weak_{k}" for k, v in values.items() if v < 1]
    ordered = sorted(scores.values())
    fails = {u for u, r in affected.items() if r[0] == "fail"}
    metrics = None
    if ordered:
        middle = len(ordered) // 2
        median = ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2
        metrics = {"median_rubric_score": median, "fail_rate": rate(len(fails), len(scores)),
                   "warning_rate": rate(len(affected) - len(fails), len(scores)),
                   "critical_fail_count": sum(data.is_critical(u) for u in fails)}
    return Measurement("T24", "SF", "HTML URL with status 200", "geo_sf_urls address, response and size fields",
                       universe, set(universe), affected, metrics=metrics,
                       limitations=["one response time per URL; failed required resources are not measured",
                                    "only HTML URLs are scored"], confidence_cap="medium")


def t25(data: Dataset) -> Measurement:
    universe = data.expected_ok()
    scores = {r["normalized_page_url"]: r["accessibility_score"] for r in data.psi
              if r["strategy"] == "mobile" and r.get("accessibility_score") is not None}
    analyzed = universe & set(scores)
    red, green = data.settings["lighthouse_red_below"], data.settings["lighthouse_green_from"]
    affected = {u: ["red" if scores[u] < red else "yellow"] for u in analyzed if scores[u] < green}
    reds = {u for u, r in affected.items() if r == ["red"]}
    metrics = None
    if analyzed:
        metrics = {"red_url_rate": rate(len(reds), len(analyzed)),
                   "yellow_url_rate": rate(len(affected) - len(reds), len(analyzed)),
                   "critical_red_count": sum(data.is_critical(u) for u in reds)}
    ordered = sorted(scores[u] for u in analyzed)
    return Measurement("T25", "PSI", "URL with mobile accessibility audit", "geo_psi_lab.accessibility_score",
                       universe, analyzed, affected, metrics=metrics,
                       observed={"median_score": ordered[len(ordered) // 2] if ordered else None},
                       limitations=["Lighthouse mobile accessibility score only; the single axe rule violations are not "
                                    "part of this measurement"], confidence_cap="medium")


FACTORS: dict[str, Callable[[Dataset], Measurement]] = {
    "T01": t01, "T03": t03, "T08": t08, "T11": t11, "T13": t13, "T14": t14, "T18": t18, "T19": t19,
    "T20": t20, "T22": t22, "T24": t24, "T25": t25,
    "T02": t02, "T04": t04, "T05": t05, "T06": t06, "T09": t09, "T10": t10,
    "T12": t12, "T15": t15, "T16": t16, "T17": t17, "T21": t21, "T23": t23,
}
