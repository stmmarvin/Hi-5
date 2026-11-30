"""Beeldbewerking: kenteken uitsnijden, blauwe stroken scheiden, contrast verbeteren."""
from __future__ import annotations

import cv2
import numpy as np

# HSV-bereik voor het blauw van de EU-strook (en de Franse regiostrook).
_BLAUW_MIN = (95, 80, 40)
_BLAUW_MAX = (135, 255, 255)


def snijd_uit(img: np.ndarray, box: tuple[int, int, int, int], marge: float = 0.05) -> np.ndarray:
    h, w = img.shape[:2]
    x1, y1, x2, y2 = box
    mx, my = int((x2 - x1) * marge), int((y2 - y1) * marge)
    return img[max(0, y1 - my): min(h, y2 + my), max(0, x1 - mx): min(w, x2 + mx)]


def _breedte_blauwe_strook(fracties: np.ndarray) -> int:
    """Aantal kolommen vanaf de rand dat bij een blauwe strook hoort (0 = geen)."""
    n = len(fracties)
    zoekgebied = int(n * 0.25)
    start, beste = None, (0, 0)
    for i in range(zoekgebied):
        if fracties[i] >= 0.35:
            if start is None:
                start = i
            if i + 1 - start > beste[1] - beste[0]:
                beste = (start, i + 1)
        else:
            start = None
    begin, eind = beste
    if eind - begin < max(2, int(n * 0.04)) or begin > n * 0.10:
        return 0
    return eind


def splits_blauwe_stroken(crop: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
    """Geeft (kenteken zonder stroken, linker EU-strook of None).

    De rechter strook (Frankrijk: regionummer + logo) wordt weggegooid, omdat
    dat nummer niet bij het kenteken hoort.
    """
    if crop.size == 0:
        return crop, None
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    fracties = cv2.inRange(hsv, _BLAUW_MIN, _BLAUW_MAX).mean(axis=0) / 255.0
    links = _breedte_blauwe_strook(fracties)
    rechts = _breedte_blauwe_strook(fracties[::-1])
    w = crop.shape[1]
    band = crop[:, :links] if links else None
    kern = crop[:, links: w - rechts]
    return (kern if kern.size else crop), band


def verbeter_voor_ocr(img: np.ndarray, min_hoogte: int = 64) -> np.ndarray:
    if img.size == 0:
        return img
    h = img.shape[0]
    if h < min_hoogte:
        schaal = min_hoogte / h
        img = cv2.resize(img, None, fx=schaal, fy=schaal, interpolation=cv2.INTER_CUBIC)
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l_kanaal, a, b = cv2.split(lab)
    l_kanaal = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(l_kanaal)
    return cv2.cvtColor(cv2.merge((l_kanaal, a, b)), cv2.COLOR_LAB2BGR)
