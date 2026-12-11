"""Een getekende slagboom in het camerabeeld, die open- en dichtgaat.

Alleen voor het beeld (demo): je ziet wat de echte slagboom zou doen.
Hoek 0 = dicht (arm horizontaal), 90 = open (arm recht omhoog).
"""
from __future__ import annotations

import math

import cv2

BEWEEG_S = 1.0  # zo lang duurt openen of dichtgaan

ROOD, WIT, GROEN = (0, 0, 210), (255, 255, 255), (0, 200, 0)
PAAL, DONKER = (70, 70, 70), (30, 30, 30)


def _vloeiend(p: float) -> float:
    """Langzaam beginnen en langzaam stoppen (0..1 -> 0..1)."""
    return p * p * (3 - 2 * p)


class SlagboomAnimatie:
    """Houdt bij hoe ver de slagboom open staat."""

    def __init__(self) -> None:
        self._open_tot: float | None = None
        self._start: float = 0.0  # moment waarop de arm (denkbeeldig) vanaf dicht begon te openen

    def _stand(self, nu: float) -> float:
        """Hoe ver open, 0..1 (lineair)."""
        if self._open_tot is None:
            return 0.0
        if nu < self._open_tot:
            return min(1.0, max(0.0, (nu - self._start) / BEWEEG_S))
        omhoog = min(1.0, max(0.0, (self._open_tot - self._start) / BEWEEG_S))
        return max(0.0, omhoog - (nu - self._open_tot) / BEWEEG_S)

    def open(self, nu: float, duur: float) -> None:
        """Slagboom open, en na `duur` seconden weer dicht. Gaat verder vanaf de huidige stand."""
        self._start = nu - self._stand(nu) * BEWEEG_S
        self._open_tot = nu + duur

    def hoek(self, nu: float) -> float:
        return 90.0 * _vloeiend(self._stand(nu))


def teken_slagboom(beeld, hoek: float) -> None:
    """Tekent paal, lampje en arm groot in het midden van het beeld.
    Dicht ligt de arm horizontaal over het midden; open staat hij recht omhoog."""
    h, w = beeld.shape[:2]
    py = h - 90  # draaipunt: ruimte eronder voor paal en lampje
    lengte = int(min(w * 0.6, py - 110))  # open: blijft onder de tekstbalk bovenin
    if lengte < 40:
        return
    dik = max(10, lengte // 14)
    paal = max(14, dik)  # halve breedte van de paal
    px = w // 2 + lengte // 2  # draaipunt rechts, arm wijst (dicht) naar links

    cv2.rectangle(beeld, (px - paal, py), (px + paal, h), PAAL, -1)
    cv2.rectangle(beeld, (px - paal, py), (px + paal, h), DONKER, 3)

    rad = math.radians(hoek)
    dx, dy = -math.cos(rad), -math.sin(rad)  # dicht = naar links, open = omhoog
    stukken = 10
    for i in range(stukken):
        a, b = i / stukken * lengte, (i + 1) / stukken * lengte
        p1 = (int(px + dx * a), int(py + dy * a))
        p2 = (int(px + dx * b), int(py + dy * b))
        cv2.line(beeld, p1, p2, ROOD if i % 2 == 0 else WIT, dik, cv2.LINE_AA)
    eind = (int(px + dx * lengte), int(py + dy * lengte))
    cv2.circle(beeld, eind, dik // 2, ROOD, -1, cv2.LINE_AA)
    cv2.circle(beeld, (px, py), dik // 2 + 6, DONKER, -1, cv2.LINE_AA)

    lamp = GROEN if hoek > 1 else ROOD
    straal = min(28, max(10, paal - 4))
    cv2.circle(beeld, (px, py + 50), straal, lamp, -1, cv2.LINE_AA)
    cv2.circle(beeld, (px, py + 50), straal, DONKER, 2, cv2.LINE_AA)
