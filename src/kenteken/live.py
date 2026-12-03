"""Live doorgeven wat de camera bij de slagboom doet, aan het beheer op de website.

De camera (kenteken.camera) stuurt elke paar seconden een hartslag ("ik sta aan")
en na elke beslissing een melding (OPEN / INTERCOM) naar de websiteserver
(kenteken.website). Het beheer laat dat live zien.

- Draait de website niet? Dan merkt de camera daar niets van: versturen gebeurt
  op de achtergrond en fouten worden genegeerd. De slagboom werkt gewoon door.
- Meldingen staan alleen in het geheugen van de websiteserver (niet in de
  database) en verdwijnen na een paar uur of bij herstarten (AVG: kentekens van
  onbekende auto's worden niet bewaard).
"""
from __future__ import annotations

import json
import threading
import time
import urllib.request
from collections import deque
from datetime import datetime

from kenteken import config

HARTSLAG_S = 5           # camera stuurt elke 5 s een hartslag
CAMERA_AAN_BINNEN_S = 15  # geen hartslag in 15 s -> camera staat uit
BEWAAR_S = 3 * 3600      # meldingen 3 uur in het geheugen houden
MAX_MELDINGEN = 100


# --- Websiteserver: bijhouden ---------------------------------------------------

class CameraStatus:
    def __init__(self) -> None:
        self._slot = threading.Lock()
        self._laatste_hartslag: float | None = None
        self._bron: str | None = None
        self._meldingen: deque[dict] = deque(maxlen=MAX_MELDINGEN)

    def verwerk(self, bericht: dict, nu: float | None = None) -> None:
        nu = time.time() if nu is None else nu
        soort = bericht.get("soort")
        with self._slot:
            if soort == "uit":
                self._laatste_hartslag = None
                return
            self._laatste_hartslag = nu
            self._bron = str(bericht.get("bron") or "")[:100] or self._bron
            if soort == "besluit":
                self._meldingen.appendleft({
                    "tijd": datetime.fromtimestamp(nu).isoformat(timespec="seconds"),
                    "resultaat": "OPEN" if bericht.get("resultaat") == "OPEN" else "INTERCOM",
                    "kenteken": str(bericht.get("kenteken") or "")[:15],
                    "land": str(bericht.get("land") or "")[:3],
                    "naam": str(bericht.get("naam") or "")[:100],
                    "reden": str(bericht.get("reden") or "")[:200],
                    "_ts": nu,
                })

    def overzicht(self, nu: float | None = None) -> dict:
        nu = time.time() if nu is None else nu
        with self._slot:
            while self._meldingen and nu - self._meldingen[-1]["_ts"] > BEWAAR_S:
                self._meldingen.pop()
            aan = self._laatste_hartslag is not None and nu - self._laatste_hartslag <= CAMERA_AAN_BINNEN_S
            return {
                "aan": aan,
                "bron": self._bron,
                "laatst_gezien": (datetime.fromtimestamp(self._laatste_hartslag).isoformat(timespec="seconds")
                                  if self._laatste_hartslag else None),
                "meldingen": [{k: v for k, v in m.items() if not k.startswith("_")} for m in self._meldingen],
            }


# --- Camera: versturen ----------------------------------------------------------

def _verstuur(bericht: dict) -> None:
    try:
        data = json.dumps(bericht).encode("utf-8")
        verzoek = urllib.request.Request(
            config.WEBSITE_URL.rstrip("/") + "/api/camera", data=data,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        urllib.request.urlopen(verzoek, timeout=1).close()
    except Exception:
        pass  # website draait niet: geen probleem voor de slagboom


def meld(bericht: dict, wacht: bool = False) -> None:
    """Stuur een bericht naar de website zonder de camera op te houden."""
    if not config.WEBSITE_URL:
        return
    if wacht:
        _verstuur(bericht)
    else:
        threading.Thread(target=_verstuur, args=(bericht,), daemon=True).start()


class Hartslag:
    """Roep tik() aan in de cameralus; stuurt hooguit elke HARTSLAG_S een hartslag."""

    def __init__(self, bron: str) -> None:
        self.bron = bron
        self._vorige = 0.0

    def tik(self) -> None:
        nu = time.monotonic()
        if nu - self._vorige >= HARTSLAG_S:
            self._vorige = nu
            meld({"soort": "hartslag", "bron": self.bron})
