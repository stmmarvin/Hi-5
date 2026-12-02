"""OCR met PaddleOCR: tekens op het kenteken en de landcode op de EU-strook lezen."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np

from kenteken.landcode import BEKENDE_LANDCODES

# Niet bij elke start online controleren waar de modellen staan (werkt ook offline).
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")

# Leesmodel: ± 250 ms per kenteken op CPU. Gemeten beter dan het lichtere
# 'en_PP-OCRv5_mobile_rec' (± 100 ms) en sneller dan 'PP-OCRv5_server_rec' (± 900 ms).
_LEESMODEL = "PP-OCRv6_medium_rec"

# Gemeten: 4 threads is snel en stabiel; meer (Paddle neemt standaard 10) is vaak trager.
# Op kleine computers blijft zo een kern vrij voor het camerabeeld.
_THREADS = max(1, min(4, (os.cpu_count() or 4) - 1))


@dataclass
class _Regel:
    tekst: str
    score: float
    xmin: float
    ymid: float
    hoogte: float


@lru_cache(maxsize=1)
def _ocr():
    
    from paddleocr import PaddleOCR
    try:  # PaddleOCR 3.x
        return PaddleOCR(
            # Lichte modellen: veel sneller op een gewone processor.
            text_detection_model_name="PP-OCRv5_mobile_det",
            text_recognition_model_name=_LEESMODEL,
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
            # oneDNN geeft in Paddle 3.x op CPU een NotImplementedError (o.a. Windows).
            enable_mkldnn=False,
            cpu_threads=_THREADS,
        )
    except (TypeError, ValueError):  # PaddleOCR 2.x
        return PaddleOCR(lang="en", use_angle_cls=False, show_log=False)


@lru_cache(maxsize=1)
def _lezer():
    """Alleen het leesmodel (geen tekst zoeken): YOLO heeft het kenteken al gevonden."""
    try:
        from paddleocr import TextRecognition
    except ImportError:  # PaddleOCR 2.x
        return None
    return TextRecognition(model_name=_LEESMODEL, enable_mkldnn=False, cpu_threads=_THREADS)


def laad_model() -> None:
    _ocr()
    _lezer()


def lees_regel(img: np.ndarray) -> tuple[str, float]:
    """Snel lezen van één regel tekst. Valt terug op lees_tekst() als het leesmodel ontbreekt."""
    if img is None or img.size == 0:
        return "", 0.0
    lezer = _lezer()
    if lezer is None:
        return lees_tekst(img)
    for res in lezer.predict(input=img):
        return str(res["rec_text"]), float(res["rec_score"])
    return "", 0.0


def lees_kenteken_tekst(img: np.ndarray, drempel: float) -> tuple[str, float]:
    """Eerst snel als één regel lezen; is dat te onzeker (bijv. kenteken op
    twee regels), dan de volledige OCR met tekst zoeken."""
    tekst, score = lees_regel(img)
    if score >= drempel:
        return tekst, score
    tekst2, score2 = lees_tekst(img)
    return (tekst2, score2) if score2 > score else (tekst, score)


def _regel(tekst, score, poly, index) -> _Regel:
    if poly is None:
        return _Regel(str(tekst), float(score), float(index), float(index), 1.0)
    p = np.asarray(poly, dtype=float).reshape(-1, 2)
    return _Regel(
        str(tekst), float(score), p[:, 0].min(),
        (p[:, 1].min() + p[:, 1].max()) / 2, max(1.0, p[:, 1].max() - p[:, 1].min()),
    )


def _lees_regels(img: np.ndarray) -> list[_Regel]:
    ocr = _ocr()
    regels: list[_Regel] = []
    if hasattr(ocr, "predict"):  # 3.x
        for res in ocr.predict(img):
            teksten, scores = res["rec_texts"], res["rec_scores"]
            polys = res.get("rec_polys")
            if polys is None or len(polys) != len(teksten):
                polys = [None] * len(teksten)
            regels += [_regel(t, s, p, i) for i, (t, s, p) in enumerate(zip(teksten, scores, polys))]
    else:  # 2.x
        for i, (box, (tekst, score)) in enumerate((ocr.ocr(img, cls=False) or [[]])[0] or []):
            regels.append(_regel(tekst, score, box, i))
    return [r for r in regels if r.tekst.strip()]


def lees_tekst(img: np.ndarray) -> tuple[str, float]:
    """Leest alle tekst; meerdere regels (kentekens op 2 regels) van boven naar beneden.

    Betrouwbaarheid = laagste score van alle stukken (voorzichtig).
    """
    if img is None or img.size == 0:
        return "", 0.0
    regels = sorted(_lees_regels(img), key=lambda r: r.ymid)
    if not regels:
        return "", 0.0
    rijen: list[list[_Regel]] = []
    for r in regels:
        if rijen and abs(r.ymid - rijen[-1][-1].ymid) < 0.5 * r.hoogte:
            rijen[-1].append(r)
        else:
            rijen.append([r])
    tekst = " ".join(r.tekst for rij in rijen for r in sorted(rij, key=lambda r: r.xmin))
    return tekst, min(r.score for r in regels)


def lees_landcode(band: np.ndarray | None) -> str | None:
    """Landcode van de blauwe EU-strook (B, D, F, NL ...) of None."""
    if band is None or band.size == 0 or band.shape[1] < 4:
        return None
    # De letters staan onderin de strook; vergroten helpt bij kleine stroken.
    onder = band[band.shape[0] // 2:, :]
    for deel in (onder, band):
        schaal = max(1.0, 48 / max(1, deel.shape[0]))
        groot = cv2.resize(deel, None, fx=schaal, fy=schaal, interpolation=cv2.INTER_CUBIC)
        tekst, score = lees_regel(groot)
        letters = re.sub(r"[^A-Z]", "", tekst.upper())
        if letters in BEKENDE_LANDCODES and score >= 0.5:
            return letters
    return None
