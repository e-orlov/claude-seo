#!/usr/bin/env python3
"""Run the implemented GEO factor methods on the NDJSON exports of one run."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

import analysis_common as common  # noqa: E402
import factors_b  # noqa: E402
import factors_c  # noqa: E402
import factors_m  # noqa: E402
import factors_o  # noqa: E402
import factors_s  # noqa: E402
import factors_t  # noqa: E402

MODULES = {"T": factors_t, "M": factors_m, "O": factors_o, "B": factors_b, "S": factors_s, "C": factors_c}
COMMON_SETTINGS = ("country",)
BLOCK_SETTINGS = {
    "C": ("intentionally_excluded_path_patterns", "min_main_content_words", "consistency_fact_families", "min_query_impressions"),
    "S": ("intentionally_excluded_path_patterns", "page_type_schema_map", "page_type_schema_map_confirmed"),
    "B": ("country", "configured_models", "own_domains", "own_brand", "internal_hosts", "baseline_date", "brand_terms", "competitor_names",
          "sentiment_critical_topics", "site_truth_available", "intentionally_excluded_path_patterns"),
    "O": ("intentionally_excluded_path_patterns", "internal_hosts", "own_domains", "baseline_date", "risky_anchor_terms", "brand_anchor_terms", "generic_anchors",
          "market_languages", "market_tlds", "competitor_domains", "affiliated_domains"),
    "M": ("country", "configured_models", "own_domains", "own_brand", "trend_window_days"),
    "T": (
    "intentionally_excluded_path_patterns", "retrieval_agent_categories", "indexed_verdicts", "max_crawl_depth",
    "min_main_content_words", "min_raw_text_share", "lighthouse_red_below", "lighthouse_green_from",
    "internal_hosts", "include_subdomains", "intentional_temporary_redirect_extensions", "min_unique_inlinks",
    "approved_url_parameters",
    ),
}


def catalog_entries() -> dict[str, dict[str, Any]]:
    value = yaml.safe_load((common.GEO_DIR / "contracts" / "factor-catalog.yaml").read_text(encoding="utf-8"))
    return {item["factor_id"]: item for item in value["factors"]}


def method_fingerprint(factor_id: str, entry: dict[str, Any], settings: dict[str, Any]) -> str:
    """Bind a result to the code, the settings and the catalog entry that produced it."""
    code = [
        Path(module.__file__).read_bytes().replace(b"\r\n", b"\n")
        for module in (common, MODULES[factor_id[0]])
    ]
    return common.canonical_sha256({
        "factor_id": factor_id, "code": [hashlib.sha256(item).hexdigest() for item in code],
        "settings": settings, "catalog_entry": entry,
    })


def analyse(data: common.Dataset, factor_ids: list[str]) -> list[dict[str, list[dict[str, Any]]]]:
    entries = catalog_entries()
    tables = []
    for factor_id in factor_ids:
        measurement = MODULES[factor_id[0]].FACTORS[factor_id](data)
        # What a reviewer observed in this run is a setting, never code: factor_notes = {factor_id: [limitation, ...]}.
        measurement.limitations = [*measurement.limitations, *data.settings.get("factor_notes", {}).get(factor_id, [])]
        entry = entries[factor_id]
        tables.append(common.build_rows(data, measurement, entry, method_fingerprint(factor_id, entry, data.settings)))
    return tables


def implemented() -> list[str]:
    return sorted(factor for module in MODULES.values() for factor in module.FACTORS)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--settings", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--factor", nargs="+", help="default: every implemented factor")
    args = parser.parse_args()
    try:
        settings = json.loads(args.settings.read_text(encoding="utf-8"))
        factor_ids = args.factor or implemented()
        needed = {key for block in {f[0] for f in factor_ids} for key in BLOCK_SETTINGS[block]}
        missing = sorted(key for key in needed if key not in settings)
        if missing:
            raise common.AnalysisError(f"Missing settings: {missing}")
        unknown = sorted(set(factor_ids) - set(implemented()))
        if unknown:
            raise common.AnalysisError(f"No method implemented for: {unknown}")
        data = common.load_dataset(args.inputs, settings)
        counts = common.write_outputs(args.output, analyse(data, factor_ids))
    except (OSError, ValueError, KeyError, yaml.YAMLError, common.AnalysisError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"status": "PASS", "run_id": data.run_id, "factors": factor_ids, "rows": counts}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
