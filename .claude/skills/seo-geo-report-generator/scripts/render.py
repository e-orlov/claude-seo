#!/usr/bin/env python3
"""Render the German GEO report (landscape A4 DOCX and PDF) from the analysis package and the scored model.

Reads the two files and the contracts only. Wording per factor comes from contracts/factor-texts-de.yaml, concrete
recommendations from the package. The PDF is exported by Microsoft Word (pywin32).

    python render.py <analysis-package.json> <scored-model.json> --domain example.com --date-label "Dezember 2026" \
        --output-dir <run>/output/report [--visual-passed]

Without --visual-passed the DOCX and PDF are written for inspection. After the pages were looked at, run again with
the flag to write report-package.json.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

HERE = Path(__file__).resolve().parent
GEO = HERE.parents[2] / "geo-audit"
sys.path.insert(0, str(GEO / "scripts"))
sys.path.insert(0, str(HERE.parents[1] / "seo-report-generator"))
sys.path.insert(0, str(HERE))

import score  # noqa: E402
from docx_helpers import LGREEN, LGREY, LRED, LYELL, bt, cp, cp_sources, h, hdr, scw, set_bg  # noqa: E402
from geo_common import canonical_sha256  # noqa: E402
from validate_analysis_package import validate_package  # noqa: E402

BLOCK_NAMES = {"T": "Technik", "B": "Marke in KI-Antworten", "C": "Inhalte", "S": "Strukturierte Daten", "O": "Externe Signale", "M": "Messqualität"}
STATUS = {"red": "Rot", "yellow": "Gelb", "green": "Grün", "ND": "ND", "NA": "NA"}
COLOR = {"red": LRED, "yellow": LYELL, "green": LGREEN, "ND": LGREY, "NA": LGREY}
CONFIDENCE = {"high": "hoch", "medium": "mittel", "low": "niedrig", "ND": "–"}
BAND = {"broad": "breit", "material": "erheblich", "limited": "begrenzt", "isolated": "vereinzelt", "none": "keine"}
SOURCES = {
    "SF": "Screaming-Frog-Crawl", "RAW": "Roh-HTML", "REN": "Gerendertes HTML", "PSI": "PageSpeed (Lighthouse lab)",
    "GSC-SA": "Search Console, Leistung", "GSC-UI": "Search Console, URL-Prüfung", "GSC-GAI": "Search Console, generative KI",
    "AH-BL": "Ahrefs, Backlinks", "AH-RD": "Ahrefs, verweisende Domains", "AH-BB": "Ahrefs, defekte Backlinks",
    "SX-M": "SISTRIX, KI-Modelle", "SX-O": "SISTRIX, Übersicht", "SX-C": "SISTRIX, Wettbewerber", "SX-P": "SISTRIX, Prompts",
    "SX-PC": "SISTRIX, Prompt-Verlauf", "SX-S": "SISTRIX, Quellen", "SX-SENT": "SISTRIX, Sentiment", "DJ": "Zugriffstest für KI-Agenten",
}
# German label and format of every metric a status condition can name.
METRICS = {
    "affected_count": ("betroffene Einheiten", "n"), "issue_rate": ("Anteil betroffener Einheiten", "%"),
    "critical_affected_count": ("betroffene Einheiten in wichtigen Clustern", "n"), "critical_issue_rate": ("betroffener Anteil unter den Einheiten wichtiger Cluster", "%"),
    "median_rubric_score": ("Median der Bewertung (0–100)", "p"), "fail_rate": ("Anteil nicht erfüllt", "%"), "warning_rate": ("Anteil teilweise erfüllt", "%"),
    "critical_fail_count": ("nicht erfüllt in wichtigen Clustern", "n"), "validation_error_count": ("Prüffehler", "n"),
    "partial_record_rate": ("Anteil unvollständiger Datensätze", "%"), "change_rate": ("Veränderung zum Vergleichswert", "%"),
    "comparable_baseline_available": ("Vergleichswert vorhanden", "b"), "target_coverage_rate": ("Abdeckung der Zielseiten", "%"),
    "normative_baseline_available": ("Bewertungsmaßstab vorhanden", "b"), "normative_grade": ("Einstufung", "s"), "observed_count": ("beobachtete Anzahl", "n"),
    "record_coverage_rate": ("Anteil vollständiger Datensätze", "%"), "competitor_gap_rate": ("Abstand zu Wettbewerbern", "%"),
    "reliably_negative_group_rate": ("Anteil sicher negativer Themen", "%"), "reliably_positive_group_rate": ("Anteil sicher positiver Themen", "%"),
    "overdue_rate": ("Anteil überholter Seiten", "%"), "red_url_rate": ("Anteil Seiten im roten Bereich", "%"), "yellow_url_rate": ("Anteil Seiten im gelben Bereich", "%"),
    "nonempty_text_rate": ("Anteil mit Antworttext", "%"), "prominent_answer_rate": ("Anteil mit hervorgehobener Nennung", "%"),
    "wilson_upper_95": ("obere Grenze des 95-%-Intervalls", "%"), "wilson_lower_95": ("untere Grenze des 95-%-Intervalls", "%"),
    "benchmark_percentile": ("Perzentil im Vergleich", "p"), "critical_overdue_count": ("überholt in wichtigen Clustern", "n"),
    "top_source_share": ("Anteil der größten Quelle", "%"), "relevant_source_share": ("Anteil passender Quellen", "%"), "critical_red_count": ("rote Werte in wichtigen Clustern", "n"),
    "scope_mismatch_count": ("Abweichungen im Erfassungsumfang", "n"), "valid_daily_points": ("gültige Tageswerte", "n"),
    "independent_source_share": ("Anteil unabhängiger Quellen", "%"), "competitor_source_share": ("Anteil Wettbewerberquellen", "%"),
    "inventory_gap_rate": ("Anteil fehlender Einträge", "%"), "scope_warning_count": ("Hinweise zum Erfassungsumfang", "n"),
    "critical_negative_group_count": ("kritische negative Themen", "n"), "weak_theme_count": ("Schwächethemen", "n"), "scope_break_count": ("Brüche im Erfassungsumfang", "n"),
    "missing_day_rate": ("Anteil fehlender Tage", "%"), "scope_error": ("Fehler im Erfassungsumfang", "b"), "critical_weak_theme_count": ("kritische Schwächethemen", "n"),
    "weak_theme_share": ("Anteil Schwächethemen", "%"), "analyzed_count": ("geprüfte Einheiten", "n"), "positive_count": ("positive Nennungen", "n"),
    "negative_count": ("negative Nennungen", "n"), "material_group_count": ("ausgewertete Themen", "n"),
}
OPERATORS = {"gt": "über", "gte": "ab", "lt": "unter", "lte": "höchstens", "eq": "gleich", "ne": "ungleich", "in": "in", "not_in": "nicht in", "between": "zwischen"}


def number(value: Any, kind: str) -> str:
    if kind == "b":
        return "ja" if value else "nein"
    if kind == "%":
        return f"{value * 100:.1f}".replace(".", ",").replace(",0", "") + " %"  # no break before %
    if kind == "n" and isinstance(value, (int, float)):
        return f"{int(value):,}".replace(",", ".")
    if isinstance(value, float):
        return f"{value:.1f}".replace(".", ",").replace(",0", "")
    return str(value)


def metric(name: str, value: Any) -> str:
    label, kind = METRICS.get(name, (name, "s"))
    return f"{label}: {number(value, kind)}"


def fired(condition: dict, values: dict) -> list[str]:
    """The conditions that are true, one phrase per metric with the observed value and its thresholds."""
    found: dict[str, list[str]] = {}

    def walk(node: dict) -> None:
        if "all" in node or "any" in node:
            for item in node.get("all", node.get("any")):
                walk(item)
        elif "not" not in node and score.policy_functions.evaluate_condition(node, values):
            thresholds = found.setdefault(node["metric"], [])
            if node["operator"] != "eq":
                thresholds.append(f"{OPERATORS[node['operator']]} {number(node['value'], METRICS.get(node['metric'], ('', 's'))[1])}")

    walk(condition)
    return [metric(name, values[name]) + (f" (Schwelle: {', '.join(t)})" if t else "") for name, t in found.items()]


def explanation(rule: dict, scored: dict, result: dict, statement: str) -> str:
    status = scored["status"]
    if status == "NA":
        return "Nicht anwendbar: Im Untersuchungsumfang gibt es keine passenden Einheiten."
    if status == "ND":
        if result["measurement_status"] in ("measured", "partially_measured"):
            if result["coverage_rate"] < rule["coverage_gate"]["minimum_rate"]:
                return (f"Nicht bestimmbar: {number(result['coverage_rate'], '%')} der Einheiten ausgewertet, "
                        f"erforderlich sind {number(rule['coverage_gate']['minimum_rate'], '%')}.")
            return "Bestandsaufnahme ohne festgelegten Vergleichsmaßstab; es wird keine Farbe vergeben."
        return "Nicht bestimmbar: Die erforderliche Datenbasis liegt nicht vor."
    if status == "green":
        shown = "; ".join(metric(k, v) for k, v in result["metrics"].items() if k in METRICS)
        return f"Grün: keine Bedingung für Rot oder Gelb erfüllt. {shown}."
    reasons = fired(rule["status_bands"][status], result["metrics"])
    lead = f"{statement} " if statement else ""
    return f"{lead}{STATUS[status]}, weil: {'; '.join(reasons)}."


def affected_text(scored: dict, counts: dict) -> str:
    coverage = f"Abdeckung {number(scored['coverage_rate'], '%')}"
    if scored["status"] in ("ND", "NA"):
        return "–"
    if scored["status"] == "green":
        return coverage
    band = BAND.get(scored["betroffenheit"], "–")
    if counts["affected_count"] is None:
        return f"{band}; {coverage}"
    share = affected_share(counts)
    percent = "" if share is None else f" ({number(share, '%')})"
    return f"{band}: {number(counts['affected_count'], 'n')} von {number(counts['analyzed_count'], 'n')}{percent}; {coverage}"


def affected_share(counts: dict) -> float | None:
    if counts["affected_count"] is None or not counts["analyzed_count"]:
        return None
    return counts["affected_count"] / counts["analyzed_count"]


def rank_rows(shown: list[dict], counts: dict) -> list[dict]:
    """Order of the document: priority, then the affected share of the factor's own units; numbered P1.1, P1.2, … per priority."""
    def key(row: dict) -> tuple:
        share = affected_share(counts[row["factor_id"]])
        return (row["priority"] or "P9", share is None, -(share or 0), row["status"] != "red",
                -(counts[row["factor_id"]]["affected_count"] or 0), row["factor_id"])

    ranked, position = [], Counter()
    for row in sorted(shown, key=key):
        position[row["priority"]] += 1
        ranked.append({**row, "rank": f"{row['priority']}.{position[row['priority']]}" if row["priority"] else "–"})
    return ranked


