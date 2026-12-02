"""Foto -> kenteken + landcode (zonder database). Gebruikt door herken.py en evaluate.py."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from kenteken import config, detectie, ocr
from kenteken.landcode import Kandidaat, kandidaten
from kenteken.voorbewerking import snijd_uit, splits_blauwe_stroken, verbeter_voor_ocr


@dataclass
class Lezing:
    gevonden: bool
    ocr_tekst: str = ""
    band_code: str | None = None
    betrouwbaarheid: float = 0.0
    detectie_conf: float = 0.0
    kandidaten: list[Kandidaat] = field(default_factory=list)
    verwerkingstijd_s: float = 0.0
    box: tuple[int, int, int, int] | None = None  # plek van het kenteken in de foto


def laad_modellen() -> None:
    """Modellen vooraf laden en opwarmen, zodat dat niet in de 3 seconden meetelt.
    (De eerste voorspelling van een model is veel trager dan de volgende.)"""
    detectie.laad_model()
    ocr.laad_model()
    detectie.detecteer(np.zeros((640, 640, 3), dtype=np.uint8))
    leeg = np.full((64, 200, 3), 255, dtype=np.uint8)
    ocr.lees_tekst(leeg)
    ocr.lees_regel(leeg)


def lees_kenteken(img: np.ndarray) -> Lezing:
    start = time.perf_counter()
    detecties = detectie.detecteer(img)
    platen = [d for d in detecties if detectie.is_kenteken(d)]
    if not platen:
        return Lezing(False, verwerkingstijd_s=time.perf_counter() - start)

    plaat = max(platen, key=lambda d: d.conf)
    kern, band = splits_blauwe_stroken(snijd_uit(img, plaat.box))

    # Landcode: eerst een door YOLO gevonden EU-strook, anders de blauwe strook links.
    band_code = None
    banden = [d for d in detecties if detectie.is_eu_band(d) and detectie.ligt_binnen(d.box, plaat.box)]
    if banden:
        beste_band = max(banden, key=lambda d: d.conf)
        band_code = ocr.lees_landcode(snijd_uit(img, beste_band.box, marge=0.0))
    if band_code is None:
        band_code = ocr.lees_landcode(band)

    tekst, score = ocr.lees_kenteken_tekst(verbeter_voor_ocr(kern), config.MIN_BETROUWBAARHEID)
    return Lezing(
        gevonden=True,
        ocr_tekst=tekst,
        band_code=band_code,
        betrouwbaarheid=score,
        detectie_conf=plaat.conf,
        kandidaten=kandidaten(tekst, band_code),
        verwerkingstijd_s=time.perf_counter() - start,
        box=plaat.box,
    )
