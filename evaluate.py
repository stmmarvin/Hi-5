"""Meet de kwaliteitscriteria op de testset en schrijf een testrapport.

- Minimaal 95% van de buitenlandse kentekens correct herkend bij daglicht
- Herkenning binnen 3 seconden

Testset: foto's in testfotos/ + testfotos/labels.csv met kolommen
    bestand,kenteken,landcode,omstandigheid
    duits_01.jpg,MAB1234,D,daglicht

    python evaluate.py
"""
from __future__ import annotations

import argparse
import csv
import statistics
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

import cv2  # noqa: E402

from kenteken import config  # noqa: E402
from kenteken.landcode import normaliseer  # noqa: E402
from kenteken.pipeline import laad_modellen, lees_kenteken  # noqa: E402

DOEL_NAUWKEURIGHEID = 0.95


def main() -> int:
    p = argparse.ArgumentParser(description="Evalueer nauwkeurigheid en snelheid op de testset.")
    p.add_argument("--map", default="testfotos")
    p.add_argument("--labels", default="testfotos/labels.csv")
    p.add_argument("--uitvoer", default="rapporten")
    args = p.parse_args()

    with open(args.labels, newline="", encoding="utf-8") as f:
        rijen = list(csv.DictReader(f))
    if not rijen:
        print("Geen testfoto's in labels.csv")
        return 1

    laad_modellen()
    resultaten = []
    for rij in rijen:
        img = cv2.imread(str(Path(args.map) / rij["bestand"]))
        if img is None:
            print(f"Overgeslagen (niet te openen): {rij['bestand']}")
            continue
        verwacht = (normaliseer(rij["kenteken"]), rij["landcode"].strip().upper())
        lezing = lees_kenteken(img)
        sleutels = [(k.kenteken, k.landcode) for k in lezing.kandidaten]
        zeker = lezing.betrouwbaarheid >= config.MIN_BETROUWBAARHEID
        resultaten.append({
            **rij,
            "gelezen": lezing.ocr_tekst,
            "band": lezing.band_code or "-",
            "betrouwbaarheid": lezing.betrouwbaarheid,
            "tijd": lezing.verwerkingstijd_s,
            # Systeem: slagboom zou opengaan als dit kenteken gereserveerd is.
            "correct": zeker and verwacht in sleutels,
            # Strikt: de eerste kandidaat is precies goed.
            "top1": zeker and bool(sleutels) and sleutels[0] == verwacht,
        })

    groepen = defaultdict(list)
    for r in resultaten:
        groepen[(r["landcode"].upper(), r["omstandigheid"])].append(r)
    daglicht = [r for r in resultaten if r["omstandigheid"].lower() == "daglicht"]
    daglicht_score = sum(r["correct"] for r in daglicht) / len(daglicht) if daglicht else 0.0
    tijden = sorted(r["tijd"] for r in resultaten)
    p95 = tijden[min(len(tijden) - 1, int(len(tijden) * 0.95))]

    regels = [
        f"# Testrapport kentekenherkenning ({datetime.now():%Y-%m-%d %H:%M})",
        "",
        f"Aantal testfoto's: {len(resultaten)} | drempel betrouwbaarheid: {config.MIN_BETROUWBAARHEID:.2f}",
        "",
        "## Kwaliteitscriteria",
        "",
        "| Criterium | Gemeten | Doel | Behaald |",
        "|---|---|---|---|",
        f"| Correct bij daglicht | {daglicht_score:.1%} ({len(daglicht)} foto's) | ≥ 95% | "
        f"{'✅' if daglicht_score >= DOEL_NAUWKEURIGHEID else '❌'} |",
        f"| Herkenningstijd (max) | {max(tijden):.2f} s | ≤ 3 s | "
        f"{'✅' if max(tijden) <= config.MAX_VERWERKINGSTIJD_S else '❌'} |",
        f"| Herkenningstijd (gem. / p95) | {statistics.mean(tijden):.2f} s / {p95:.2f} s | | |",
        "",
        "## Per land en omstandigheid",
        "",
        "| Land | Omstandigheid | Aantal | Correct | Strikt (top-1) |",
        "|---|---|---|---|---|",
    ]
    for (land, omst), groep in sorted(groepen.items()):
        n = len(groep)
        regels.append(
            f"| {land} | {omst} | {n} | {sum(r['correct'] for r in groep) / n:.1%} | "
            f"{sum(r['top1'] for r in groep) / n:.1%} |"
        )
    regels += ["", "## Foute herkenningen", "", "| Bestand | Verwacht | Gelezen | Strook | Betrouwbaarheid |", "|---|---|---|---|---|"]
    for r in resultaten:
        if not r["correct"]:
            regels.append(
                f"| {r['bestand']} | {r['kenteken']} ({r['landcode']}) | {r['gelezen'] or '-'} | "
                f"{r['band']} | {r['betrouwbaarheid']:.2f} |"
            )
    regels += [
        "",
        "*Correct* = kenteken + landcode zitten in de kandidaten en de betrouwbaarheid haalt de drempel "
        "(de slagboom gaat open als het kenteken gereserveerd is). *Strikt* = de eerste kandidaat is exact goed. "
        "De tijd is zonder het laden van de modellen; de databasecontrole voegt enkele milliseconden toe.",
    ]

    Path(args.uitvoer).mkdir(exist_ok=True)
    pad = Path(args.uitvoer) / f"testrapport_{datetime.now():%Y%m%d_%H%M}.md"
    pad.write_text("\n".join(regels), encoding="utf-8")
    print("\n".join(regels[:12]))
    print(f"\nRapport opgeslagen: {pad}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
