"""Intercom bij de slagboom: de gast belt, de receptie kiest open of dicht."""
from __future__ import annotations

import secrets
import threading
import time
from datetime import datetime

GEEN_ANTWOORD_S = 60
BEWAAR_S = 3600
MAX_WACHTEND = 3

WACHT = "wacht"
OPEN = "open"
DICHT = "dicht"
GEEN_ANTWOORD = "geen_antwoord"

class TeVeelOproepen(Exception):
    pass

class Intercom:
    def __init__(self) -> None:
        self._slot = threading.Lock()
        self._oproepen: dict[str, dict] = {}

    @staticmethod
    def _publiek(o: dict) -> dict:
            return {
                "id": o["id"],
                "status": o["status"],
                "tijd": datetime.fromtimestamp(o["begonnen"]).isoformat(timespec="seconds"),
            }
        
    def _bijwerken(self, nu: float) -> None:
            for id_, o in list(self._oproepen.items()):
                # Te lang niet opgenomen -> geen antwoord
                if o["status"] == WACHT and nu - o["begonnen"] > GEEN_ANTWOORD_S:
                    o["status"] = GEEN_ANTWOORD
                    o["afgehandeld"] = nu
                # Al lang afgehandeld -> opruimen
                if o["status"] != WACHT and nu - o["afgehandeld"] > BEWAAR_S:
                    del self._oproepen[id_]


    def bel(self, nu: float | None = None) -> dict:
            nu = time.time() if nu is None else nu
            with self._slot:
                self._bijwerken(nu)
                wachtend = sum(o["status"] == WACHT for o in self._oproepen.values())
                if wachtend >= MAX_WACHTEND:
                    raise TeVeelOproepen("Er wordt al gebeld. Een ogenblik geduld.")
                id_ = secrets.token_urlsafe(12)
                self._oproepen[id_] = {
                    "id": id_,
                    "status": WACHT,
                    "begonnen": nu,
                    "afgehandeld": None,
                }
                return self._publiek(self._oproepen[id_])

    def status(self, id_: str, nu: float | None = None) -> dict | None:
            nu = time.time() if nu is None else nu
            with self._slot:
                self._bijwerken(nu)
                o = self._oproepen.get(id_)
                return self._publiek(o) if o else None
            
    def beantwoord(self, id_: str, actie: str, nu: float | None = None) -> dict | None:
            nu = time.time() if nu is None else nu
            if actie not in ("open", "dicht"):
                raise ValueError("Kies 'open' of 'dicht'.")
            with self._slot:
                self._bijwerken(nu)
                o = self._oproepen.get(id_)
                if o is None:
                    return None
                if o["status"] == WACHT:
                    o["status"] = OPEN if actie == "open" else DICHT
                    o["afgehandeld"] = nu
                return self._publiek(o)
                
    def overzicht(self, nu: float | None = None) -> list[dict]:
            nu = time.time() if nu is None else nu
            with self._slot:
                self._bijwerken(nu)
                lijst = sorted(self._oproepen.values(), key=lambda o: o["begonnen"], reverse=True)
                return [self._publiek(o) for o in lijst]