def reason_text(code: str, names: dict) -> str | None:
    if code in names:
        return names[code]
    for key, text in names.items():
        if key.endswith("*") and code.startswith(key[:-1]):
            return text.replace("{x}", code[len(key) - 1:])
    return None


def problem_text(factor_id: str, counts: dict, evidence: dict | None, problems: dict) -> str:
    """What is wrong, in words: the factor sentence, the most frequent defects and examples."""
    affected, analyzed = counts["affected_count"], counts["analyzed_count"]
    if not affected or evidence is None:
        return ""
    observed = evidence.get("observed_value") or {}
    text = problems["problems"][factor_id].replace("{n}", number(affected, "n")).replace("{d}", number(analyzed, "n"))
    tallies: Counter = Counter()
    for code, count in (observed.get("reasons") or {}).items():
        dimension = re.match(rf"{factor_id}-R([1-4])$", code)
        label = problems["dimensions"][factor_id][int(dimension.group(1)) - 1] if dimension and factor_id in problems["dimensions"] else reason_text(code, problems["reasons"])
        if label:
            tallies[label] += count
    found = [f"{label} ({number(count, 'n')})" for label, count in sorted(tallies.items(), key=lambda kv: (-kv[1], kv[0]))]
    if not found and factor_id in problems["dimensions"]:  # answer reviews: reasons are free text prefixed with the criterion
        tally = Counter(int(m.group(1)) for code in observed.get("reasons") or {} if (m := re.match(rf"{factor_id}-R([1-4])", code)))
        found = [f"{problems['dimensions'][factor_id][i - 1]} ({n})" for i, n in tally.most_common()]
    if found:
        text += " Mängel: " + "; ".join(found[:4]) + "."
    themes = observed.get("weak_themes")
    if themes:
        text += " Genannte Schwächen: " + "; ".join(themes.values()) + "."
    examples = [x for x in evidence.get("examples") or [] if str(x).startswith("http")]
    if examples:
        text += " Beispiele: " + ", ".join((urlsplit(x).path or "/") + (f"?{urlsplit(x).query}" if urlsplit(x).query else "") for x in examples) + "."
    if factor_id == "C23":
        text += " Welche Werte voneinander abweichen, steht in der Handlungsempfehlung."
    return text


