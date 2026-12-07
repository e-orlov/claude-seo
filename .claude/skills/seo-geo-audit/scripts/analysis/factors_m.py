#!/usr/bin/env python3
"""Block M: arithmetic and scope checks of the SISTRIX, Search Console and sentiment inputs.

Each factor runs a list of named checks. A failed check is an affected unit; the metric
`validation_error_count` is the number of failed checks. Observed values (counts, shares,
trends) are stored in the evidence and never judged here. Methods are described in
references/factor-methods-m.md.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter, defaultdict
from typing import Any, Callable
from urllib.parse import urlsplit

from analysis_common import Dataset, Measurement, as_object, rate

MODEL_ALIASES = {"ai_mode": "aimode"}
OVERVIEW_SCOPES = {"M01": "brand_all_models", "M02": "domain_all_models", "M03": "combined_all_models"}
SOURCE_OF = {"SX-O": "SX-O", "SX-S": "SX-S", "SX-C": "SX-C", "SX-P": "SX-P", "SX-PC": "SX-PC",
             "GSC-GAI": "GSC-GAI", "SX-SENT": "SX-SENT"}


class Checks:
    """Named checks; a check that cannot run because data is missing is left out of the analysed set."""

    def __init__(self) -> None:
        self.universe: set[str] = set()
        self.analyzed: set[str] = set()
        self.failed: dict[str, list[str]] = {}

    def planned(self, *names: str) -> None:
        self.universe.update(names)

    def run(self, name: str, ok: bool, detail: str = "") -> None:
        self.universe.add(name)
        self.analyzed.add(name)
        if not ok:
            self.failed[name] = [detail or "failed"]


def code(model: str) -> str:
    return MODEL_ALIASES.get(model, model)


def missing_field_rate(records: list[dict[str, Any]], ignore: tuple[str, ...] = ()) -> float:
    """Share of records lacking a field that most records of the same table carry."""
    if not records:
        return 0.0
    keys = {k for r in records for k in r if k not in ignore}
    common = [k for k in keys if sum(r.get(k) not in (None, "") for r in records) * 2 > len(records)]
    incomplete = sum(any(r.get(k) in (None, "") for k in common) for r in records)
    return incomplete / len(records)


def finish(factor_id: str, source: str, grain: str, locator: str, checks: Checks, partial: float,
           observed: dict[str, Any], limitations: list[str] | None = None, scope: str = "source_corpus") -> Measurement:
    return Measurement(
        factor_id, source, grain, locator, checks.universe, checks.analyzed, checks.failed, scope_type=scope,
        url_units=False, metrics={"validation_error_count": len(checks.failed), "partial_record_rate": partial},
        observed=observed, limitations=list(limitations or []),
    )


def overview(data: Dataset, scope: str) -> dict[str, Any]:
    row = next(r for r in data.export("sx_overview") if r["visibility_scope"] == scope)
    body = as_object(row["response_json"])
    return {
        "total": body["counts"][0]["prompt_count"],
        "models": {code(m["model"]): m["prompt_count"] for m in body["models"][0]["model"]},
        "countries": {c["country"]: c["prompt_count"] for c in body["countries"][0]["country"]},
    }


def configured(data: Dataset) -> tuple[str, list[str]]:
    return data.settings["country"], [code(m) for m in data.settings["configured_models"]]


def counts_check(data: Dataset, factor_id: str) -> Measurement:
    scope = OVERVIEW_SCOPES[factor_id]
    got = overview(data, scope)
    country, models = configured(data)
    checks = Checks()
    checks.run("model_counts_sum_to_total", sum(got["models"].values()) == got["total"],
               f"models {sum(got['models'].values())} vs total {got['total']}")
    checks.run("country_counts_sum_to_total", sum(got["countries"].values()) == got["total"],
               f"countries {sum(got['countries'].values())} vs total {got['total']}")
    checks.run("counts_are_non_negative_integers",
               all(isinstance(v, int) and v >= 0 for v in [got["total"], *got["models"].values(), *got["countries"].values()]))
    checks.run("only_the_configured_country", set(got["countries"]) == {country}, f"countries {sorted(got['countries'])}")
    # A model without a hit for the brand alone or the domain alone is a zero, not a gap, when the combined scope lists it.
    listed = set(got["models"]) | set(overview(data, "combined_all_models")["models"])
    checks.run("configured_models_have_rows", all(m in listed for m in models), f"missing {[m for m in models if m not in listed]}")
    return finish(factor_id, "SX-O", "overview scope", "geo_sistrix_overview.response_json", checks, 0.0,
                  {"scope": scope, "total": got["total"], "per_model": got["models"], "configured_scope_count":
                   {m: got["models"].get(m) for m in models}, "per_country": got["countries"]},
                  ["counts are observed SISTRIX prompts, not all relevant user prompts"])


def m01(data: Dataset) -> Measurement: return counts_check(data, "M01")
def m02(data: Dataset) -> Measurement: return counts_check(data, "M02")


def m03(data: Dataset) -> Measurement:
    m = counts_check(data, "M03")
    brand, domain = overview(data, "brand_all_models")["total"], overview(data, "domain_all_models")["total"]
    m.observed.update(brand_only_total=brand, domain_only_total=domain)
    m.limitations.append("how the combined scope relates to the brand-only and domain-only counts is not documented; "
                         "no set relation between them is checked")
    return m


def m04(data: Dataset) -> Measurement:
    got = overview(data, "combined_all_models")
    country, models = configured(data)
    available = {code(r["llm_model"]) for r in data.export("sx_models")}
    prompts = data.export("sx_prompts")
    sources = data.export("sx_sources")
    per_model = Counter(code(r["llm_model"]) for r in prompts)
    checks = Checks()
    checks.run("model_counts_sum_to_total", sum(got["models"].values()) == got["total"])
    checks.run("model_list_equals_overview_models", available == set(got["models"]),
               f"list {sorted(available)} vs overview {sorted(got['models'])}")
    checks.run("prompt_records_use_configured_models", set(per_model) <= set(models), f"found {sorted(per_model)}")
    checks.run("source_records_use_configured_models", {code(r["llm_model"]) for r in sources} <= set(models))
    for model in models:
        checks.run(f"prompt_records_equal_overview_count_{model}", per_model.get(model, 0) == got["models"].get(model),
                   f"records {per_model.get(model, 0)} vs overview {got['models'].get(model)}")
    return finish("M04", "SX-O", "model", "geo_sistrix_models, overview and prompt records", checks,
                  rate(round(missing_field_rate(prompts) * len(prompts)) + round(missing_field_rate(sources) * len(sources)),
                       len(prompts) + len(sources)) or 0.0,
                  {"overview_per_model": got["models"], "prompt_records_per_model": dict(per_model),
                   "models_available_with_results": sorted(available)},
                  ["only models with results for the audited scope are listed"])


def m05(data: Dataset) -> Measurement:
    got = overview(data, "combined_all_models")
    country, _ = configured(data)
    checks = Checks()
    checks.run("country_counts_sum_to_total", sum(got["countries"].values()) == got["total"])
    for table in ("sx_prompts", "sx_sources"):
        checks.run(f"{table}_only_configured_country", {r.get("country") for r in data.export(table)} == {country})
    rows = data.export("sx_prompts") + data.export("sx_sources")
    return finish("M05", "SX-O", "country", "overview country breakdown and record countries", checks,
                  rate(sum(not r.get("country") for r in rows), len(rows)) or 0.0,
                  {"overview_per_country": got["countries"], "configured_country": country})


def m06(data: Dataset) -> Measurement:
    rows = data.export("sx_competitors")
    names = [str(r.get("competitor_brand") or "").strip() for r in rows]
    normal = [" ".join(n.casefold().replace("gmbh", "").replace(".", "").split()) for n in names]
    checks = Checks()
    checks.run("every_record_has_a_name", all(names), f"{names.count('')} empty")
    checks.run("records_belong_to_the_scope", all(r.get("country") == data.settings["country"] for r in rows))
    unique = sorted(set(n for n in normal if n))
    own = data.settings["own_brand"].casefold()
    return finish("M06", "SX-C", "competitor record", "geo_sistrix_competitors", checks, missing_field_rate(rows, ("metrics_json",)),
                  {"returned": len(rows), "after_deduplication": len(unique),
                   "own_brand_variants": [n for n, k in zip(names, normal) if k.startswith(own)],
                   "competitors_without_own_brand": len([k for k in unique if not k.startswith(own)])},
                  ["the list is the competitor set SISTRIX returned, not a complete share-of-voice denominator",
                   "records carry only the brand name"])


def daily_series(data: Dataset) -> list[dict[str, Any]]:
    """One row per day: the prompt counts of the configured models added up. A day counts only when every model has a value."""
    country, models = configured(data)
    rows = [r for r in data.export("sx_prompt_counts") if r.get("country", country) == country and code(r["llm_model"]) in models]
    expected = {code(r["llm_model"]) for r in rows}
    days: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        days[str(row["data_date"])[:10]].append(row)
    return [{"data_date": day, "country": country, "prompt_count": sum(r["prompt_count"] for r in group),
             "scope_sha256": "+".join(sorted({r.get("scope_sha256", "") for r in group}))}
            for day, group in sorted(days.items()) if {code(r["llm_model"]) for r in group} == expected]


def m07(data: Dataset) -> Measurement:
    rows = data.export("sx_prompts")
    got = overview(data, "combined_all_models")
    _, models = configured(data)
    expected = sum(got["models"].get(m, 0) for m in models)
    latest = daily_series(data)[-1]
    checks = Checks()
    checks.run("prompt_texts_are_unique_per_model", len({(r["prompt_text"], r.get("llm_model")) for r in rows}) == len(rows))
    checks.run("records_equal_overview_count", len(rows) == expected, f"records {len(rows)} vs overview {expected}")
    checks.run("records_equal_latest_daily_count", len(rows) == latest["prompt_count"],
               f"records {len(rows)} vs {latest['data_date']} {latest['prompt_count']}")
    checks.run("every_record_has_an_answer", all(r.get("has_answer") for r in rows))
    return finish("M07", "SX-P", "returned prompt record", "geo_sistrix_prompts", checks,
                  missing_field_rate(rows), {"returned_records": len(rows), "overview_count_for_models": expected,
                                              "latest_daily_count": latest["prompt_count"]},
                  ["the record count is the size of the available corpus, not a share of all relevant prompts"])


def registered_domain(host: str) -> str:
    parts = host.split(".")
    if len(parts) >= 3 and parts[-2] in {"co", "com", "org", "gv", "ac"} and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def source_rows(data: Dataset) -> list[dict[str, Any]]:
    out = []
    for row in data.export("sx_sources"):
        host = (urlsplit(row.get("source_url") or "").hostname or row.get("source_host") or "").lower()
        out.append({**row, "host": host, "domain": registered_domain(host) if host else ""})
    return out


def m08(data: Dataset) -> Measurement:
    rows = source_rows(data)
    checks = Checks()
    checks.run("every_record_has_a_valid_url", all(r["host"] for r in rows), f"{sum(not r['host'] for r in rows)} without host")
    checks.run("source_urls_are_unique_per_model", len({(r["source_url"], r.get("llm_model")) for r in rows}) == len(rows))
    checks.run("host_and_domain_counts_are_consistent",
               len({r["domain"] for r in rows}) <= len({r["host"] for r in rows}) <= len({r["source_url"] for r in rows}))
    return finish("M08", "SX-S", "cited source record", "geo_sistrix_sources", checks, missing_field_rate(rows, ("source_domain", "response_json")),
                  {"urls": len({r["source_url"] for r in rows}), "hosts": len({r["host"] for r in rows}),
                   "domains": len({r["domain"] for r in rows})},
                  ["the domain is derived from the host; hosts and domains are not read from the source"])


def m09(data: Dataset) -> Measurement:
    rows = source_rows(data)
    amounts = [r.get("amount") for r in rows]
    checks = Checks()
    checks.run("amount_is_numeric_and_non_negative", all(isinstance(a, (int, float)) and a >= 0 for a in amounts))
    good = [a for a in amounts if isinstance(a, (int, float))]
    by_domain: dict[str, float] = defaultdict(float)
    for r in rows:
        by_domain[r["domain"]] += r.get("amount") or 0
    checks.run("domain_amounts_sum_to_total", abs(sum(by_domain.values()) - sum(good)) < 1e-9)
    return finish("M09", "SX-S", "cited source record", "geo_sistrix_sources.amount", checks, missing_field_rate(rows, ("source_domain", "response_json")),
                  {"records": len(rows), "amount_total": sum(good), "largest_domain_amounts":
                   dict(sorted(by_domain.items(), key=lambda kv: -kv[1])[:5])})


def m10(data: Dataset) -> Measurement:
    rows = source_rows(data)
    _, models = configured(data)
    cap = sum(overview(data, "combined_all_models")["models"].get(m, 0) for m in models)
    values = [r.get("prompt_count") for r in rows]
    checks = Checks()
    checks.run("prompt_count_is_a_non_negative_integer", all(isinstance(v, int) and v >= 0 for v in values))
    checks.run("prompt_count_not_above_scope_prompts", all(v <= cap for v in values if isinstance(v, int)), f"scope has {cap}")
    below = [r["source_url"] for r in rows if isinstance(r.get("amount"), (int, float)) and r["amount"] < r.get("prompt_count", 0)]
    return finish("M10", "SX-S", "cited source record", "geo_sistrix_sources.prompt_count", checks, missing_field_rate(rows, ("source_domain", "response_json")),
                  {"records": len(rows), "scope_prompt_count": cap, "prompt_count_sum": sum(v for v in values if isinstance(v, int)),
                   "records_with_amount_below_prompt_count": below[:3], "count_of_such_records": len(below)},
                  ["the sum over sources counts a prompt once per cited source and is not a prompt total"])


def owned(host: str, domains: list[str]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def m11(data: Dataset) -> Measurement:
    rows = source_rows(data)
    own = [r for r in rows if owned(r["host"], data.settings["own_domains"])]
    amount = sum(r.get("amount") or 0 for r in rows)
    checks = Checks()
    checks.run("record_denominator_is_not_zero", bool(rows))
    checks.run("amount_denominator_is_not_zero", amount > 0)
    checks.run("owned_not_above_total", len(own) <= len(rows) and sum(r.get("amount") or 0 for r in own) <= amount)
    return finish("M11", "SX-S", "cited source record", "geo_sistrix_sources", checks, 0.0,
                  {"owned_records": len(own), "records": len(rows), "record_share": rate(len(own), len(rows)),
                   "owned_amount": sum(r.get("amount") or 0 for r in own), "amount": amount,
                   "amount_share": rate(sum(r.get("amount") or 0 for r in own), amount),
                   "owned_urls": sorted(r["source_url"] for r in own)[:10]})


def m12(data: Dataset) -> Measurement:
    rows = source_rows(data)
    checks = Checks()
    observed: dict[str, Any] = {}
    for measure in ("amount", "prompt_count"):
        total = sum(r.get(measure) or 0 for r in rows)
        checks.run(f"{measure}_denominator_is_not_zero", total > 0)
        for level in ("source_url", "host", "domain"):
            grouped: dict[str, float] = defaultdict(float)
            for r in rows:
                grouped[r[level]] += r.get(measure) or 0
            ordered = sorted(grouped.values(), reverse=True)
            shares = {f"top{n}": rate(sum(ordered[:n]), total) for n in (1, 5, 10)}
            checks.run(f"{measure}_{level}_shares_within_zero_and_one",
                       total > 0 and all(0 <= v <= 1 for v in shares.values() if v is not None))
            observed[f"{measure}_by_{level}"] = {**shares, "top": [k for k, _ in sorted(grouped.items(), key=lambda kv: -kv[1])[:3]]}
    return finish("M12", "SX-S", "cited source record", "geo_sistrix_sources", checks, 0.0, observed,
                  ["prompt_count shares divide by a sum that counts a prompt once per source"])


def m13(data: Dataset) -> Measurement:
    rows = daily_series(data)
    window = data.settings["trend_window_days"]
    end = max(dt.date.fromisoformat(r["data_date"][:10]) for r in rows)
    start = end - dt.timedelta(days=window - 1)
    inside = {dt.date.fromisoformat(r["data_date"][:10]): r for r in rows
              if start <= dt.date.fromisoformat(r["data_date"][:10]) <= end and r["prompt_count"] >= 0}
    scopes = {(r["country"], r["scope_sha256"]) for r in inside.values()}
    first, last = inside[min(inside)]["prompt_count"], inside[max(inside)]["prompt_count"]
    units = {f"day_{start + dt.timedelta(days=i)}" for i in range(window)}
    affected = {f"day_{d}": ["no_value"] for d in (start + dt.timedelta(days=i) for i in range(window)) if d not in inside}
    metrics = {"valid_daily_points": len(inside), "scope_break_count": max(len(scopes) - 1, 0),
               "missing_day_rate": 1 - len(inside) / window}
    return Measurement(
        "M13", "SX-PC", "calendar day", "geo_sistrix_prompt_counts", units, set(units), affected, scope_type="source_corpus",
        url_units=False, metrics=metrics, numerator=len(inside),
        observed={"window_start": str(start), "window_end": str(end), "first_value": first, "last_value": last,
                  "absolute_change": last - first, "relative_change": rate(last - first, first),
                  "daily_points_in_the_whole_series": len(rows),
                  "series_starts": min(r["data_date"] for r in rows)},
        limitations=["a change of the tracked prompt set inside the window is not detectable; the scope break count only "
                     "covers the requested scope", "older values are weekly, not daily"],
    )


def gai_sheets(data: Dataset) -> dict[str, list[dict[str, Any]]]:
    sheets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in data.export("gsc_gai"):
        dims = as_object(row["dimensions_json"])
        sheets[dims["sheet"]].append({**row, **dims})
    return sheets


def m14(data: Dataset) -> Measurement:
    sheets = gai_sheets(data)
    totals = {name: sum(r["impressions"] for r in sheets[name]) for name in ("Chart", "Countries", "Devices")}
    checks = Checks()
    checks.run("daily_total_equals_country_total", totals["Chart"] == totals["Countries"], f"{totals['Chart']} vs {totals['Countries']}")
    checks.run("daily_total_equals_device_total", totals["Chart"] == totals["Devices"], f"{totals['Chart']} vs {totals['Devices']}")
    checks.run("impressions_are_non_negative", all(r["impressions"] >= 0 for rows in sheets.values() for r in rows))
    checks.run("ctr_matches_clicks_and_impressions", all(
        r["impressions"] == 0 or abs(r["clicks"] / r["impressions"] - r["ctr"]) <= 0.0006
        for rows in sheets.values() for r in rows))
    days = sorted(dt.date.fromisoformat(str(r["data_date"])[:10]) for r in sheets["Chart"])
    span = (days[-1] - days[0]).days + 1
    daily = {dt.date.fromisoformat(str(r["data_date"])[:10]): r["impressions"] for r in sheets["Chart"]}
    recent = sum(v for d, v in daily.items() if d > days[-1] - dt.timedelta(days=28))
    before = sum(v for d, v in daily.items() if days[-1] - dt.timedelta(days=56) < d <= days[-1] - dt.timedelta(days=28))
    return finish("M14", "GSC-GAI", "exported dimension row", "geo_gsc_gai", checks, 1 - len(days) / span,
                  {"impressions_total": totals["Chart"], "from": str(days[0]), "to": str(days[-1]), "days_with_values": len(days),
                   "last_28_days": recent, "previous_28_days": before, "change_last_28_days": rate(recent - before, before)},
                  ["first-party Google data in the provided export; no reference corpus"], scope="snapshot")


def m15(data: Dataset) -> Measurement:
    sheets = gai_sheets(data)
    total = sum(r["impressions"] for r in sheets["Chart"])
    pages = sorted(sheets["Pages"], key=lambda r: -r["impressions"])
    checks = Checks()
    checks.run("country_total_equals_daily_total", sum(r["impressions"] for r in sheets["Countries"]) == total)
    checks.run("device_total_equals_daily_total", sum(r["impressions"] for r in sheets["Devices"]) == total)
    checks.run("no_single_page_above_the_total", all(r["impressions"] <= total for r in pages))
    checks.run("every_page_row_has_a_page", all(r["page_url"] for r in pages))
    page_sum = sum(r["impressions"] for r in pages)
    return finish("M15", "GSC-GAI", "exported dimension row", "geo_gsc_gai", checks,
                  rate(sum(not r["page_url"] for r in pages), len(pages)) or 0.0,
                  {"impressions_total": total, "page_rows": len(pages), "page_rows_impressions_sum": page_sum,
                   "top_page_share_of_total": rate(pages[0]["impressions"], total),
                   "top10_pages_share_of_total": rate(sum(r["impressions"] for r in pages[:10]), total),
                   "top_pages": [r["page_url"] for r in pages[:3]],
                   "countries": len(sheets["Countries"]), "devices": {r["device"]: r["impressions"] for r in sheets["Devices"]}},
                  ["page rows can sum to more than the total because one AI answer can show several pages; "
                   "this is not treated as an error"], scope="snapshot")


def sentiment(data: Dataset) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    rows = data.export("sentiment")
    overall = next(r for r in rows if r["row_id"] == "overall")
    topics = [r for r in rows if r["row_id"].startswith("topic-")]
    return overall, topics


def net(praise: int, criticism: int) -> float | None:
    return (praise - criticism) / (praise + criticism) * 100 if praise + criticism else None


def m16(data: Dataset) -> Measurement:
    overall, _ = sentiment(data)
    calculated = net(overall["praise_count"], overall["criticism_count"])
    checks = Checks()
    checks.run("counts_are_present", overall["praise_count"] is not None and overall["criticism_count"] is not None)
    checks.run("displayed_score_matches_the_counts", calculated is not None and abs(calculated - overall["displayed_score"]) <= 0.5,
               f"displayed {overall['displayed_score']} vs calculated {calculated}")
    checks.run("score_within_minus_100_and_100", -100 <= overall["displayed_score"] <= 100)
    return finish("M16", "SX-SENT", "sentiment snapshot", "geo_sistrix_sentiment", checks, 0.0,
                  {"praise": overall["praise_count"], "criticism": overall["criticism_count"], "displayed_score": overall["displayed_score"],
                   "calculated_score": calculated, "percentile": overall["percentile"]},
                  ["site-declared snapshot of displayed platforms only"], scope="snapshot")


def m17(data: Dataset) -> Measurement:
    overall, topics = sentiment(data)
    checks = Checks()
    for topic in topics:
        calculated = net(topic["praise_count"], topic["criticism_count"])
        checks.run(f"balance_matches_{topic['topic']}", calculated is not None and abs(calculated - topic["displayed_score"]) <= 0.5,
                   f"displayed {topic['displayed_score']} vs calculated {calculated}")
    shown = sum(t["praise_count"] for t in topics), sum(t["criticism_count"] for t in topics)
    checks.run("topic_praise_not_above_overall", shown[0] <= overall["praise_count"], f"{shown[0]} vs {overall['praise_count']}")
    checks.run("topic_criticism_not_above_overall", shown[1] <= overall["criticism_count"], f"{shown[1]} vs {overall['criticism_count']}")
    uncovered = (overall["praise_count"] - shown[0]) + (overall["criticism_count"] - shown[1])
    return finish("M17", "SX-SENT", "displayed topic", "geo_sistrix_sentiment", checks,
                  rate(max(uncovered, 0), overall["praise_count"] + overall["criticism_count"]) or 0.0,
                  {"topics": len(topics), "topic_praise": shown[0], "topic_criticism": shown[1],
                   "overall_praise": overall["praise_count"], "overall_criticism": overall["criticism_count"]},
                  ["only the top topics are displayed; mentions outside them are the partial share"], scope="snapshot")


FACTORS: dict[str, Callable[[Dataset], Measurement]] = {
    "M01": m01, "M02": m02, "M03": m03, "M04": m04, "M05": m05, "M06": m06, "M07": m07, "M08": m08, "M09": m09,
    "M10": m10, "M11": m11, "M12": m12, "M13": m13, "M14": m14, "M15": m15, "M16": m16, "M17": m17,
}
