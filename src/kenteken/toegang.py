"""Toegangslijst: kentekens die op vaste dagen en tijden naar binnen mogen
(medewerkers, later ook leveranciers e.d.).

Tabel 'toegang' wordt bij het eerste gebruik aangemaakt als die nog niet bestaat.
"""
from __future__ import annotations

import re
from datetime import datetime, time, timedelta

from kenteken.beslissing import Toegang
from kenteken.landcode import Kandidaat, is_geldig_voor_invoer, normaliseer
from kenteken.reserveringen import Ongeldig

SOORTEN = ("medewerker", "leverancier", "overig")
DAGNAMEN = {"1": "ma", "2": "di", "3": "wo", "4": "do", "5": "vr", "6": "za", "7": "zo"}

_TABEL = """
CREATE TABLE IF NOT EXISTS toegang (
    toegang_id    INT AUTO_INCREMENT PRIMARY KEY,
    naam          VARCHAR(100) NOT NULL,
    soort         VARCHAR(20)  NOT NULL DEFAULT 'medewerker',
    kenteken      VARCHAR(12)  NOT NULL,
    landcode      VARCHAR(4)   NOT NULL DEFAULT 'NL',
    dagen         VARCHAR(7)   NOT NULL,
    van           TIME         NOT NULL,
    tot           TIME         NOT NULL,
    opmerking     VARCHAR(200) NULL,
    laatst_gezien DATETIME     NULL,
    aangemaakt    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""
_tabel_klaar = False


def zorg_voor_tabel(conn) -> None:
    global _tabel_klaar
    if _tabel_klaar:
        return
    with conn.cursor() as cur:
        cur.execute(_TABEL)
    _tabel_klaar = True


def _naar_tijd(w) -> time:
    if isinstance(w, timedelta):
        s = int(w.total_seconds()) % 86400
        return time(s // 3600, s % 3600 // 60)
    return w


def _naar_toegang(r: dict) -> Toegang:
    return Toegang(id=r["toegang_id"], naam=r["naam"], soort=r["soort"], kenteken=r["kenteken"],
                   landcode=r["landcode"] or None, dagen=r["dagen"],
                   van=_naar_tijd(r["van"]), tot=_naar_tijd(r["tot"]))


def zoek(conn, kandidaten: list[Kandidaat]) -> list[Toegang]:
    kentekens = sorted({k.kenteken for k in kandidaten})
    if not kentekens:
        return []
    zorg_voor_tabel(conn)
    with conn.cursor() as cur:
        cur.execute(f"SELECT * FROM toegang WHERE kenteken IN ({', '.join(['%s'] * len(kentekens))})", kentekens)
        return [_naar_toegang(r) for r in cur.fetchall()]


def gezien(conn, toegang_id: int, moment: datetime) -> None:
    with conn.cursor() as cur:
        cur.execute("UPDATE toegang SET laatst_gezien = %s WHERE toegang_id = %s",
                    (moment.replace(microsecond=0), toegang_id))


def lijst(conn, moment: datetime | None = None) -> list[dict]:
    zorg_voor_tabel(conn)
    moment = moment or datetime.now()
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM toegang ORDER BY soort, naam, toegang_id")
        rijen = cur.fetchall()
    uit = []
    for r in rijen:
        t = _naar_toegang(r)
        uit.append({
            "id": t.id, "naam": t.naam, "soort": t.soort, "kenteken": t.kenteken,
            "landcode": t.landcode or "", "dagen": t.dagen,
            "van": t.van.strftime("%H:%M"), "tot": t.tot.strftime("%H:%M"),
            "opmerking": r.get("opmerking") or "",
            "laatst_gezien": r["laatst_gezien"].isoformat(timespec="seconds") if r.get("laatst_gezien") else None,
            "nu_welkom": t.geldig_op(moment),
        })
    return uit


def _tijd(tekst: str) -> time | None:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", tekst)
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        return None
    return time(int(m[1]), int(m[2]))


def controleer(invoer: dict) -> dict:
    """Controleert het formulier in Beheer. Gooit Ongeldig bij fouten."""
    tekst = {k: str(invoer.get(k) or "").strip() for k in
             ("naam", "soort", "kenteken", "landcode", "van", "tot", "opmerking")}
    fouten: dict[str, str] = {}

    naam = tekst["naam"]
    if not naam or len(naam) > 100:
        fouten["naam"] = "Vul een naam in."
    soort = tekst["soort"].lower() or "medewerker"
    if soort not in SOORTEN:
        fouten["soort"] = "Kies een soort."
    land = tekst["landcode"].upper() or "NL"
    kenteken = normaliseer(tekst["kenteken"])
    if not is_geldig_voor_invoer(kenteken, land):
        fouten["kenteken"] = "Dit is geen geldig kenteken voor dit land."

    dagen_in = invoer.get("dagen") or []
    if isinstance(dagen_in, str):
        dagen_in = list(dagen_in)
    dagen = "".join(sorted({str(d) for d in dagen_in if str(d) in DAGNAMEN}))
    if not dagen:
        fouten["dagen"] = "Kies minstens één dag."

    van, tot = _tijd(tekst["van"]), _tijd(tekst["tot"])
    if van is None:
        fouten["van"] = "Vul een begintijd in (uu:mm)."
    if tot is None:
        fouten["tot"] = "Vul een eindtijd in (uu:mm)."
    elif van is not None and van == tot:
        fouten["tot"] = "Eindtijd moet anders zijn dan de begintijd."

    if fouten:
        raise Ongeldig(fouten)
    return {"naam": naam, "soort": soort, "kenteken": kenteken, "landcode": land, "dagen": dagen,
            "van": van, "tot": tot, "opmerking": tekst["opmerking"][:200] or None}


def _niet_dubbel(conn, kenteken: str, toegang_id: int | None) -> None:
    with conn.cursor() as cur:
        cur.execute("SELECT naam FROM toegang WHERE kenteken = %s AND toegang_id <> %s LIMIT 1",
                    (kenteken, toegang_id or 0))
        rij = cur.fetchone()
    if rij:
        raise Ongeldig({"kenteken": f"Dit kenteken staat al op de lijst bij {rij['naam']}. Pas die aan met Wijzig."})


def voeg_toe(conn, t: dict) -> int:
    zorg_voor_tabel(conn)
    _niet_dubbel(conn, t["kenteken"], None)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO toegang (naam, soort, kenteken, landcode, dagen, van, tot, opmerking) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (t["naam"], t["soort"], t["kenteken"], t["landcode"], t["dagen"], t["van"], t["tot"], t["opmerking"]),
        )
        return cur.lastrowid


def wijzig(conn, toegang_id: int, t: dict) -> bool:
    zorg_voor_tabel(conn)
    _niet_dubbel(conn, t["kenteken"], toegang_id)
    with conn.cursor() as cur:
        n = cur.execute(
            "UPDATE toegang SET naam=%s, soort=%s, kenteken=%s, landcode=%s, dagen=%s, van=%s, tot=%s, opmerking=%s "
            "WHERE toegang_id=%s",
            (t["naam"], t["soort"], t["kenteken"], t["landcode"], t["dagen"], t["van"], t["tot"], t["opmerking"],
             toegang_id),
        )
        if n == 0:
            cur.execute("SELECT 1 FROM toegang WHERE toegang_id=%s", (toegang_id,))
            return cur.fetchone() is not None
        return True


def verwijder(conn, toegang_id: int) -> bool:
    zorg_voor_tabel(conn)
    with conn.cursor() as cur:
        return cur.execute("DELETE FROM toegang WHERE toegang_id = %s", (toegang_id,)) > 0