def threshold_text(rule: dict) -> str:
    """Where the cutoff comes from; the sources of the judgement itself stand in the column Quellen."""
    origin = {"internal_audit_policy": "Festlegung dieses Audits", "statistical_inference": "statistisches Verfahren",
              "deterministic_derivation": "rechnerisch", "no_normative_cutoff": "keiner"}[rule["threshold_basis"]["cutoffs"]]
    return f"Schwellenwert: {origin}."


def condition_text(node: dict) -> str:
    """A status condition of the policy in German."""
    if "all" in node or "any" in node:
        joiner = " und " if "all" in node else "; oder "
        return joiner.join(condition_text(item) for item in node.get("all", node.get("any")))
    label, kind = METRICS.get(node["metric"], (node["metric"], "s"))
    operator = {"gt": "über", "gte": "ab", "lt": "unter", "lte": "höchstens", "eq": "gleich", "ne": "ungleich", "in": "in", "not_in": "nicht in"}[node["operator"]]
    return f"{label} {operator} {number(node['value'], kind)}"


def threshold_rows(policy: dict, shown: list[dict]) -> list[list[str]]:
    """One legend row per distinct pair of red and yellow conditions, with the factors it applies to."""
    rules = {r["factor_id"]: r for r in policy["rules"]}
    profiles: dict[tuple[str, str], list[str]] = {}
    for row in shown:
        bands = rules[row["factor_id"]]["status_bands"]
        profiles.setdefault((condition_text(bands["red"]), condition_text(bands["yellow"])), []).append(row["factor_id"])
    return [[", ".join(sorted(ids)), red, yellow] for (red, yellow), ids in sorted(profiles.items(), key=lambda kv: min(kv[1]))]


