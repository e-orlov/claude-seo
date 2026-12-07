#!/usr/bin/env python3
"""Block B: AI visibility of the brand (SISTRIX, sentiment page, Google generative AI export).

Rubric factors use reviewed judgments (`export_judgments_<factor>.ndjson`). The code checks that every excerpt
occurs in the source text, that every score below 1 has a reason, and computes the metrics. Methods:
references/factor-methods-b.md.
"""

from __future__ import annotations

import datetime as dt
import math
import re
from collections import Counter, defaultdict
from html.parser import HTMLParser
from typing import Any, Callable

from analysis_common import AnalysisError, Dataset, Measurement, as_object, rate
from factors_m import Checks, configured, daily_series, gai_sheets, overview
from factors_o import normalize_target

SCORES = (0, 0.5, 1, None)


class Plain(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def plain(html: str) -> str:
    parser = Plain()
    parser.feed(html or "")
    return " ".join(" ".join(parser.parts).split())


def squash(text: str) -> str:
    return " ".join(text.casefold().split())


def answers(data: Dataset) -> dict[str, dict[str, str]]:
    return {r["row_id"]: {"text": plain(r.get("answer_text") or ""), "prompt": r["prompt_text"], "model": r["llm_model"]}
            for r in data.export("sx_answers")}


def brand_pattern(terms: list[str]) -> re.Pattern:
    """A brand term counts only at the start of a word: "x trust" must not match inside "and trust"."""
    return re.compile("|".join(rf"(?<!\w){re.escape(t)}" for t in terms), re.I)


def brand_answers(data: Dataset) -> dict[str, dict[str, str]]:
    pattern = brand_pattern(data.settings["brand_terms"])
    return {k: v for k, v in answers(data).items() if pattern.search(v["text"])}


def comparison_answers(data: Dataset) -> dict[str, dict[str, str]]:
    names = [n.casefold() for n in data.settings["competitor_names"]]
    return {k: v for k, v in brand_answers(data).items() if any(n in v["text"].casefold() for n in names)}


def wilson(positive: int, total: int, z: float = 1.959964) -> tuple[float, float]:
    if total == 0:
        return (0.0, 1.0)
    p = positive / total
    centre = p + z * z / (2 * total)
    spread = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    denominator = 1 + z * z / total
    return ((centre - spread) / denominator, (centre + spread) / denominator)


def judgments(data: Dataset, name: str, texts: dict[str, str], universe: set[str]) -> dict[str, dict[str, Any]]:
    """Load reviewed judgments and check them against the source texts."""
    rows = {r["unit_id"]: r for r in data.export(f"judgments_{name}")}
    unknown = set(rows) - universe
    if unknown:
        raise AnalysisError(f"{name.upper()}: judgments for units outside the universe: {sorted(unknown)}")
    for unit, row in rows.items():
        if squash(row["excerpt"]) not in squash(texts[unit]):
            raise AnalysisError(f"{name.upper()}: excerpt of {unit} does not occur in the source text")
    return rows


def rubric(data: Dataset, factor_id: str, universe_texts: dict[str, str], source: str, grain: str, extra: dict[str, Any] | None = None,
           limitations: list[str] | None = None) -> Measurement:
    rows = judgments(data, factor_id.lower(), universe_texts, set(universe_texts))
    scores: dict[str, float] = {}
    weak: dict[str, list[str]] = {}
    for unit, row in rows.items():
        values = row["scores"]
        if any(v not in SCORES for v in values.values()):
            raise AnalysisError(f"{factor_id}: score outside 0, 0.5, 1 or not applicable in {unit}")
        applicable = [v for v in values.values() if v is not None]
        if not applicable:
            raise AnalysisError(f"{factor_id}: {unit} has no applicable dimension")
        reasons = row.get("reasons") or {}
        for dimension, value in values.items():
            if value in (0, 0.5) and not reasons.get(dimension):
                raise AnalysisError(f"{factor_id}: {unit} {dimension} below 1 without a reason")
        scores[unit] = 100 * sum(applicable) / len(applicable)
        below = [f"{d}: {reasons[d]}" for d, v in values.items() if v in (0, 0.5)]
        if scores[unit] < 80:
            weak[unit] = [("fail" if scores[unit] < 50 else "warning")] + below
        elif below:
            pass
    ordered = sorted(scores.values())
    mid = len(ordered) // 2
    median = None if not ordered else ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2
    fails = {u for u, r in weak.items() if r[0] == "fail"}
    metrics = None
    if ordered:
        metrics = {"median_rubric_score": median, "fail_rate": rate(len(fails), len(scores)),
                   "warning_rate": rate(len(weak) - len(fails), len(scores)), "critical_fail_count": 0}
    return Measurement(
        factor_id, source, grain, f"export_judgments_{factor_id.lower()}", set(universe_texts), set(scores), weak, url_units=False,
        metrics=metrics, scope_type="source_corpus",
        observed={"unit_scores": {u: round(s, 1) for u, s in sorted(scores.items())},
                  "judged_units": len(scores), "universe_units": len(universe_texts), **(extra or {})},
        limitations=["rubric judgments by a reviewer from the answer text" + truth_note(data),
                     "answers carry no URL cluster, so the critical-cluster count is zero by construction",
                     *(limitations or [])],
        confidence_cap="medium",
    )


def truth_note(data: Dataset) -> str:
    return "" if data.settings["site_truth_available"] else "; no site-declared truth source exists for this run"


def b01(data: Dataset) -> Measurement:
    country, models = configured(data)
    checks, warnings = Checks(), []
    scopes = [overview(data, s) for s in ("brand_all_models", "domain_all_models", "combined_all_models")]
    checks.run("overview_countries_are_the_configured_country", all(set(s["countries"]) == {country} for s in scopes))
    checks.run("prompt_and_source_records_use_the_configured_scope", all(
        r.get("country") == country and code(r.get("llm_model")) in models for t in ("sx_prompts", "sx_sources") for r in data.export(t)))
    rows = data.export("sx_overview")
    checks.run("overview_brand_and_domain_equal_the_audit_scope", all(
        r["brand"].casefold() == data.settings["own_brand"].casefold() and r["domain"] in data.settings["own_domains"] for r in rows))
    sentiment_brand = {r["brand"] for r in data.export("sentiment")}
    checks.run("sentiment_brand_equals_the_audit_brand", {b.casefold() for b in sentiment_brand} == {data.settings["own_brand"].casefold()})
    if any(set(s["models"]) - set(models) for s in scopes):
        warnings.append("overview lists models beyond the configured ones; only the configured models are used")
    domain_scope = next(r for r in rows if r["visibility_scope"] == "domain_prompt_count_series")
    domain_overview = count_for(data, "domain_all_models")
    if domain_overview != domain_scope["prompt_count"]:
        warnings.append(f"domain-only count of the overview ({domain_overview}) differs from the latest daily value "
                        f"({domain_scope['prompt_count']}) of the same scope")
    platforms = {r["platform"] for r in data.export("sentiment") if r.get("platform") and r["row_id"].startswith("platform-")}
    if not {"chatgpt"} <= {p.casefold().replace(" ", "") for p in platforms}:
        warnings.append(f"sentiment snapshot shows {sorted(platforms)}, not the configured model; examples name other platforms too")
    if not any(r.get("domain") for r in data.export("sx_competitors")):
        warnings.append("competitor read carries the brand only, no domain")
    failed = set(checks.failed)
    return Measurement(
        "B01", "SX-O", "SISTRIX artifact", "geo_sistrix_* scope fields", checks.universe | {f"warning_{i}" for i in range(len(warnings))},
        checks.analyzed | {f"warning_{i}" for i in range(len(warnings))},
        {**checks.failed, **{f"warning_{i}": [w] for i, w in enumerate(warnings)}}, url_units=False, scope_type="snapshot",
        metrics={"scope_mismatch_count": len(failed), "scope_warning_count": len(warnings)},
        observed={"warnings": warnings, "mismatches": sorted(failed)},
        limitations=["warnings are non-material omissions or ambiguous fields, not conflicts"],
    )


def code(model: str | None) -> str | None:
    return {"ai_mode": "aimode"}.get(model, model)


def count_for(data: Dataset, scope: str) -> int:
    _, models = configured(data)
    return sum(overview(data, scope)["models"].get(m, 0) for m in models)


def series_value(rows: list[dict[str, Any]], day: str) -> int | None:
    return next((r["prompt_count"] for r in rows if str(r["date"])[:10] == day), None)


def latest_value(rows: list[dict[str, Any]]) -> int:
    return max(rows, key=lambda r: str(r["date"]))["prompt_count"]


def series_of(data: Dataset, scope: str) -> list[dict[str, Any]]:
    if scope == "combined":
        return [{"date": r["data_date"], "prompt_count": r["prompt_count"]} for r in daily_series(data)]
    row = next(r for r in data.export("sx_overview") if r["visibility_scope"] == f"{scope}_prompt_count_series")
    return (as_object(row["response_json"]) or {})["count"]


def count_with_baseline(data: Dataset, factor_id: str, scope: str, source: str = "SX-O") -> Measurement:
    observed = count_for(data, f"{scope}_all_models")
    series = series_of(data, scope)
    baseline_day = data.settings["baseline_date"]
    baseline = series_value(series, baseline_day)
    comparable = baseline not in (None, 0) and latest_value(series) == observed
    metrics: dict[str, Any] = {"observed_count": observed, "comparable_baseline_available": bool(comparable)}
    unavailable = frozenset()
    limitations = ["SISTRIX observed prompts, not all relevant user prompts; no invented denominator"]
    if comparable:
        metrics["change_rate"] = (observed - baseline) / baseline
    else:
        unavailable = frozenset({"change_rate"})
        limitations.append(f"the daily series (latest {latest_value(series)}) does not reproduce the overview count ({observed}); "
                           "the scope is not identical, so no change is calculated")
    return Measurement(
        factor_id, source, "prompt count", "geo_sistrix_overview and the daily series", {"observed"}, {"observed"}, {}, url_units=False,
        scope_type="snapshot", metrics=metrics, unavailable=unavailable, counts=(None, None),
        observed={"scope": scope, "observed_count": observed, "baseline_date": baseline_day, "baseline_value": baseline,
                  "series_latest": latest_value(series), "all_models": overview(data, f"{scope}_all_models")["models"]},
        limitations=limitations,
    )


def b02(data: Dataset) -> Measurement: return count_with_baseline(data, "B02", "brand")
def b03(data: Dataset) -> Measurement: return count_with_baseline(data, "B03", "domain")
def b04(data: Dataset) -> Measurement: return count_with_baseline(data, "B04", "combined")


def b06(data: Dataset) -> Measurement:
    _, models = configured(data)
    got = overview(data, "combined_all_models")["models"]
    covered = {m for m in models if got.get(m, 0) > 0}
    return Measurement(
        "B06", "SX-O", "configured model", "geo_sistrix_overview per-model counts", set(models), set(models),
        {m: ["no_results"] for m in set(models) - covered}, url_units=False, scope_type="source_corpus",
        metrics={"target_coverage_rate": rate(len(covered), len(models))}, counts=(len(covered), len(models)),
        observed={"configured_models": models, "models_with_results_beyond_the_configuration": sorted(set(got) - set(models))},
        limitations=["only models with results for the audited scope are listed; the catalog of available models is not"],
    )


def b07(data: Dataset) -> Measurement:
    country, _ = configured(data)
    got = overview(data, "combined_all_models")["countries"]
    return Measurement(
        "B07", "SX-O", "configured country", "geo_sistrix_overview per-country counts", {country}, {country},
        {} if got.get(country, 0) > 0 else {country: ["no_results"]}, url_units=False, scope_type="source_corpus",
        metrics={"target_coverage_rate": 1.0 if got.get(country, 0) > 0 else 0.0}, counts=(int(got.get(country, 0) > 0), 1),
        observed={"countries_with_results": got},
    )


def complete_prompt(row: dict[str, Any]) -> bool:
    return all(row.get(k) for k in ("prompt_text", "llm_model", "country")) and bool(row.get("has_answer"))


def b08(data: Dataset) -> Measurement:
    rows = data.export("sx_prompts")
    _, models = configured(data)
    expected = sum(overview(data, "combined_all_models")["models"].get(m, 0) for m in models)
    complete = [r for r in rows if complete_prompt(r)]
    return Measurement(
        "B08", "SX-P", "prompt record", "geo_sistrix_prompts", {f"expected_{i}" for i in range(expected)},
        {f"expected_{i}" for i in range(min(len(complete), expected))}, {}, url_units=False, scope_type="source_corpus",
        metrics={"record_coverage_rate": rate(min(len(complete), expected), expected)}, counts=(min(len(complete), expected), expected),
        observed={"returned": len(rows), "complete": len(complete), "expected_from_overview": expected},
        limitations=["the expected count is the overview count of the configured scope, a platform-defined corpus"],
    )


def b09(data: Dataset) -> Measurement:
    rows = data.export("sx_prompts")
    ids = {r["row_id"] for r in rows}
    nonempty = {r["row_id"] for r in rows if r.get("has_answer")}
    return Measurement(
        "B09", "SX-P", "prompt record", "geo_sistrix_prompts.answer_text", ids, ids, {u: ["empty_answer"] for u in ids - nonempty},
        url_units=False, scope_type="source_corpus", metrics={"nonempty_text_rate": rate(len(nonempty), len(ids))},
        counts=(len(nonempty), len(ids)), observed={"records": len(ids)},
    )


def b10(data: Dataset) -> Measurement:
    units = brand_answers(data)
    return rubric(data, "B10", {k: v["text"] for k, v in units.items()}, "SX-P", "brand-containing answer",
                  limitations=["sentiment-page examples are not scored here; see B15"])


def b13(data: Dataset) -> Measurement:
    units = comparison_answers(data)
    return rubric(data, "B13", {k: v["text"] for k, v in units.items()}, "SX-P", "answer with brand and competitor")


def b16(data: Dataset) -> Measurement:
    units = comparison_answers(data)
    return rubric(data, "B16", {k: v["text"] for k, v in units.items()}, "SX-P", "answer with brand and alternatives")


def b14(data: Dataset) -> Measurement:
    units = brand_answers(data)
    rows = judgments(data, "b14", {k: v["text"] for k, v in units.items()}, set(units))
    flagged = {u for u, r in rows.items() if r["prominent"]}
    names = [squash(n) for n in (data.settings["own_brand"], *data.settings["brand_terms"])]
    branded = {u for u, v in units.items() if any(n in squash(v["prompt"]) for n in names)}
    free = set(rows) - branded
    by_model = {model: {"judged": 0, "prominent": 0, "source_only": 0} for model in sorted({units[u]["model"] for u in rows})}
    for unit, row in rows.items():
        counts = by_model[units[unit]["model"]]
        counts["judged"] += 1
        counts["prominent"] += bool(row["prominent"])
        counts["source_only"] += bool(row.get("source_only"))
    return Measurement(
        "B14", "SX-P", "brand-containing answer", "export_judgments_b14", set(units), set(rows), {u: [rows[u]["reason"]] for u in set(rows) - flagged},
        url_units=False, scope_type="source_corpus", metrics={"prominent_answer_rate": rate(len(flagged), len(rows))},
        counts=(len(flagged), len(rows)),
        observed={"prominent": len(flagged), "judged": len(rows), "prompts_naming_the_brand": len(branded),
                  "prominent_in_prompts_without_the_brand": len(flagged & free), "prompts_without_the_brand": len(free), "by_model": by_model},
        limitations=["prominence means the lead, a top-three list position or the primary recommendation; prompts that name the brand "
                     "make a lead mention likely"], confidence_cap="medium",
    )


def theme_rows(data: Dataset) -> dict[str, dict[str, Any]]:
    themes: dict[str, dict[str, Any]] = {}
    rows = data.export("sentiment")
    for r in rows:
        parts = r["row_id"].split("-")
        if parts[0] == "theme":
            key = f"{parts[1]}-{parts[2]}"
            themes[key] = {"label": r["topic"], "kind": parts[1], "mentions": r["praise_count"] or r["criticism_count"] or 0,
                           "examples": [], "sources": []}
    for r in rows:
        parts = r["row_id"].split("-")
        if parts[0] in ("example", "source"):
            themes[f"{parts[1]}-{parts[2]}"][parts[0] + "s"].append(r)
    return themes


def b15(data: Dataset) -> Measurement:
    themes = theme_rows(data)
    texts = {k: " ".join(e["quote_text"] or "" for e in t["examples"]) for k, t in themes.items()}
    rows = judgments(data, "b15", texts, set(themes))
    truth = data.settings["site_truth_available"]
    if truth:
        raise AnalysisError("B15: a site-declared truth source is configured but no comparison method exists")
    scores, weak = {}, {}
    for key, theme in themes.items():
        if key not in rows:
            continue
        platforms = {e["platform"] for e in theme["examples"]}
        r1 = 1.0 if theme["examples"] and all(e["quote_text"] for e in theme["examples"]) else 0.0
        r2 = 1.0  # no truth source: the attribute is marked externally unverified in the evidence
        r3 = float(rows[key]["scope_score"])
        r4 = 1.0 if theme["mentions"] >= 2 and len(platforms) >= 2 else 0.5 if theme["mentions"] >= 2 else 0.0
        scores[key] = 100 * (r1 + r2 + r3 + r4) / 4
        reasons = []
        if r3 < 1:
            reasons.append(f"scope: {rows[key]['reason']}")
        if r4 < 1:
            reasons.append("repetition: " + ("two mentions on one platform" if r4 else "one mention only"))
        if scores[key] < 80:
            weak[key] = ["fail" if scores[key] < 50 else "warning", *reasons]
    ordered = sorted(scores.values())
    mid = len(ordered) // 2
    fails = {k for k, v in weak.items() if v[0] == "fail"}
    metrics = None
    if ordered:
        metrics = {"median_rubric_score": ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2,
                   "fail_rate": rate(len(fails), len(scores)), "warning_rate": rate(len(weak) - len(fails), len(scores)),
                   "critical_fail_count": 0}
    return Measurement(
        "B15", "SX-SENT", "sentiment theme", "geo_sistrix_sentiment themes and examples", set(themes), set(scores), weak,
        url_units=False, scope_type="snapshot", metrics=metrics,
        observed={"unit_scores": {k: round(v, 1) for k, v in sorted(scores.items())},
                  "themes": {k: {"label": t["label"], "mentions": t["mentions"], "platforms": sorted({e["platform"] for e in t["examples"]})}
                             for k, t in themes.items()}},
        limitations=["every attribute is marked externally unverified" + truth_note(data),
                     "repetition counts the mentions SISTRIX displays, not independent prompts"],
        confidence_cap="medium",
    )


def b17(data: Dataset) -> Measurement:
    claims = set(brand_answers(data))
    return Measurement(
        "B17", "SX-P", "AI brand claim", "no site-declared truth fields", claims, set(), {}, url_units=False, counts=(None, None),
        limitations=["no site-declared truth source (products, audiences, prices, regions) is configured, so no claim can be "
                     "matched exactly"],
    )


def sentiment_overall(data: Dataset) -> dict[str, Any]:
    return next(r for r in data.export("sentiment") if r["row_id"] == "overall")


def wilson_factor(data: Dataset, factor_id: str) -> Measurement:
    row = sentiment_overall(data)
    positive, negative = row["praise_count"], row["criticism_count"]
    low, high = wilson(positive, positive + negative)
    return Measurement(
        factor_id, "SX-SENT", "sentiment mention", "geo_sistrix_sentiment overall row", {"mentions"}, {"mentions"}, {}, url_units=False,
        scope_type="snapshot", metrics={"positive_count": positive, "negative_count": negative, "wilson_lower_95": low, "wilson_upper_95": high},
        counts=(positive, positive + negative),
        observed={"positive_share": rate(positive, positive + negative), "displayed_score": row["displayed_score"]},
        limitations=["snapshot of the displayed platforms; neutral mentions are not shown and are excluded"],
    )


def b18(data: Dataset) -> Measurement: return wilson_factor(data, "B18")
def b20(data: Dataset) -> Measurement: return wilson_factor(data, "B20")


def b19(data: Dataset) -> Measurement:
    platforms = {r["platform"] for r in data.export("sentiment") if r["row_id"].startswith("platform-")}
    return Measurement(
        "B19", "SX-SENT", "displayed platform", "geo_sistrix_sentiment platform rows", platforms, set(), {}, url_units=False,
        counts=(None, None), observed={"platform_scores": {r["platform"]: r["displayed_score"] for r in data.export("sentiment")
                                                           if r["row_id"].startswith("platform-")}},
        limitations=["the page shows a net score per platform but no praise and criticism counts, so no interval can be calculated"],
    )


def b21(data: Dataset) -> Measurement:
    topics = [r for r in data.export("sentiment") if r["row_id"].startswith("topic-")]
    material = [t for t in topics if t["praise_count"] + t["criticism_count"] > 0]
    critical_names = set(data.settings["sentiment_critical_topics"])
    intervals = {t["topic"]: wilson(t["praise_count"], t["praise_count"] + t["criticism_count"]) for t in material}
    negative = {k for k, (lo, hi) in intervals.items() if hi < 0.5}
    positive = {k for k, (lo, hi) in intervals.items() if lo > 0.5}
    return Measurement(
        "B21", "SX-SENT", "displayed topic", "geo_sistrix_sentiment topic rows", {t["topic"] for t in topics}, set(intervals), {},
        url_units=False, scope_type="snapshot",
        metrics={"material_group_count": len(material), "reliably_negative_group_rate": rate(len(negative), len(material)),
                 "reliably_positive_group_rate": rate(len(positive), len(material)),
                 "critical_negative_group_count": len(negative & critical_names)},
        counts=(len(positive), len(material)),
        observed={"intervals": {k: [round(lo, 3), round(hi, 3)] for k, (lo, hi) in intervals.items()},
                  "reliably_positive": sorted(positive), "reliably_negative": sorted(negative)},
        limitations=["no topic is configured as strategically critical, so the critical count is zero", "small groups have wide intervals"],
    )


def b22(data: Dataset) -> Measurement:
    themes = theme_rows(data)
    weak = {k: t for k, t in themes.items() if t["kind"] == "weakness" and t["examples"]}
    texts = {k: " ".join(e["quote_text"] or "" for e in t["examples"]) for k, t in themes.items()}
    rows = judgments(data, "b22", texts, set(weak))
    critical = {k for k, r in rows.items() if r["critical"]}
    return Measurement(
        "B22", "SX-SENT", "sentiment theme", "geo_sistrix_sentiment themes", set(themes), set(themes), {k: [rows[k]["reason"]] for k in critical},
        url_units=False, scope_type="snapshot",
        metrics={"weak_theme_count": len(weak), "weak_theme_share": rate(len(weak), len(themes)), "critical_weak_theme_count": len(critical)},
        counts=(len(weak), len(themes)),
        observed={"weak_themes": {k: t["label"] for k, t in weak.items()},
                  "strong_themes": {k: t["label"] for k, t in themes.items() if t["kind"] == "strength"},
                  "critical_weak_themes": {k: themes[k]["label"] for k in sorted(critical)}},
        limitations=["critical means a theme about price, service, safety, legal, eligibility or product facts, as judged by a reviewer"],
        confidence_cap="medium",
    )


def b23(data: Dataset) -> Measurement:
    overall = sentiment_overall(data)
    return Measurement(
        "B23", "SX-SENT", "benchmark group", "geo_sistrix_sentiment overall percentile", {"benchmark"}, {"benchmark"}, {}, url_units=False,
        scope_type="snapshot", metrics={"benchmark_percentile": overall["percentile"]}, counts=(None, None),
        observed=dict(data.settings.get("sentiment_benchmark", {})),
        limitations=["percentile as displayed by SISTRIX; the comparison group is its own selection"],
    )


def b24(data: Dataset) -> Measurement:
    themes = theme_rows(data)
    complete = {k for k, t in themes.items() if t["examples"] and all(e["platform"] and e["quote_text"] for e in t["examples"])
                and t["sources"] and all(s["source_url"] and s["source_type"] for s in t["sources"])}
    # confusable_name_patterns: spellings of other companies that a platform may take for the brand.
    patterns = data.settings.get("confusable_name_patterns", [])
    confused = sorted({s["source_url"] for t in themes.values() for s in t["sources"]
                       if any(re.search(p, s["source_url"], re.I) for p in patterns)
                       and not any(term.casefold() in s["source_url"].casefold() for term in data.settings["brand_terms"])})
    return Measurement(
        "B24", "SX-SENT", "sentiment theme", "geo_sistrix_sentiment examples and sources", set(themes), set(complete),
        {k: ["incomplete_record"] for k in set(themes) - complete}, url_units=False, scope_type="snapshot",
        metrics={"record_coverage_rate": rate(len(complete), len(themes))}, counts=(len(complete), len(themes)),
        observed={"themes": len(themes), "sources": sum(len(t["sources"]) for t in themes.values()),
                  "sources_that_seem_to_concern_another_company": confused},
        limitations=["completeness only"],
    )


def b25(data: Dataset) -> Measurement:
    m = count_with_baseline(data, "B25", "combined", "SX-PC")
    m.metrics = {k: v for k, v in (m.metrics or {}).items() if k != "observed_count"}
    return m


def b26(data: Dataset) -> Measurement:
    sheets = gai_sheets(data)
    daily = {dt.date.fromisoformat(str(r["data_date"])[:10]): r["impressions"] for r in sheets["Chart"]}
    last = max(daily)
    recent = sum(v for d, v in daily.items() if d > last - dt.timedelta(days=28))
    before = sum(v for d, v in daily.items() if last - dt.timedelta(days=56) < d <= last - dt.timedelta(days=28))
    total = int(sum(daily.values()))
    comparable = before > 0
    return Measurement(
        "B26", "GSC-GAI", "export dimension row", "geo_gsc_gai daily rows", {"window"}, {"window"}, {}, url_units=False, scope_type="snapshot",
        metrics={"observed_count": total, "comparable_baseline_available": comparable, **({"change_rate": (recent - before) / before} if comparable else {})},
        unavailable=frozenset() if comparable else frozenset({"change_rate"}), counts=(None, None),
        observed={"from": str(min(daily)), "to": str(last), "last_28_days": recent, "previous_28_days": before},
        limitations=["both windows come from the same export; the change compares the last 28 days with the 28 days before"],
    )


def b27(data: Dataset) -> Measurement:
    hosts = data.settings["internal_hosts"]
    pages = {normalize_target(r["page_url"], hosts) for r in gai_sheets(data)["Pages"] if r["page_url"]}
    universe = {u for u in data.expected_ok() if data.is_critical(u)}
    covered = {u for u in universe if normalize_target(u, hosts) in pages}
    return Measurement(
        "B27", "GSC-GAI", "critical-cluster landing page", "geo_gsc_gai Pages rows joined to geo_sf_urls", universe, set(universe),
        {u: ["no_generative_ai_impressions"] for u in universe - covered}, url_units=True, scope_type="snapshot",
        metrics={"target_coverage_rate": rate(len(covered), len(universe))}, counts=(len(covered), len(universe)),
        observed={"critical_pages": len(universe), "with_impressions": len(covered), "page_rows_in_export": len(pages)},
        limitations=["join key: https, www host, no fragment, no trailing slash (normalized exact)",
                     "the page sheet of the export holds up to 1000 rows; this one has " + ("fewer" if len(pages) < 1000 else "reached that limit")],
        confidence_cap="medium",
    )


def b11(data: Dataset) -> Measurement:
    rows = data.export("sx_sources")
    complete = [r for r in rows if r.get("source_url") and r.get("amount") is not None and r.get("prompt_count") is not None]
    return Measurement(
        "B11", "SX-S", "cited source record", "geo_sistrix_sources", {r["row_id"] for r in rows}, {r["row_id"] for r in complete}, {},
        url_units=False, scope_type="source_corpus", metrics={"record_coverage_rate": rate(len(complete), len(rows))},
        counts=(len(complete), len(rows)),
        observed={"returned": len(rows), "complete": len(complete), "requested_limit": 1000},
        limitations=["the expected count is unknown; " + ("the read returned fewer rows than its limit, so pagination is complete"
                                                  if len(rows) < 1000 else "the read reached its limit, so rows may be missing")],
    )


def b12(data: Dataset) -> Measurement:
    names = [r["competitor_brand"] for r in data.export("sx_competitors")]
    return Measurement(
        "B12", "SX-C", "competitor record", "geo_sistrix_competitors", set(names), set(names), {}, url_units=False,
        metrics={"normative_baseline_available": False}, unavailable=frozenset({"normative_grade"}), counts=(None, None),
        observed={"records": len(names), "names": names[:40]},
        limitations=["inventory only: no approved baseline gives a direction"],
    )


FACTORS: dict[str, Callable[[Dataset], Measurement]] = {
    "B01": b01, "B02": b02, "B03": b03, "B04": b04, "B06": b06, "B07": b07, "B08": b08, "B09": b09, "B10": b10, "B11": b11,
    "B12": b12, "B13": b13, "B14": b14, "B15": b15, "B16": b16, "B17": b17, "B18": b18, "B19": b19, "B20": b20, "B21": b21,
    "B22": b22, "B23": b23, "B24": b24, "B25": b25, "B26": b26, "B27": b27,
}
