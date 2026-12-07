#!/usr/bin/env python3
"""Facts on how the brand appears in AI answers, over all SISTRIX models: measured values without rating.

Reads saved SISTRIX `ai_check` responses ({"tool", "request_parameters", "recorded_on", "response"}) and the analysis
package (sentiment themes, Google generative AI export). Writes the tables the report renderer prints as they are.

Needed reads, all with the same country, for brand and domain together unless noted:
overview (also brand only), competitors, sources (source_type=domain) and prompts_count, the last three once without
a model filter or per model aio, aimode and chatgpt as listed in MODELS.

    python brand_facts.py --reads <dir> --package <analysis-package.json> --baseline 2026-09-05 --output <brand-facts.json>
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
from typing import Any

MODELS = [("aio", "Google AI Overviews", "aio"), ("aimode", "Google AI Mode", "ai_mode"), ("chatgpt", "ChatGPT", "chatgpt")]
OTHER = {"gemini": "Gemini", "copilot": "Copilot", "perplexity": "Perplexity"}


def german(day: str) -> str:
    return dt.date.fromisoformat(day[:10]).strftime("%d.%m.%Y")


def count(value: float) -> str:
    return f"{int(value):,}".replace(",", ".")


def share(part: int, whole: int) -> str:
    return f"{count(part)} ({round(100 * part / whole)} %)" if whole else count(part)


def change(now: int, before: int) -> str:
    return f"{count(before)} → {count(now)} ({(now - before) / before:+.0%})".replace("%", " %") if before else count(now)


class Reads:
    def __init__(self, folder: Path) -> None:
        self.items = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]
        dates = {i["recorded_on"] for i in self.items}
        if len(dates) != 1:
            raise SystemExit(f"FAIL: the reads must come from one day, found {sorted(dates)}")
        self.day = dates.pop()

    def get(self, view: str, model: str | None = None, brand: bool = True, domain: bool = True) -> Any:
        for item in self.items:
            p = item["request_parameters"]
            if (p["view"] == view and p.get("model") == model and bool(p.get("brands")) == brand and bool(p.get("domains")) == domain):
                return item["response"]
        raise SystemExit(f"FAIL: no read for view={view} model={model} brand={brand} domain={domain}")

    def param(self, name: str) -> str:
        return next(i["request_parameters"][name] for i in self.items if i["request_parameters"].get(name))


def per_model(overview: dict) -> dict[str, int]:
    return {m["model"]: m["prompt_count"] for m in overview["models"][0]["model"]}


def at(series: dict, day: str) -> int:
    values = {r["date"][:10]: r["prompt_count"] for r in series["count"]}
    if day not in values:
        raise SystemExit(f"FAIL: the series has no value for {day}")
    return values[day]


def build(reads: Reads, package: dict, baseline: str) -> dict:
    brand, domain, day = reads.param("brands"), reads.param("domains"), german(reads.day)
    total_overview, brand_overview = reads.get("overview"), reads.get("overview", domain=False)
    total = total_overview["counts"][0]["prompt_count"]
    named_total = brand_overview["counts"][0]["prompt_count"]
    now, named = per_model(total_overview), per_model(brand_overview)
    cited = {m: {s["source"]: s["prompt_count"] for s in reads.get("sources", model=m)["competitor"]} for m in (None, "aio", "aimode", "chatgpt")}
    before = {m: at(reads.get("prompts_count", model=m), baseline) for m in (None, "aio", "aimode", "chatgpt")}
    evidence = f"SISTRIX, KI-Check | {day}"

    rows = [[label, count(now.get(key, 0)), share(named.get(key, 0), now.get(key, 0)), share(cited[m].get(domain, 0), now.get(key, 0)),
             change(now.get(key, 0), before[m]), evidence] for m, label, key in MODELS]
    rest = total - sum(now.get(key, 0) for _, _, key in MODELS)
    if rest:
        names = ", ".join(label for key, label in OTHER.items() if key in now)
        rows.append([f"Übrige ({names})", count(rest), share(named_total - sum(named.get(k, 0) for _, _, k in MODELS), rest),
                     share(cited[None].get(domain, 0) - sum(cited[m].get(domain, 0) for m, _, _ in MODELS), rest),
                     change(rest, before[None] - sum(before[m] for m, _, _ in MODELS)), evidence])
    rows.append(["Alle Modelle", count(total), share(named_total, total), share(cited[None].get(domain, 0), total), change(total, before[None]), evidence])
    tables = [{
        "title": "Antworten mit Marke oder Domain, nach KI-Modell",
        "note": f"Gezählt werden die von SISTRIX beobachteten Fragen, in deren Antworten {brand} oder {domain} vorkommt; es sind nicht alle Fragen, die Nutzer stellen.",
        "columns": ["KI-Modell", f"Fragen ({day})", "davon Marke genannt", f"davon {domain} als Quelle", f"Entwicklung seit {german(baseline)}", "Evidenz"],
        "widths": [5.4, 3.0, 3.8, 4.6, 5.0, 4.9], "rows": rows,
    }]

    def listing(model: str | None) -> list[str]:
        ranked = sorted(reads.get("sources", model=model)["competitor"], key=lambda s: -s["prompt_count"])
        sources = ", ".join(f"{s['source']} ({count(s['prompt_count'])})" for s in ranked[:8])
        own = {brand.casefold()}
        names = ", ".join([c["brand"] for c in reads.get("competitors", model=model)["competitor"] if c["brand"].casefold() not in own][:8])
        return [sources, names, evidence]

    tables.append({
        "title": "Zitierte Quellen und mitgenannte Namen",
        "note": "Quellen: Domains mit der Zahl der Fragen, in deren Antwort sie zitiert sind. Namen: Reihenfolge von SISTRIX; die Liste enthält neben Unternehmen auch Produkt- und Fachbegriffe.",
        "columns": ["KI-Modell", "Meistzitierte Quellen", "Mitgenannte Namen", "Evidenz"], "widths": [3.6, 11.4, 8.0, 3.7],
        "rows": [["Alle Modelle", *listing(None)], *[[label, *listing(m)] for m, label, _ in MODELS]],
    })

    items = {e["factor_id"]: e for e in package["evidence"]}
    position = items.get("B14")
    if position and position["observed_value"].get("by_model"):
        by_model = position["observed_value"]["by_model"]
        known = {m: label for m, label, _ in MODELS}
        groups = [(label, [m]) for m, label in known.items() if m in by_model]
        others = [m for m in by_model if m not in known]
        if others:
            groups.append((f"Übrige ({', '.join(OTHER.get(m, m) for m in others)})", others))
        groups.append(("Alle Modelle", list(by_model)))
        source = f"{position['evidence_id']} | SISTRIX, Antworttexte"
        placed = []
        for label, members in groups:
            judged, prominent, listed = (sum(by_model[m][k] for m in members) for k in ("judged", "prominent", "source_only"))
            placed.append([label, count(judged), share(prominent, judged), share(judged - prominent - listed, judged), share(listed, judged), source])
        tables.append({
            "title": "Platz der Marke in der Antwort",
            "note": f"Antworten, in denen {brand} im Text oder in der Quellenliste steht. Auffällig: im Einstieg, unter den ersten drei einer Aufzählung oder als "
                    "Hauptempfehlung. Eingeordnet von einer prüfenden Person anhand der Textstelle um die erste Nennung. Die Antwortliste von SISTRIX ist nicht deckungsgleich mit der Zählung der ersten Tabelle.",
            "columns": ["KI-Modell", "Antworten", "an auffälliger Stelle", "später oder nebenbei", "nur in der Quellenliste", "Evidenz"],
            "widths": [5.4, 2.6, 4.2, 4.2, 4.2, 6.1], "rows": placed,
        })
    themes, mentions = items.get("B22"), items.get("B18")
    if themes and mentions:
        observed, numbers = themes["observed_value"], mentions["observed_value"]["metrics"]
        positive, negative = numbers["positive_count"], numbers["negative_count"]
        tables.append({
            "title": "Beschriebene Stärken und Schwächen (Google AI Mode und AI Overviews)",
            "note": f"SISTRIX zählt {count(positive)} lobende und {count(negative)} kritische Nennungen. Die Aussagen geben wieder, was die KI-Antworten behaupten; sie sind nicht auf Richtigkeit geprüft.",
            "columns": ["Stärken", "Schwächen", "Evidenz"], "widths": [11.0, 11.0, 4.7],
            "rows": [["; ".join(observed["strong_themes"].values()), "; ".join(observed["weak_themes"].values()),
                      f"{mentions['evidence_id']}, {themes['evidence_id']} | SISTRIX, Sentiment"]],
        })

    impressions, pages = items.get("B26"), items.get("B27")
    if impressions and pages:
        window, joined = impressions["observed_value"], pages["observed_value"]
        tables.append({
            "title": "Einblendungen in Googles KI-Funktionen",
            "note": "Daten aus der Search Console der Website.",
            "columns": ["Kennzahl", "Wert", "Evidenz"], "widths": [11.0, 10.0, 5.7],
            "rows": [
                [f"Einblendungen {german(window['from'])} bis {german(window['to'])}", count(window["metrics"]["observed_count"]), f"{impressions['evidence_id']} | Search Console"],
                ["Letzte 28 Tage gegenüber den 28 Tagen davor", change(int(window["last_28_days"]), int(window["previous_28_days"])), f"{impressions['evidence_id']} | Search Console"],
                ["Seiten der wichtigsten Themencluster mit mindestens einer Einblendung",
                 f"{count(joined['with_impressions'])} von {count(joined['critical_pages'])}", f"{pages['evidence_id']} | Search Console"],
            ],
        })
    return {"title": "Marke in KI-Antworten", "intro": "Gemessene Werte ohne Bewertung. Aus diesem Abschnitt folgen keine Prioritäten und Empfehlungen.", "tables": tables}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reads", required=True, type=Path)
    parser.add_argument("--package", required=True, type=Path)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    facts = build(Reads(args.reads), json.loads(args.package.read_text(encoding="utf-8")), args.baseline)
    args.output.write_text(json.dumps(facts, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"status": "PASS", "tables": len(facts["tables"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