def build_rows(package: dict, model: dict, policy: dict, texts: dict, problems: dict, sources: dict) -> list[dict]:
    rules = {r["factor_id"]: r for r in policy["rules"]}
    results = {r["factor_id"]: r for r in package["factor_results"]}
    evidence = {e["evidence_id"]: e for e in package["evidence"]}
    recommendations = {r["recommendation_id"]: r for r in package["recommendations"]}
    rows = []
    for scored in model["scored_factors"]:
        factor_id = scored["factor_id"]
        rule, result, text = rules[factor_id], results[factor_id], texts[factor_id]
        first_evidence = next((evidence[i] for i in scored["evidence_ids"]), None)
        statement = problem_text(factor_id, model["counts"][factor_id], first_evidence, problems) if factor_id not in problems["not_in_report"] else ""
        recommendation = None
        if scored["status"] in ("red", "yellow"):
            parts = []
            for rid in scored["recommendation_ids"]:
                item = recommendations[rid]
                parts.append(item["action"] if rid.endswith("-001") and item["action"] == text["action"]
                             else f"Konkret: {item['problem']} → {item['action']}")
            recommendation = "\n".join(parts) or text["action"]
        cited = []
        for evidence_id in scored["evidence_ids"]:
            item = evidence[evidence_id]
            first = next((name for name in result["metrics"] if name in METRICS), None)
            cited.append(f"{evidence_id} | {SOURCES[item['source_code']]} | {METRICS[first][0] if first else 'Auszählung'}")
        rows.append({
            "block_id": factor_id[0], "factor_id": factor_id, "status": scored["status"], "priority": scored["priority"],
            "confidence": scored["confidence"], "formulation": text["name"], "sources": sources.get(factor_id, []),
            "why_important": f"{text['why_important']}\n{threshold_text(rule)}",
            "rating_explanation": explanation(rule, scored, result, statement),
            "recommendation": recommendation, "evidence_ids": scored["evidence_ids"],
            "affected": affected_text(scored, model["counts"][factor_id]), "evidence_text": "\n".join(cited) or "–",
        })
    return rows


