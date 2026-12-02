"""Prototype slagboom: foto -> OPEN of INTERCOM.

    python -m kenteken.herken testfotos/duits.jpg
    python -m kenteken.herken testfotos/duits.jpg --datum 2026-07-20
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date, datetime

import cv2

from kenteken import config
from kenteken.beslissing import Resultaat, beslis
from kenteken.database import log_camerareg, verbinding, zoek_reserveringen
from kenteken.pipeline import laad_modellen, lees_kenteken


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Herken een kenteken op een foto en bedien de (gesimuleerde) slagboom.")
    p.add_argument("afbeelding", help="pad naar de foto")
    p.add_argument("--datum", type=date.fromisoformat, default=None, help="simuleer een andere datum (JJJJ-MM-DD)")
    p.add_argument("--niet-loggen", action="store_true", help="niet opslaan in camerareg")
    args = p.parse_args(argv)

    img = cv2.imread(args.afbeelding)
    if img is None:
        print(f"Kan afbeelding niet openen: {args.afbeelding}", file=sys.stderr)
        return 2

    laad_modellen()  # telt niet mee in de verwerkingstijd

    start = time.perf_counter()
    lezing = lees_kenteken(img)
    vandaag = args.datum or date.today()
    with verbinding() as conn:
        reserveringen = zoek_reserveringen(conn, lezing.kandidaten)
        besluit = beslis(lezing.kandidaten, reserveringen, lezing.betrouwbaarheid, vandaag, config.MIN_BETROUWBAARHEID)
        totaal_s = time.perf_counter() - start
        if not args.niet_loggen:
            log_camerareg(conn, besluit, datetime.now())

    # Landcode van de kandidaat die bij de reservering hoort (anders de eerste).
    r = besluit.reservering
    beste = next((k for k in lezing.kandidaten if r and k.kenteken == r.kenteken), None) \
        or (lezing.kandidaten[0] if lezing.kandidaten else None)

    print(f"OCR-tekst       : {lezing.ocr_tekst or '-'}")
    print(f"EU-strook       : {lezing.band_code or '-'}")
    print(f"Kenteken        : {beste.kenteken if beste else '-'}  |  Land: {beste.landcode if beste else '-'}")
    print(f"Betrouwbaarheid : {lezing.betrouwbaarheid:.2f} (drempel {config.MIN_BETROUWBAARHEID:.2f})")
    print(f"Verwerkingstijd : {totaal_s:.2f} s (max {config.MAX_VERWERKINGSTIJD_S:.0f} s)")
    if r:
        print(f"Verblijf        : bezoeker {r.id} {r.naam} ({r.aankomst} t/m {r.vertrek})")
    print()
    if besluit.resultaat is Resultaat.OPEN:
        print(">>> SLAGBOOM OPEN")
    else:
        print(f">>> SLAGBOOM DICHT - meld u aan via de intercom ({besluit.reden})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
