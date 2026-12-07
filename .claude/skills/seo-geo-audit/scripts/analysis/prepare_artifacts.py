#!/usr/bin/env python3
"""Describe the collected artifacts of a run (identity, hash, confidence cap) for the factor analysis."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

SF_FILE = "raw/sf/sf_internal_all.ndjson"
PAGE_SOURCES = "raw/sf/page_sources"
SF_SOURCES = ("SF", "PSI", "GSC-SA", "GSC-UI")
EXTRA_EXPORTS = "raw/sf/t"
# An export that returned no rows writes no file; list it here to record it as empty.
MAY_BE_EMPTY = ("js_blocked", "robots_blocked_inlinks", "sd_microdata", "sd_rdfa")


def long_path(path: Path) -> Path:
    """Page source file names can exceed the Windows path limit."""
    resolved = str(path.resolve())
    prefix = chr(92) * 2 + "?" + chr(92)
    return Path(prefix + resolved) if sys.platform == "win32" and not resolved.startswith(prefix) else path


def file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def directory_sha(path: Path, prefix: str) -> str:
    digest = hashlib.sha256()
    files = sorted((item for item in long_path(path).iterdir() if item.name.startswith(prefix)), key=lambda p: p.name)
    if not files:
        raise FileNotFoundError(f"No {prefix}* files in {path}")
    for item in files:
        digest.update(f"{item.name}\0{file_sha(item)}\n".encode("utf-8"))
    return digest.hexdigest()


def raw_sha(run_dir: Path, source: str) -> str:
    """Hash of the saved MCP responses of one SISTRIX source."""
    files = sorted((run_dir / "raw").glob(f"{source.lower()}_*.json"))
    if not files:
        raise FileNotFoundError(f"No saved responses for {source}")
    digest = hashlib.sha256()
    for item in files:
        digest.update(item.name.encode("utf-8") + bytes([0]) + item.read_bytes())
    return digest.hexdigest()


def link_attributes(source: Path, target: Path) -> str:
    """Aggregate the outlink export by link type, target host, follow flag, rel value and origin."""
    counts: dict[tuple, int] = {}
    digest = hashlib.sha256()
    with source.open("rb") as handle:
        for line in handle:
            digest.update(line)
            row = json.loads(line)
            key = (row["Typ"], (urlsplit(row["Ziel"] or "").hostname or "").lower(), row["Follow"] == "true", row.get("Rel"), row.get("Link-Ursprung"))
            counts[key] = counts.get(key, 0) + 1
    with target.open("w", encoding="utf-8") as out:
        for (kind, host, follow, rel, origin), links in sorted(counts.items(), key=lambda kv: str(kv[0])):
            out.write(json.dumps({"type": kind, "host": host, "follow": follow, "rel": rel, "origin": origin, "links": links}) + chr(10))
    return digest.hexdigest()


def ahrefs_statistics(run_dir: Path, target: Path) -> None:
    """Statistics reads of the Ahrefs collection as one table: totals by date and the monthly history."""
    rows = []
    for path in sorted((run_dir / "raw").glob("ah-*_site-explorer-backlinks-stats_*.json")):
        item = json.loads(path.read_text(encoding="utf-8"))
        rows.append({"kind": "backlinks_stats", "date": item["request_parameters"]["date"], **item["response"]["metrics"]})
    for path in sorted((run_dir / "raw").glob("ah-*_site-explorer-refdomains-history_*.json")):
        item = json.loads(path.read_text(encoding="utf-8"))
        rows += [{"kind": "refdomains_history", **entry} for entry in item["response"]["refdomains"]]
    target.write_text("".join(json.dumps(r) + chr(10) for r in rows), encoding="utf-8")


def build(run_dir: Path, inputs: Path) -> dict[str, dict]:
    manifest = json.loads((run_dir / "run-manifest.json").read_text(encoding="utf-8"))
    config = json.loads((run_dir / "config.normalized.json").read_text(encoding="utf-8"))
    waived = {gap["source_code"]: gap["limitations"] for gap in manifest["record_gaps"]
              if gap["gap_type"] == "stale_snapshot_waived"}
    artifacts = {}

    def add(code: str, sha: str, source: str | None = None) -> None:
        source = source or code
        artifacts[code] = {
            "artifact_id": f"{code.lower().replace(':', '-')}-{sha[:16]}", "sha256": sha,
            "confidence_cap": "medium" if source in waived else "high", "limitations": waived.get(source, []),
        }

    sf_sha = file_sha(run_dir / SF_FILE)
    for code in SF_SOURCES:
        add(code, sf_sha)
    add("RAW", directory_sha(run_dir / PAGE_SOURCES, "original_"))
    add("REN", directory_sha(run_dir / PAGE_SOURCES, "gerendert_"))
    inputs.mkdir(parents=True, exist_ok=True)
    found = {path.stem: path for path in sorted((run_dir / EXTRA_EXPORTS).glob("*.ndjson")) if path.stem != "all_outlinks"}
    for name in sorted(set(found) | set(MAY_BE_EMPTY)):
        payload = found[name].read_bytes() if name in found else b""
        (inputs / f"export_{name}.ndjson").write_bytes(payload)
        add(f"SF:{name}", hashlib.sha256(payload).hexdigest(), "SF")
    outlinks = run_dir / EXTRA_EXPORTS / "all_outlinks.ndjson"
    if outlinks.is_file():
        add("SF:all_outlinks", link_attributes(outlinks, inputs / "export_link_attributes.ndjson"), "SF")
    ahrefs_statistics(run_dir, inputs / "export_ahrefs_stats.ndjson")
    for code in ("AH-BL", "AH-RD", "AH-BB"):
        add(code, raw_sha(run_dir, code))
    base = Path(manifest["config"]["path"]).parent
    add("DJ", file_sha((base / config["inputs"]["dejan"]).resolve()))
    for code in ("SX-O", "SX-C", "SX-P", "SX-PC", "SX-S"):
        add(code, raw_sha(run_dir, code))
    add("GSC-GAI", file_sha((base / config["inputs"]["gsc_generative_ai_export"]).resolve()))
    add("SX-SENT", file_sha((base / config["inputs"]["sistrix_sentiment_mhtml"][0]).resolve()))
    return artifacts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        artifacts = build(args.run_dir, args.output.parent)
    except (OSError, ValueError, KeyError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifacts, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"status": "PASS", "sources": sorted(artifacts)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