def table(doc, header: list[str], widths: list[float], rows: list[list[str]], colors: dict[tuple[int, int], str], size: float = 7.5,
          sources: dict[tuple[int, int], list] | None = None) -> None:
    grid = doc.add_table(rows=1 + len(rows), cols=len(header))
    grid.style = "Table Grid"
    grid.autofit = False
    hdr(grid, header, widths)
    for cell in grid.rows[0].cells:  # narrow columns: smaller header text so words do not break
        for run_ in cell.paragraphs[0].runs:
            run_.font.size = Pt(size)
    repeat = OxmlElement("w:tblHeader")
    repeat.set(qn("w:val"), "true")
    grid.rows[0]._tr.get_or_add_trPr().append(repeat)
    for r, values in enumerate(rows, 1):
        for c, value in enumerate(values):
            cell = grid.rows[r].cells[c]
            if sources and (r - 1, c) in sources:
                cp_sources(cell, sources[(r - 1, c)], fs=size)
            else:
                cp(cell, value, fs=size)
            if (r - 1, c) in colors:
                set_bg(cell, colors[(r - 1, c)])
    for row in grid.rows:  # a factor stays on one page
        keep = OxmlElement("w:cantSplit")
        keep.set(qn("w:val"), "true")
        row._tr.get_or_add_trPr().append(keep)
    scw(grid, widths)
    for column, width in zip(grid._tbl.tblGrid.findall(qn("w:gridCol")), widths):
        column.set(qn("w:w"), str(int(width * 567)))


def fact_section(doc, facts: dict) -> None:
    """Measured values without rating, printed as the analysis wrote them. Every table ends with Evidenz."""
    h(doc, facts["title"], 1)
    bt(doc, facts["intro"])
    for block in facts["tables"]:
        if block["columns"][-1] != "Evidenz" or any(len(r) != len(block["columns"]) for r in block["rows"]):
            raise ValueError(f"brand facts: table '{block['title']}' needs matching rows and Evidenz as last column")
        h(doc, block["title"], 2).paragraph_format.keep_with_next = True
        bt(doc, block["note"]).paragraph_format.keep_with_next = True
        table(doc, block["columns"], block["widths"], block["rows"], {}, 8)
        for row in doc.tables[-1].rows[:-1]:  # a short fact table stays on one page, together with its title
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.keep_with_next = True


