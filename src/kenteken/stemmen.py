"""Stemmen over meerdere camerabeelden: pas beslissen als dezelfde lezing
meerdere keren voorkomt. Zo telt één toevallige leesfout niet mee."""
from __future__ import annotations

from collections import Counter, deque
from typing import Hashable


class Stemmer:
    def __init__(self, nodig: int = 3, venster: int = 5):
        self.nodig = nodig
        self._lezingen: deque = deque(maxlen=venster)

    def voeg_toe(self, sleutel: Hashable | None) -> Hashable | None:
        """Voeg een lezing toe (None = niets bruikbaars gelezen).

        Geeft de lezing terug zodra die minstens `nodig` keer in het venster staat.
        """
        self._lezingen.append(sleutel)
        tellingen = Counter(s for s in self._lezingen if s is not None)
        if not tellingen:
            return None
        sleutel, aantal = tellingen.most_common(1)[0]
        return sleutel if aantal >= self.nodig else None

    def reset(self) -> None:
        self._lezingen.clear()
