"""Kentekentekst normaliseren, controleren op landformaat en kandidaten bepalen.

OCR haalt soms tekens door elkaar (O/0, I/1, B/8 ...). Daarom maken we van de
gelezen tekst varianten en houden we alleen de varianten over die passen bij het
kentekenformaat van een land. Is de landcode van de blauwe EU-strook gelezen,
dan kijken we alleen naar dat land.
"""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass

# Formaten na normalisatie (alleen A-Z en 0-9). Uitbreiden voor meer landen.
PATRONEN: dict[str, list[str]] = {
    # België: 1-ABC-123 (sinds 2008) en ouder ABC-123
    "B": [r"[1-9][A-Z]{3}[0-9]{3}", r"[A-Z]{3}[0-9]{3}"],
    # Duitsland: stadscode (1-3) + 1-2 letters + 1-4 cijfers, optioneel E/H, max 8 tekens
    "D": [r"(?=[A-Z0-9]{3,9}$)[A-Z]{2,5}[1-9][0-9]{0,3}[EH]?"],
    # Frankrijk: AB-123-CD (SIV, sinds 2009) en ouder 1234-AB-56 (FNI)
    "F": [r"[A-Z]{2}[0-9]{3}[A-Z]{2}", r"[0-9]{1,4}[A-Z]{1,3}[0-9]{2}"],
    # Nederland: gangbare sidecodes
    "NL": [
        r"[A-Z]{2}[0-9]{4}", r"[0-9]{4}[A-Z]{2}", r"[0-9]{2}[A-Z]{2}[0-9]{2}",
        r"[A-Z]{2}[0-9]{2}[A-Z]{2}", r"[A-Z]{4}[0-9]{2}", r"[0-9]{2}[A-Z]{4}",
        r"[0-9]{2}[A-Z]{3}[0-9]", r"[0-9][A-Z]{3}[0-9]{2}", r"[A-Z]{2}[0-9]{3}[A-Z]",
        r"[A-Z][0-9]{3}[A-Z]{2}", r"[A-Z]{3}[0-9]{2}[A-Z]", r"[A-Z][0-9]{2}[A-Z]{3}",
        r"[0-9][A-Z]{2}[0-9]{3}", r"[0-9]{3}[A-Z]{2}[0-9]",
    ],
}
_GECOMPILEERD = {land: [re.compile(p) for p in ps] for land, ps in PATRONEN.items()}

# Landcodes die op de EU-strook kunnen staan. Landen zonder patroon hierboven
# worden geaccepteerd zonder formaatcontrole (alleen als de strook gelezen is).
BEKENDE_LANDCODES = {
    "A", "B", "BG", "CH", "CZ", "D", "DK", "E", "EST", "F", "FIN", "GB", "GR", "H",
    "HR", "I", "IRL", "L", "LT", "LV", "M", "NL", "P", "PL", "RO", "S", "SK", "SLO",
    "UK",
}

# Tekens die OCR vaak verwisselt.
VERWISSELBAAR = {
    "0": "O", "O": "0", "1": "I", "I": "1", "8": "B", "B": "8",
    "5": "S", "S": "5", "2": "Z", "Z": "2", "6": "G", "G": "6",
}
MAX_ONZEKERE_POSITIES = 8  # 2^8 = 256 varianten maximaal


@dataclass(frozen=True)
class Kandidaat:
    kenteken: str
    landcode: str
    aanpassingen: int  # aantal verwisselde tekens t.o.v. de OCR-tekst


def normaliseer(tekst: str | None) -> str:
    """'m-ab 1234' -> 'MAB1234'."""
    if not tekst:
        return ""
    tekst = tekst.upper().translate(str.maketrans("ÄÖÜ", "AOU"))
    return re.sub(r"[^A-Z0-9]", "", tekst)


def past_bij_land(kenteken: str, landcode: str) -> bool:
    patronen = _GECOMPILEERD.get(landcode)
    if patronen is None:
        return False
    k = normaliseer(kenteken)
    return any(p.fullmatch(k) for p in patronen)


def is_geldig_voor_invoer(kenteken: str, landcode: str) -> bool:
    """Controle bij het invoeren van een reservering."""
    k = normaliseer(kenteken)
    if landcode in _GECOMPILEERD:
        return past_bij_land(k, landcode)
    return landcode in BEKENDE_LANDCODES and 2 <= len(k) <= 10


def _varianten(tekst: str):
    posities = [i for i, c in enumerate(tekst) if c in VERWISSELBAAR]
    if len(posities) > MAX_ONZEKERE_POSITIES:
        yield tekst, 0
        return
    opties = [(tekst[i], VERWISSELBAAR[tekst[i]]) for i in posities]
    for keuze in itertools.product(*opties):
        tekens = list(tekst)
        for i, c in zip(posities, keuze):
            tekens[i] = c
        aanpassingen = sum(1 for i, c in zip(posities, keuze) if c != tekst[i])
        yield "".join(tekens), aanpassingen


def kandidaten(ocr_tekst: str, band_code: str | None = None) -> list[Kandidaat]:
    """Alle (kenteken, land)-combinaties die passen, minst aangepaste eerst."""
    tekst = normaliseer(ocr_tekst)
    if not tekst:
        return []

    if band_code and band_code not in _GECOMPILEERD:
        if band_code in BEKENDE_LANDCODES and 2 <= len(tekst) <= 10:
            return [Kandidaat(tekst, band_code, 0)]
        return []

    landen = [band_code] if band_code else list(_GECOMPILEERD)
    gevonden: dict[tuple[str, str], int] = {}
    for variant, n in _varianten(tekst):
        for land in landen:
            if past_bij_land(variant, land):
                sleutel = (variant, land)
                if sleutel not in gevonden or n < gevonden[sleutel]:
                    gevonden[sleutel] = n

    return sorted(
        (Kandidaat(k, land, n) for (k, land), n in gevonden.items()),
        key=lambda c: (c.aanpassingen, c.landcode, c.kenteken),
    )