def document(domain: str, date_label: str, package: dict, shown: list[dict], policy: dict, facts: dict | None = None) -> Document:
    doc = Document()
    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = Cm(29.7), Cm(21.0)
    section.left_margin = section.right_margin = Cm(1.5)
    section.top_margin = section.bottom_margin = Cm(1.5)
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(9.5)
    footer = section.footer.paragraphs[0]
    run = footer.add_run(f"{domain} – GEO-Audit | Stand: {date_label} | Seite ")
    run.font.size = Pt(8)
    page = OxmlElement("w:fldSimple")
    page.set(qn("w:instr"), "PAGE")
    footer._p.append(page)

    title = doc.add_paragraph()
    title_run = title.add_run(f"GEO-Audit {domain}")
    title_run.bold = True
    title_run.font.size = Pt(20)
    bt(doc, f"Sichtbarkeit und Zitierfähigkeit in KI-Antworten · Stand: {date_label}")

    h(doc, "Zusammenfassung", 2)
    areas = [[f"{b} – {BLOCK_NAMES[b]}", str(sum(r["block_id"] == b and r["status"] == "red" for r in shown)),
              str(sum(r["block_id"] == b and r["status"] == "yellow" for r in shown))] for b in BLOCK_NAMES if any(r["block_id"] == b for r in shown)]
    areas.append(["Gesamt", str(sum(r["status"] == "red" for r in shown)), str(sum(r["status"] == "yellow" for r in shown))])
    table(doc, ["Bereich", "Rote Faktoren", "Gelbe Faktoren"], [8.0, 3.5, 3.5], areas, {}, 9)

    h(doc, "Lesehilfe", 2)
    for line in (
        "Der Bericht enthält die Punkte mit Handlungsbedarf, den Sie selbst umsetzen können. Rot: Die Bedingung für ein deutliches Problem ist erfüllt. Gelb: eingeschränktes Problem.",
        "Priorität: P1 wichtiges Problem, geplant beheben. P2 begrenztes oder unterstützendes Problem. P3 Pflege. Die Priorität folgt der Grundbedeutung des Faktors; "
        "ein breiter Umfang erhöht sie, ein kleiner Umfang senkt sie, und Seiten wichtiger Themencluster heben sie um eine Stufe. Deshalb kann auch ein begrenztes Problem P1 sein.",
        "Reihenfolge: Das wichtigste Problem steht oben. Innerhalb einer Priorität zählt der Anteil betroffener Einheiten an den geprüften Einheiten des Faktors "
        "(meist Seiten), daraus folgt die Nummer P1.1, P1.2 und so weiter. Die Farbe der Prioritätszelle zeigt Rot oder Gelb.",
        "Betroffenheit (Umfang, nicht Wirkung): breit ab 20 % oder 100 betroffenen Einheiten; erheblich ab 5 % oder 20; begrenzt ab 1 % oder 5; vereinzelt darunter.",
        "Spalte Quellen: Jede Diagnose verweist auf eine Seite von Google, Bing, W3C oder GOV.UK, die den Zustand als Problem benennt oder das Gegenteil verlangt, "
        "mit wörtlichem Zitat. Punkte ohne eine solche Quelle stehen nicht im Bericht. Ergänzend sind Forschungsarbeiten und als Branchenmeinung gekennzeichnete "
        "Anbieterbeiträge genannt, wo angegeben. Die Schwellenwerte für Rot und Gelb sind überwiegend Festlegungen "
        "dieses Audits und keine Vorgaben der Quellen. Inhaltliche Bewertungen stammen von einer prüfenden Person nach festen Kriterien.",
    ):
        bt(doc, line)
    h(doc, "Datengrundlage", 2)
    brand_shown = any(r["block_id"] == "B" for r in shown)
    for line in package["limitations"]:  # notes on AI answer data only when a finding rests on it; the fact section states its own basis
        if not line.startswith(("Mangels Datenbasis", "Über ihre Aktualitätsgrenze")) and (brand_shown and not facts or "KI-Antworten" not in line):
            bt(doc, line)
    if facts:
        fact_section(doc, facts)
    h(doc, "Schwellenwerte für Rot und Gelb", 1)
    bt(doc, "Diese Werte sind überwiegend Festlegungen dieses Audits. Gelb wird nur vergeben, wenn keine Bedingung für Rot erfüllt ist. "
            "Unter dem Wert für Gelb entsteht kein Handlungsbedarf.")
    table(doc, ["Faktoren", "Rot, wenn", "Gelb, wenn"], [4.5, 10.0, 12.0], threshold_rows(policy, shown), {}, 8)

    widths = [1.2, 1.3, 1.5, 2.8, 2.2, 2.4, 4.4, 4.4, 4.5, 2.0]
    if shown:
        h(doc, "Handlungsbedarf nach Priorität", 1)
        body = [[r["rank"], r["block_id"], r["factor_id"], r["formulation"], r["affected"], r["why_important"],
                 r["rating_explanation"], r["recommendation"], "", r["evidence_text"]] for r in shown]
        table(doc, ["Priorität", "Block", "Faktor-ID", "Formulierung", "Betroffenheit und Abdeckung", "Warum wichtig",
                    "Was ist falsch und warum rot oder gelb", "Handlungsempfehlung", "Quellen", "Evidenz"], [widths[2], widths[0], widths[1], *widths[3:]], body,
              {(i, 0): COLOR[r["status"]] for i, r in enumerate(shown)}, sources={(i, 8): r["sources"] for i, r in enumerate(shown)})
    return doc


def export_pdf(docx_path: Path, pdf_path: Path) -> None:
    import win32com.client  # imported here so tests run without Microsoft Word

    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        document_ = word.Documents.Open(str(docx_path.resolve()), ReadOnly=True)
        document_.ExportAsFixedFormat(str(pdf_path.resolve()), 17)
        document_.Close(False)
    finally:
        word.Quit()


