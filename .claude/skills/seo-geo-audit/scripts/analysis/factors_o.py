#!/usr/bin/env python3
"""Block O: external signals (Ahrefs links, SISTRIX sources). Methods: references/factor-methods-o.md.

Where the contract names a comparison or a normative grade and no comparable baseline exists, the factor
records the inventory and leaves that metric out (`unavailable`) instead of inventing a value.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Callable
from urllib.parse import urlsplit

from analysis_common import AnalysisError, Dataset, Measurement, as_object, rate
from factors_m import owned, registered_domain, source_rows


def normalize_target(url: str, own_hosts: list[str]) -> str:
    """Exact join key: https, the www host, no fragment, no trailing slash."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if host in own_hosts:
        host = own_hosts[0]
    path = parts.path.rstrip("/")
    return f"https://{host}{path}" + (f"?{parts.query}" if parts.query else "")


def share(part: int | float, whole: int | float) -> float | None:
    return rate(part, whole)


def stats(data: Dataset) -> dict[str, dict[str, Any]]:
    rows = data.export("ahrefs_stats")
    return {r["kind"] + ":" + str(r["date"]): r for r in rows}


def comparison(factor_id: str, source: str, field: str, data: Dataset, observed: dict[str, Any], limits: list[str]) -> Measurement:
    values = stats(data)
    baseline = values.get(f"backlinks_stats:{data.settings['baseline_date']}")
    current = max((r for k, r in values.items() if k.startswith("backlinks_stats:") and r is not baseline),
                  key=lambda r: r["date"], default=None)
    if not baseline or not current:
        return Measurement(factor_id, source, "snapshot value", "Ahrefs backlink statistics", {"baseline", "current"},
                           {"current"} if current else set(), {}, scope_type="snapshot", url_units=False,
                           metrics={"comparable_baseline_available": False}, unavailable=frozenset({"change_rate"}),
                           observed=observed, limitations=limits + ["no baseline value"], counts=(None, None))
    change = share(current[field] - baseline[field], baseline[field])
    return Measurement(
        factor_id, source, "snapshot value", "Ahrefs backlink statistics",
        {"baseline", "current"}, {"baseline", "current"}, {}, scope_type="snapshot", url_units=False,
        metrics={"comparable_baseline_available": True, "change_rate": change}, counts=(None, None),
        observed={**observed, "field": field, "baseline_date": baseline["date"], "baseline_value": baseline[field],
                  "current_date": current["date"], "current_value": current[field], "absolute_change": current[field] - baseline[field]},
        limitations=limits + ["both values use the same target, mode and protocol"],
    )


def target_clusters(data: Dataset, rows: list[dict[str, Any]], column: str) -> dict[str, int]:
    hosts = data.settings["internal_hosts"]
    keyed = {normalize_target(u, hosts): u for u in data.html_urls()}
    counts: Counter[str] = Counter()
    for row in rows:
        url = keyed.get(normalize_target(row[column], hosts))
        label = (data.clusters.get(url) or {}).get("semantic_label") if url else None
        counts[label or "target not an HTML page of the crawl"] += 1
    return dict(counts.most_common())


def o01(data: Dataset) -> Measurement:
    rows = data.export("ah_backlinks")
    m = comparison("O01", "AH-BL", "live", data,
                   {"collected_backlink_rows": len(rows), "collected_rows_per_target_cluster": target_clusters(data, rows, "target_url")},
                   ["backlinks are one per referring domain in the collected rows; the totals come from the Ahrefs statistics"])
    return m


def o02(data: Dataset) -> Measurement:
    m = comparison("O02", "AH-RD", "live_refdomains", data, {"collected_referring_domains": len(data.export("ah_refdomains"))}, [])
    history = [r for r in data.export("ahrefs_stats") if r["kind"] == "refdomains_history"]
    m.observed["monthly_history"] = {str(r["date"])[:10]: r["refdomains"] for r in sorted(history, key=lambda r: r["date"])}
    return m


def metrics_of(row: dict[str, Any]) -> dict[str, Any]:
    return as_object(row.get("authority_metrics_json")) or {}


