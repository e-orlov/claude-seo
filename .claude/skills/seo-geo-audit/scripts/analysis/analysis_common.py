#!/usr/bin/env python3
"""Shared inputs, result building and output of the GEO factor analysis.

Factor code works on NDJSON exports of the staged run tables and writes NDJSON
rows for the result tables of the contract. It opens no database and calls no
external source.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit

import re

SCRIPT_ROOT = Path(__file__).resolve()
GEO_DIR = SCRIPT_ROOT.parents[4] / "geo-audit"
sys.path.insert(0, str(GEO_DIR / "scripts"))

from geo_common import canonical_sha256  # noqa: E402

INPUT_TABLES = (
    "urls", "clusters_horizontal", "clusters_vertical", "memberships",
    "html_raw", "html_rendered", "html_parity", "psi", "gsc_inspection", "agents",
)


class AnalysisError(Exception):
    """An input or a result violates the analysis contract."""


def read_ndjson(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise AnalysisError(f"Missing analysis input: {path}")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def as_object(value: Any) -> Any:
    """JSON columns may be exported either as objects or as JSON strings."""
    return json.loads(value) if isinstance(value, str) else value


@dataclass
class Dataset:
    run_id: str
    settings: dict[str, Any]
    artifacts: dict[str, dict[str, str]]
    urls: dict[str, dict[str, Any]]
    clusters: dict[str, dict[str, Any]]
    vertical: dict[str, str]
    memberships: dict[str, list[str]]
    html_raw: dict[str, dict[str, Any]]
    html_rendered: dict[str, dict[str, Any]]
    parity: dict[str, dict[str, dict[str, Any]]]
    psi: list[dict[str, Any]]
    inspection: dict[str, dict[str, Any]]
    agents: list[dict[str, Any]]
    exports: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    crawl_universe_sha256: str = ""

    def __post_init__(self) -> None:
        self.crawl_universe_sha256 = hashlib.sha256("\n".join(sorted(self.html_urls())).encode("utf-8")).hexdigest()

    def export(self, name: str) -> list[dict[str, Any]]:
        if name not in self.exports:
            raise AnalysisError(f"Missing crawl export: {name}")
        return self.exports[name]

    def html_urls(self) -> list[str]:
        return [url for url, row in self.urls.items() if row["is_html"]]

    def excluded(self, url: str) -> bool:
        path = urlsplit(url).path
        return any(re.search(pattern, path) for pattern in self.settings["intentionally_excluded_path_patterns"])

    def expected_indexable(self) -> set[str]:
        """HTML URLs of the crawl minus the path patterns excluded on purpose, in any status."""
        return {url for url in self.html_urls() if not self.excluded(url)}

    def expected_ok(self) -> set[str]:
        return {url for url in self.expected_indexable() if self.urls[url]["status_code"] == 200}

    def is_critical(self, url: str) -> bool:
        row = self.clusters.get(url)
        return bool(row) and row["business_criticality"] == "critical" and row["pattern_confirmation_status"] == "confirmed"


def load_dataset(input_dir: Path, settings: dict[str, Any]) -> Dataset:
    tables = {name: read_ndjson(input_dir / f"{name}.ndjson") for name in INPUT_TABLES}
    artifacts = json.loads((input_dir / "artifacts.json").read_text(encoding="utf-8"))
    run_ids = {row["run_id"] for rows in tables.values() for row in rows}
    if len(run_ids) != 1:
        raise AnalysisError(f"Inputs must belong to exactly one run, found {sorted(run_ids)}")
    memberships: dict[str, list[str]] = defaultdict(list)
    for row in tables["memberships"]:
        memberships[row["normalized_page_url"]].append(row["cluster_id"])
    parity: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in tables["html_parity"]:
        parity[row["normalized_page_url"]][row["dimension"]] = row

    def by_url(name: str) -> dict[str, dict[str, Any]]:
        return {row["normalized_page_url"]: row for row in tables[name]}

    def html(name: str) -> dict[str, dict[str, Any]]:
        return {row["normalized_page_url"]: as_object(row["extracted_fields_json"]) for row in tables[name]}

    return Dataset(
        run_id=run_ids.pop(), settings=settings, artifacts=artifacts, urls=by_url("urls"),
        clusters=by_url("clusters_horizontal"),
        vertical={row["normalized_page_url"]: row["vertical_cluster"] for row in tables["clusters_vertical"]},
        memberships=dict(memberships), html_raw=html("html_raw"), html_rendered=html("html_rendered"),
        parity=dict(parity), psi=tables["psi"], inspection=by_url("gsc_inspection"), agents=tables["agents"],
        exports={path.stem[len("export_"):]: read_ndjson(path) for path in sorted(input_dir.glob("export_*.ndjson"))},
    )


@dataclass
class Measurement:
    """What one factor method observed, before it is shaped into contract rows."""

    factor_id: str
    source_code: str
    grain: str
    locator: str
    universe: set[str]
    analyzed: set[str]
    affected: dict[str, list[str]]
    scope_type: str = "full"
    url_units: bool = True
    metrics: dict[str, float | int | bool] | None = None
    numerator: int | None = None
    observed: dict[str, Any] = field(default_factory=dict)
    limitations: list[str] = field(default_factory=list)
    confidence_cap: str = "high"
    artifact: str | None = None
    # Canonical metrics that cannot be calculated, e.g. a change without a comparable baseline.
    unavailable: frozenset[str] = frozenset()
    # Evidence numerator and denominator when they differ from affected/analyzed; (None, None) for comparisons.
    counts: tuple[int | float | None, int | float | None] | None = None


def rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def prevalence_metrics(data: Dataset, m: Measurement) -> dict[str, Any]:
    critical = {u for u in m.analyzed if m.url_units and data.is_critical(u)}
    hit = critical & set(m.affected)
    return {
        "affected_count": len(m.affected),
        "analyzed_count": len(m.analyzed),
        "issue_rate": rate(len(m.affected), len(m.analyzed)),
        "critical_affected_count": len(hit),
        "critical_issue_rate": rate(len(hit), len(critical)) or 0.0,
    }


def cap(first: str, second: str) -> str:
    order = ["low", "medium", "high"]
    return order[min(order.index(first), order.index(second))]


def cluster_rows(data: Dataset, m: Measurement, entry: dict[str, Any]) -> list[dict[str, Any]]:
    if not (m.url_units and entry["cluster_applicable"]):
        return []
    groups: dict[str, set[str]] = defaultdict(set)
    for url in m.universe:
        for cluster_id in data.memberships.get(url, []):
            groups[cluster_id].add(url)
        label = (data.clusters.get(url) or {}).get("semantic_label")
        if label:
            groups[f"content:{label}"].add(url)
    rows = []
    for cluster_id, members in sorted(groups.items()):
        analyzed = members & m.analyzed
        affected = analyzed & set(m.affected)
        rows.append({
            "run_id": data.run_id, "factor_id": m.factor_id, "cluster_id": cluster_id,
            "affected_count": len(affected), "analyzed_count": len(analyzed),
            "affected_rate": rate(len(affected), len(analyzed)), "applicable_universe_count": len(members),
            "coverage_rate": len(analyzed) / len(members), "crawl_universe_sha256": data.crawl_universe_sha256,
        })
    return rows


def build_rows(data: Dataset, m: Measurement, entry: dict[str, Any], method_fingerprint: str) -> dict[str, list[dict[str, Any]]]:
    """Shape one measurement into the contract tables and check it against the factor catalog."""
    if not m.analyzed <= m.universe or not set(m.affected) <= m.analyzed:
        raise AnalysisError(f"{m.factor_id}: affected must be within analyzed, analyzed within the universe")
    if m.source_code not in entry["primary_sources"]:
        raise AnalysisError(f"{m.factor_id}: {m.source_code} is not a primary source")
    artifact = data.artifacts.get(m.artifact or m.source_code)
    if artifact is None:
        raise AnalysisError(f"{m.factor_id}: no collected artifact for {m.artifact or m.source_code}")
    coverage = len(m.analyzed) / len(m.universe) if m.universe else 0.0
    if not m.universe:
        status, applicability = "not_applicable", "not_applicable"
    elif not m.analyzed:
        status, applicability = "not_determined", "applicable"
    else:
        status, applicability = ("measured" if coverage == 1 else "partially_measured"), "applicable"
    metrics: dict[str, Any] = {}
    if status in ("measured", "partially_measured"):
        metrics = m.metrics if m.metrics is not None else prevalence_metrics(data, m)
        expected = {item["name"]: item["type"] for item in entry["canonical_metrics"]}
        if set(metrics) | set(m.unavailable) != set(expected) or set(metrics) & set(m.unavailable):
            raise AnalysisError(f"{m.factor_id}: metrics {sorted(metrics)} differ from catalog {sorted(expected)}")
    limitations = list(m.limitations)
    confidence = "ND"
    if m.unavailable and status == "measured":
        status = "partially_measured"
        limitations.append(f"metrics not calculable: {sorted(m.unavailable)}")
    if status in ("measured", "partially_measured"):
        confidence = cap(m.confidence_cap, artifact.get("confidence_cap", "high"))
        if coverage < entry["coverage_gate"]["minimum_rate"]:
            confidence = cap(confidence, "low")
            limitations.append(f"coverage {coverage:.1%} is below the factor gate of {entry['coverage_gate']['minimum_rate']:.0%}")
    limitations += artifact.get("limitations", [])
    result = {
        "run_id": data.run_id, "factor_id": m.factor_id, "applicability": applicability, "measurement_status": status,
        "scope_type": m.scope_type, "coverage_rate": coverage, "confidence": confidence,
        "method_id": entry["analysis_method_id"], "method_fingerprint": method_fingerprint,
        "limitations_json": limitations,
    }
    metric_rows = []
    for definition in entry["canonical_metrics"]:
        name, kind = definition["name"], definition["type"]
        if name not in metrics:
            continue
        value = metrics[name]
        if value is None:
            raise AnalysisError(f"{m.factor_id}: required metric {name} is empty")
        numerator = denominator = None
        if name == "issue_rate":
            numerator, denominator = len(m.affected), len(m.analyzed)
        metric_rows.append({
            "run_id": data.run_id, "factor_id": m.factor_id, "metric_name": name, "metric_type": kind,
            "number_value": float(value) if kind == "number" else None,
            "integer_value": int(value) if kind == "integer" else None,
            "boolean_value": bool(value) if kind == "boolean" else None,
            "string_value": str(value) if kind == "string" else None,
            "unit": definition["unit"], "numerator": numerator, "denominator": denominator,
            "calculation_fingerprint": method_fingerprint,
        })
    evidence = []
    if status in ("measured", "partially_measured"):
        affected = sorted(m.affected, key=lambda u: (not (m.url_units and data.is_critical(u)), u))
        reasons: dict[str, int] = defaultdict(int)
        for values in m.affected.values():
            for reason in values:
                reasons[reason] += 1
        observed = {**m.observed, "reasons": dict(sorted(reasons.items())), "metrics": metrics}
        uuid = canonical_sha256([data.run_id, m.factor_id, m.source_code, method_fingerprint, observed, affected])[:32]
        evidence.append({
            "run_id": data.run_id, "evidence_uuid": uuid, "factor_id": m.factor_id, "source_code": m.source_code,
            "artifact_id": artifact["artifact_id"], "artifact_sha256": artifact["sha256"], "locator": m.locator,
            "method_id": entry["analysis_method_id"], "method_fingerprint": method_fingerprint, "grain": m.grain,
            "numerator": (m.counts[0] if m.counts else m.numerator if m.numerator is not None else len(m.affected)),
            "denominator": m.counts[1] if m.counts else len(m.analyzed),
            "observed_value_json": observed,
            "affected_clusters_json": affected_clusters(data, m),
            "examples_json": affected[:3], "confidence": confidence, "limitations_json": limitations,
        })
    return {
        "factor_results": [result], "factor_metrics": metric_rows,
        "factor_cluster_metrics": cluster_rows(data, m, entry), "evidence_drafts": evidence,
        "affected_units": [
            {"run_id": data.run_id, "factor_id": m.factor_id, "unit": unit, "reasons": values}
            for unit, values in sorted(m.affected.items())
        ],
    }


def affected_clusters(data: Dataset, m: Measurement) -> dict[str, dict[str, int]]:
    if not m.url_units:
        return {}
    out: dict[str, dict[str, int]] = {}
    for url in m.analyzed:
        label = (data.clusters.get(url) or {}).get("semantic_label") or "ohne Inhaltscluster"
        item = out.setdefault(label, {"affected": 0, "analyzed": 0})
        item["analyzed"] += 1
        item["affected"] += url in m.affected
    return dict(sorted(out.items()))


def write_outputs(output_dir: Path, tables: Iterable[dict[str, list[dict[str, Any]]]]) -> dict[str, int]:
    merged: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for table in tables:
        for name, rows in table.items():
            merged[name].extend(rows)
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in merged.items():
        (output_dir / f"{name}.ndjson").write_text(
            "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8",
        )
    return {name: len(rows) for name, rows in merged.items()}