def content_checks(package: dict, rows: list[dict], red: list[dict], shown: list[dict]) -> list[str]:
    known = {e["evidence_id"] for e in package["evidence"]}
    failed = []
    if len(rows) != 129 or len({r["factor_id"] for r in rows}) != 129:
        failed.append("full report does not hold every factor exactly once")
    if any(r["status"] != "red" for r in red):
        failed.append("summary holds a factor that is not red")
    if any(r["status"] in ("red", "yellow") and not r["recommendation"] for r in rows):
        failed.append("a red or yellow factor has no recommendation")
    if any(set(r["evidence_ids"]) - known for r in rows):
        failed.append("an evidence id does not resolve")
    if any(re.search("[а-яА-Я]", json.dumps(r, ensure_ascii=False)) for r in rows):
        failed.append("non-German text from the catalog is in the report")
    if any(not r["sources"] for r in shown):
        failed.append("a shown diagnosis has no source")
    if any(r["status"] not in ("red", "yellow") for r in shown):
        failed.append("the document holds a factor that needs no action")
    if any(r["status"] in ("red", "yellow") and not r["rating_explanation"].split(f"{STATUS[r['status']]}, weil")[0].strip() and r["factor_id"] != "C22" for r in shown):
        failed.append("a shown factor does not say what is wrong")
    return failed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--domain", required=True)
    parser.add_argument("--date-label", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--brand-facts", type=Path, help="brand-facts.json of the analysis: measured values without rating")
    parser.add_argument("--visual-passed", action="store_true")
    args = parser.parse_args()
    package = json.loads(args.package.read_text(encoding="utf-8"))
    validate_package(package)
    policy = yaml.safe_load((GEO / "contracts" / "scoring-matrix.yaml").read_text(encoding="utf-8"))
    model = json.loads(args.model.read_text(encoding="utf-8"))
    if model != json.loads(json.dumps(score.score(package, policy))):
        print("FAIL: the scored model does not match this package; run score.py again", file=sys.stderr)
        return 1
    texts = yaml.safe_load((GEO / "contracts" / "factor-texts-de.yaml").read_text(encoding="utf-8"))["factors"]
    problems = yaml.safe_load((GEO / "contracts" / "factor-problems-de.yaml").read_text(encoding="utf-8"))
    sources = yaml.safe_load((GEO / "contracts" / "factor-sources.yaml").read_text(encoding="utf-8"))["factors"]
    rows = build_rows(package, model, policy, texts, problems, sources)
    by_id = {r["factor_id"]: r for r in rows}
    red = [by_id[f["factor_id"]] for f in score.summary_order(model, policy)]
    actionable = [r for r in rows if r["status"] in ("red", "yellow") and r["factor_id"] not in problems["not_in_report"]]
    without_source = [r["factor_id"] for r in actionable if not r["sources"]]
    shown = rank_rows([r for r in actionable if r["sources"]], model["counts"])
    failed = content_checks(package, rows, red, shown)
    if failed:
        print(f"FAIL: {failed}", file=sys.stderr)
        return 1
    args.output_dir.mkdir(parents=True, exist_ok=True)
    stem = f"geo-audit-{args.domain}"
    docx_path, pdf_path = args.output_dir / f"{stem}.docx", args.output_dir / f"{stem}.pdf"
    facts = json.loads(args.brand_facts.read_text(encoding="utf-8")) if args.brand_facts else None
    document(args.domain, args.date_label, package, shown, policy, facts).save(docx_path)
    export_pdf(docx_path, pdf_path)
    if args.visual_passed:
        report = {
            "package_type": "geo_report_package", "schema_version": 1, "run_id": model["run_id"],
            "analysis_package_sha256": model["analysis_package_sha256"], "policy": model["policy"], "scored_factors": model["scored_factors"],
            "block_statuses": model["block_statuses"], "overall_status": model["overall_status"],
            "summary": [{"block_id": r["block_id"], "factor_id": r["factor_id"], "status": "red", "priority": r["priority"],
                         "formulation": r["formulation"], "betroffenheit": next(f["betroffenheit"] for f in model["scored_factors"] if f["factor_id"] == r["factor_id"]),
                         "coverage_rate": next(f["coverage_rate"] for f in model["scored_factors"] if f["factor_id"] == r["factor_id"]),
                         "why_important": r["why_important"], "why_red": r["rating_explanation"], "recommendation": r["recommendation"],
                         "evidence_ids": r["evidence_ids"]} for r in red],
            "full_report": [{k: v for k, v in r.items() if k not in ("affected", "evidence_text", "sources")} for r in rows],
            "outputs": {"docx": docx_path.name, "pdf": pdf_path.name},
            "validation": {"content_passed": True, "visual_passed": True, "failed_checks": []}, "package_sha256": "",
        }
        report["package_sha256"] = canonical_sha256(report, "package_sha256")
        import jsonschema

        jsonschema.validate(report, json.loads((GEO / "contracts" / "report-package.schema.json").read_text(encoding="utf-8")))
        (args.output_dir / "report-package.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"status": "PASS", "docx": str(docx_path), "pdf": str(pdf_path), "red": len(red), "without_source": without_source, "in_document": dict(Counter(r["status"] for r in shown)),
                      "report_package": args.visual_passed}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