def o03(data: Dataset) -> Measurement:
    domains = data.export("ah_refdomains")
    rating = sorted(float(metrics_of(r)["domain_rating"]) for r in domains if metrics_of(r).get("domain_rating") is not None)
    live = [r for r in domains if not (as_object(r["source_record_json"]) or {}).get("last_seen")]
    buckets = Counter("80-100" if v >= 80 else "50-79" if v >= 50 else "20-49" if v >= 20 else "1-19" if v >= 1 else "0" for v in rating)
    return Measurement(
        "O03", "AH-RD", "referring domain", "geo_ahrefs_refdomains.authority_metrics_json", {r["referring_domain"] for r in domains},
        {r["referring_domain"] for r in domains if metrics_of(r).get("domain_rating") is not None}, {}, url_units=False,
        metrics={"normative_baseline_available": False}, unavailable=frozenset({"normative_grade"}), counts=(None, None),
        observed={"domains_with_rating": len(rating), "live_domains": len(live), "median_domain_rating": rating[len(rating) // 2] if rating else None,
                  "domain_rating_buckets": dict(buckets),
                  "domains_rating_50_or_more": sum(v >= 50 for v in rating)},
        limitations=["inventory only: no approved baseline gives a direction"],
    )


def o04(data: Dataset) -> Measurement:
    rows = data.export("link_attributes")
    hosts = set(data.settings["internal_hosts"])
    total = sum(r["links"] for r in rows)
    by_follow: Counter[str] = Counter()
    internal_follow: Counter[str] = Counter()
    rel: Counter[str] = Counter()
    origin: Counter[str] = Counter()
    for r in rows:
        key = "follow" if r["follow"] else "nofollow"
        by_follow[key] += r["links"]
        if r["host"] in hosts:
            internal_follow[key] += r["links"]
        if r.get("rel"):
            rel[r["rel"]] += r["links"]
        origin[r["origin"]] += r["links"]
    return Measurement(
        "O04", "SF", "link record", "Screaming Frog all outlinks", {"links"}, {"links"} if rows else set(), {}, url_units=False,
        metrics={"normative_baseline_available": False}, unavailable=frozenset({"normative_grade"}), counts=(None, None),
        observed={"links": total, "follow_nofollow": dict(by_follow), "internal_follow_nofollow": dict(internal_follow),
                  "rel_values": dict(rel.most_common(8)), "records_by_origin": dict(origin)},
        limitations=["inventory only: no approved baseline gives a direction", "outlinks of the saved crawl, internal and external"],
    )


def classify_anchor(anchor: str, settings: dict[str, Any]) -> str:
    text = " ".join((anchor or "").split()).casefold()
    if not text:
        return "empty"
    if any(term in text for term in settings["risky_anchor_terms"]):
        return "risky_commercial"
    if any(term in text for term in settings["brand_anchor_terms"]):
        return "brand"
    if re.match(r"^(https?://|www\.)", text) or re.match(r"^[\w.-]+\.[a-z]{2,}(/\S*)?$", text):
        return "url"
    if text in settings["generic_anchors"]:
        return "generic"
    return "other"


def o05(data: Dataset) -> Measurement:
    rows = data.export("ah_backlinks")
    hosts = data.settings["internal_hosts"]
    keyed = {normalize_target(u, hosts): u for u in data.html_urls()}
    classes, affected, analyzed, critical = {}, {}, set(), set()
    for row in rows:
        kind = classify_anchor(row.get("anchor") or "", data.settings)
        classes[row["row_id"]] = kind
        if kind == "empty":
            continue
        analyzed.add(row["row_id"])
        if kind == "risky_commercial":
            affected[row["row_id"]] = [kind]
        target = keyed.get(normalize_target(row["target_url"], hosts))
        if target and data.is_critical(target):
            critical.add(row["row_id"])
    hit = critical & set(affected)
    counts = Counter(classes.values())
    return Measurement(
        "O05", "AH-BL", "backlink record (one per referring domain)", "geo_ahrefs_backlinks.anchor", set(classes), analyzed, affected,
        url_units=False,
        metrics={"affected_count": len(affected), "analyzed_count": len(analyzed), "issue_rate": rate(len(affected), len(analyzed)),
                 "critical_affected_count": len(hit), "critical_issue_rate": rate(len(hit), len(critical)) or 0.0},
        observed={"anchor_classes": dict(counts.most_common()), "empty_anchors_not_classifiable": counts.get("empty", 0),
                  "risky_examples": [next(r["anchor"] for r in rows if r["row_id"] == i)[:90] for i in sorted(affected)[:3]]},
        limitations=["risky means the anchor contains a term of the configured list for paid or manipulative links; the list is an audit decision",
                     "one backlink per referring domain; critical means the link target is in a critical cluster"],
        confidence_cap="medium",
    )


def o06(data: Dataset) -> Measurement:
    rows = data.export("ah_broken")
    hosts = data.settings["internal_hosts"]
    status = {normalize_target(u, hosts): r["status_code"] for u, r in data.urls.items()}
    affected, analyzed, critical = {}, set(), set()
    ids = {r["row_id"] for r in rows}
    for row in rows:
        key = normalize_target(row["target_url"], hosts)
        if key not in status:
            continue
        analyzed.add(row["row_id"])
        code = status[key] or 0
        if code == 0 or code >= 400:
            affected[row["row_id"]] = [f"target_status_{code}"]
        crawled = next((u for u in data.urls if normalize_target(u, hosts) == key), None)
        if crawled and data.is_critical(crawled):
            critical.add(row["row_id"])
    hit = critical & set(affected)
    now_ok = [r["target_url"] for r in rows if r["row_id"] in analyzed and r["row_id"] not in affected]
    return Measurement(
        "O06", "AH-BB", "broken backlink record", "geo_ahrefs_broken joined to geo_sf_urls", ids, analyzed, affected, url_units=False,
        metrics={"affected_count": len(affected), "analyzed_count": len(analyzed), "issue_rate": rate(len(affected), len(analyzed)),
                 "critical_affected_count": len(hit), "critical_issue_rate": rate(len(hit), len(critical)) or 0.0},
        observed={"records": len(rows), "distinct_targets": len({r["target_url"] for r in rows}),
                  "joined_to_crawl": len(analyzed), "targets_now_ok": now_ok[:5],
                  "highest_rated_sources": sorted({(metrics_of(r).get("domain_rating_source"), r["referring_url"]) for r in rows
                                                   if r["row_id"] in affected}, key=lambda x: (-(x[0] or 0), x[1]))[:3]},
        limitations=["join key: https, www host, no fragment, no trailing slash (normalized exact)",
                     "critical counts links whose target is a critical-cluster page"],
        confidence_cap="medium",
    )


def o07(data: Dataset) -> Measurement:
    hosts = data.settings["internal_hosts"]
    targets = {normalize_target(r["target_url"], hosts) for r in data.export("ah_backlinks")}
    universe = {u for u in data.expected_ok() if data.is_critical(u)}
    covered = {u for u in universe if normalize_target(u, hosts) in targets}
    per_target = Counter(normalize_target(r["target_url"], hosts) for r in data.export("ah_backlinks"))
    return Measurement(
        "O07", "AH-BL", "critical-cluster page", "geo_ahrefs_backlinks.target_url joined to geo_sf_urls", universe, set(universe),
        {u: ["no_referring_domain_in_collected_links"] for u in universe - covered}, url_units=True,
        metrics={"target_coverage_rate": rate(len(covered), len(universe))},
        observed={"pages_with_a_collected_link": len(covered), "critical_pages": len(universe),
                  "top_targets": per_target.most_common(5), "distinct_targets": len(per_target)},
        limitations=["only one backlink per referring domain was collected, so a page linked by an already counted domain "
                     "from another page shows as not covered; the coverage is a lower bound"],
        confidence_cap="low",
    )


def o08(data: Dataset) -> Measurement:
    domains = [r for r in data.export("ah_refdomains") if not (as_object(r["source_record_json"]) or {}).get("last_seen")]
    links = {r["referring_domain"]: r["backlink_count"] or 0 for r in domains}
    total = sum(links.values())
    ordered = sorted(links.items(), key=lambda kv: -kv[1])
    return Measurement(
        "O08", "AH-RD", "referring domain", "geo_ahrefs_refdomains.backlink_count", set(links), set(links), {}, url_units=False,
        metrics={"top_source_share": rate(ordered[0][1], total)}, counts=(ordered[0][1] if ordered else None, total),
        observed={"links_of_live_collected_domains": total, "top_domains": ordered[:5],
                  "top5_share": rate(sum(v for _, v in ordered[:5]), total),
                  "domains_with_more_than_100_links": sum(v > 100 for v in links.values())},
        limitations=["share of the links of the collected live domains, not of the Ahrefs total", "page-level sitewide patterns are not part of the collected rows"],
        scope_type="source_corpus",
    )


def o09(data: Dataset) -> Measurement:
    backlinks, domains = data.export("ah_backlinks"), data.export("ah_refdomains")
    types = Counter((as_object(r["source_record_json"]) or {}).get("link_type") for r in backlinks)
    attributes = Counter(a for r in backlinks for a in (r.get("link_attributes") or "no_attribute").split(",") if a)
    tld = Counter(registered_domain(r["referring_domain"]).rsplit(".", 1)[-1] for r in domains)
    spam = sum(bool(metrics_of(r).get("is_spam")) for r in domains)
    return Measurement(
        "O09", "AH-BL", "backlink record", "geo_ahrefs_backlinks and refdomains", {r["row_id"] for r in backlinks},
        {r["row_id"] for r in backlinks}, {}, url_units=False, metrics={"normative_baseline_available": False},
        unavailable=frozenset({"normative_grade"}), counts=(None, None),
        observed={"link_types": dict(types.most_common()), "link_attributes": dict(attributes.most_common()),
                  "top_tlds": dict(tld.most_common(8)), "domains_flagged_spam_by_ahrefs": spam, "referring_domains": len(domains)},
        limitations=["inventory only: no approved baseline gives a direction"],
    )


def o10(data: Dataset) -> Measurement:
    domains, backlinks = data.export("ah_refdomains"), data.export("ah_backlinks")
    start = data.settings["baseline_date"]
    first = [r for r in domains if str(r.get("first_seen") or "")[:10] >= start]
    lost = [r for r in domains if (as_object(r["source_record_json"]) or {}).get("last_seen")]
    lost_links = [r for r in backlinks if (as_object(r["source_record_json"]) or {}).get("is_lost")]
    return Measurement(
        "O10", "AH-RD", "referring domain", "geo_ahrefs_refdomains first_seen and last_seen", {r["referring_domain"] for r in domains},
        {r["referring_domain"] for r in domains}, {}, url_units=False,
        metrics={"comparable_baseline_available": False}, unavailable=frozenset({"change_rate"}), counts=(None, None),
        observed={"window_start": start, "domains_first_seen_in_window": len(first), "domains_lost_in_window": len(lost),
                  "backlinks_lost_in_window": len(lost_links), "collected_domains": len(domains)},
        limitations=["only the window since the baseline date was collected; the same measure for an earlier window is "
                     "not available, so the change cannot be compared"],
    )


def o11(data: Dataset) -> Measurement:
    languages, tlds = set(data.settings["market_languages"]), set(data.settings["market_tlds"])
    classifiable, relevant = set(), {}
    for row in data.export("ah_backlinks"):
        raw = as_object(row["source_record_json"]) or {}
        langs = set(raw.get("languages") or [])
        tld = (row["referring_domain"] or "").rsplit(".", 1)[-1].lower()
        country_tld = len(tld) == 2
        if not langs and not country_tld:
            continue
        classifiable.add(row["row_id"])
        if langs & languages or tld in tlds:
            relevant[row["row_id"]] = ["market"]
    return Measurement(
        "O11", "AH-BL", "backlink record", "geo_ahrefs_backlinks languages and referring domain TLD", {r["row_id"] for r in data.export("ah_backlinks")},
        classifiable, {k: v for k, v in relevant.items()}, url_units=False, scope_type="source_corpus",
        metrics={"relevant_source_share": rate(len(relevant), len(classifiable))}, counts=(len(relevant), len(classifiable)),
        observed={"market_languages": sorted(languages), "market_tlds": sorted(tlds),
                  "unclassifiable_without_language_or_country_tld": len(data.export("ah_backlinks")) - len(classifiable)},
        limitations=["topic relevance is not assessed; language comes from the referring page metadata or the Ahrefs detection",
                     "generic top-level domains without language data are left out"],
        confidence_cap="medium",
    )


def classify_source(host: str, settings: dict[str, Any]) -> str:
    if owned(host, settings["own_domains"]) or owned(host, settings["affiliated_domains"]):
        return "owned"
    if any(owned(host, [domain]) for domain in settings["competitor_domains"]):
        return "competitor"
    return "independent"


def o12(data: Dataset) -> Measurement:
    competitors = {r["host"] for r in source_rows(data) if classify_source(r["host"], data.settings) == "competitor"}
    return Measurement(
        "O12", "SX-S", "external source", "geo_sistrix_sources", competitors, set(), {}, url_units=False, counts=(None, None),
        observed={"competitor_hosts_cited": sorted(competitors)},
        limitations=["whether the brand is present on the same sources cannot be shown: SISTRIX documents no key that joins "
                     "prompts, answers and cited sources"],
    )


def o13(data: Dataset) -> Measurement:
    rows = source_rows(data)
    amount = Counter()
    for r in rows:
        amount[r["domain"]] += r.get("amount") or 0
    return Measurement(
        "O13", "SX-S", "cited source record", "geo_sistrix_sources", {r["source_url"] for r in rows}, {r["source_url"] for r in rows}, {},
        url_units=False, metrics={"normative_baseline_available": False}, unavailable=frozenset({"normative_grade"}), counts=(None, None),
        observed={"urls": len(rows), "hosts": len({r["host"] for r in rows}), "domains": len({r["domain"] for r in rows}),
                  "top_domains_by_amount": amount.most_common(8),
                  "pages_of_other_sites_cited": sorted(r["source_url"] for r in rows if classify_source(r["host"], data.settings) == "independent")[:10]},
        limitations=["inventory only: no approved baseline gives a direction", "sentiment-page sources are not joined to these records"],
    )


def o14(data: Dataset) -> Measurement:
    rows = source_rows(data)
    classes = {r["source_url"]: classify_source(r["host"], data.settings) for r in rows}
    counts = Counter(classes.values())
    amounts = Counter()
    for r in rows:
        amounts[classes[r["source_url"]]] += r.get("amount") or 0
    total = len(rows)
    return Measurement(
        "O14", "SX-S", "cited source record", "geo_sistrix_sources", set(classes), set(classes), {}, url_units=False,
        metrics={"independent_source_share": rate(counts["independent"], total), "competitor_source_share": rate(counts["competitor"], total)},
        counts=(counts["independent"], total),
        observed={"records_by_class": dict(counts), "amount_by_class": dict(amounts),
                  "competitor_domains_configured": sorted(data.settings["competitor_domains"]),
                  "affiliated_domains_counted_as_owned": data.settings["affiliated_domains"]},
        limitations=["classification depends on the configured competitor and affiliated domains, an audit decision",
                     "shares count source records, not citations"], confidence_cap="medium",
    )


def o17(data: Dataset) -> Measurement:
    competitors = {r["host"] for r in source_rows(data) if classify_source(r["host"], data.settings) == "competitor"}
    return Measurement(
        "O17", "SX-S", "external source opportunity", "SISTRIX sources", competitors, set(), {}, url_units=False, counts=(None, None),
        observed={"competitor_hosts_cited": sorted(competitors)},
        limitations=["opportunities need a proven join between sources and prompts or the competitors' own link data; "
                     "neither is part of the collected sources"],
    )


FACTORS: dict[str, Callable[[Dataset], Measurement]] = {
    "O01": o01, "O02": o02, "O03": o03, "O04": o04, "O05": o05, "O06": o06, "O07": o07, "O08": o08, "O09": o09,
    "O10": o10, "O11": o11, "O12": o12, "O13": o13, "O14": o14, "O17": o17,
}
