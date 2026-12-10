"""Reserveringen van de website in de database 'groeneweide'.

Een reservering via de website komt in dezelfde tabellen waar de camera bij de
slagboom in kijkt, dus de slagboom gaat daarna vanzelf open voor dit kenteken:
    bezoekers  naam, kenteken, telefoon_nummer, email_bezoeker
    verblijven aankomstdatum, vertrekdatum
De tabellen worden niet aangepast. Verblijftype, personen en prijs hebben geen
kolom: die staan alleen op de bevestiging en worden niet opgeslagen.
Het boekingsnummer is 'GW-' + bezoeker_id, dus dat hoeft ook nergens in.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from kenteken.landcode import is_geldig_voor_invoer, normaliseer


@dataclass(frozen=True)
class Verblijftype:
    id: str
    naam: str
    aantal: int
    prijs: Decimal
    max_personen: int


VERBLIJFTYPES = {
    v.id: v for v in (
        Verblijftype("tent", "Tent- of caravanplaats", 40, Decimal("24"), 6),
        Verblijftype("camper", "Camperplaats", 12, Decimal("30"), 4),
        Verblijftype("safari", "Safaritent", 8, Decimal("79"), 5),
    )
}
TOTAAL_PLEKKEN = sum(v.aantal for v in VERBLIJFTYPES.values())
PRIJS_PER_PERSOON = Decimal("4.50")
TOERISTENBELASTING = Decimal("1.25")
MAX_NACHTEN = 28
MAX_PERSONEN = 6
ALLEEN_IN_SEIZOEN = False
SEIZOEN_MAANDEN = range(4, 11)
SEIZOEN_TEKST = "1 april t/m 31 oktober"

LANDCODES = ["NL", "B", "D", "F", "L", "A", "CH", "DK", "GB", "PL", "CZ", "E", "I"]


class Ongeldig(ValueError):
    """Invoer klopt niet. `velden` = {veldnaam: foutmelding} voor het formulier."""

    def __init__(self, velden: dict[str, str]):
        super().__init__("; ".join(velden.values()))
        self.velden = velden


class Vol(ValueError):
    """Geen plek meer vrij, of het kenteken heeft al een verblijf in die periode."""


def boekingsnummer(bezoeker_id: int) -> str:
    return f"GW-{bezoeker_id:05d}"


def in_seizoen(d: date) -> bool:
    return not ALLEEN_IN_SEIZOEN or d.month in SEIZOEN_MAANDEN


def bereken_prijs(type_id: str, aankomst: date, vertrek: date, personen: int) -> Decimal:
    v = VERBLIJFTYPES[type_id]
    nachten = (vertrek - aankomst).days
    totaal = (v.prijs + (PRIJS_PER_PERSOON + TOERISTENBELASTING) * personen) * nachten
    return totaal.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _datum(waarde) -> date | None:
    try:
        return date.fromisoformat(str(waarde))
    except ValueError:
        return None


def controleer_periode(aankomst: date | None, vertrek: date | None, vandaag: date) -> dict[str, str]:
    fouten: dict[str, str] = {}
    if aankomst is None:
        fouten["aankomst"] = "Kies een aankomstdatum."
    elif aankomst < vandaag:
        fouten["aankomst"] = "De aankomstdatum kan niet in het verleden liggen."
    elif not in_seizoen(aankomst):
        fouten["aankomst"] = f"De camping is open van {SEIZOEN_TEKST}."
    if vertrek is None:
        fouten["vertrek"] = "Kies een vertrekdatum."
    elif aankomst is not None:
        laatste_nacht = vertrek - timedelta(days=1)
        if vertrek <= aankomst:
            fouten["vertrek"] = "Vertrek moet na de aankomst liggen."
        elif (vertrek - aankomst).days > MAX_NACHTEN:
            fouten["vertrek"] = f"Maximaal {MAX_NACHTEN} nachten per reservering."
        elif ALLEEN_IN_SEIZOEN and "aankomst" not in fouten and (
                not in_seizoen(laatste_nacht) or laatste_nacht.year != aankomst.year):
            fouten["vertrek"] = f"Je verblijf moet binnen het seizoen vallen ({SEIZOEN_TEKST})."
    return fouten


def _alleen_letters(tekst: str) -> bool:
    return all(c.isalpha() or c in " '.-" for c in tekst)


@dataclass(frozen=True)
class NieuweReservering:
    verblijf: str
    aankomst: date
    vertrek: date
    personen: int
    naam: str
    email: str
    telefoon: str
    kenteken: str
    landcode: str
    opmerking: str


def controleer(invoer: dict, vandaag: date) -> NieuweReservering:
    """Controleert het formulier van reserveren.html. Gooit Ongeldig bij fouten."""
    tekst = {k: str(invoer.get(k) or "").strip() for k in
             ("verblijf", "naam", "email", "telefoon", "kenteken", "landcode", "opmerking")}
    fouten: dict[str, str] = {}

    v = VERBLIJFTYPES.get(tekst["verblijf"])
    if v is None:
        fouten["verblijf"] = "Kies een type verblijf."

    try:
        personen = int(invoer.get("personen"))
    except (TypeError, ValueError):
        personen = 0
    if personen < 1:
        fouten["personen"] = "Vul minimaal 1 persoon in."
    elif v and personen > v.max_personen:
        fouten["personen"] = f"Een {v.naam.lower()} is voor maximaal {v.max_personen} personen."
    elif personen > MAX_PERSONEN:
        fouten["personen"] = f"Maximaal {MAX_PERSONEN} personen per reservering."

    aankomst, vertrek = _datum(invoer.get("aankomst")), _datum(invoer.get("vertrek"))
    fouten.update(controleer_periode(aankomst, vertrek, vandaag))

    naam = re.sub(r"\s+", " ", tekst["naam"])
    if not naam:
        fouten["naam"] = "Vul je naam in."
    elif len(naam) < 2:
        fouten["naam"] = "Naam is te kort."
    elif len(naam) > 100:
        fouten["naam"] = "Naam is te lang."
    elif not _alleen_letters(naam):
        fouten["naam"] = "Gebruik alleen letters in je naam."

    email = tekst["email"]
    if not email:
        fouten["email"] = "Vul je e-mailadres in."
    elif len(email) > 255 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]{2,}", email):
        fouten["email"] = "Vul een geldig e-mailadres in, bijv. naam@voorbeeld.nl."

    telefoon = re.sub(r"[\s()-]", "", tekst["telefoon"])
    if not telefoon:
        fouten["telefoon"] = "Vul je telefoonnummer in."
    elif not (re.fullmatch(r"(\+31|0031|0)[1-9][0-9]{8}", telefoon)
              or re.fullmatch(r"\+[1-9][0-9]{7,14}", telefoon)):
        fouten["telefoon"] = "Vul een geldig telefoonnummer in, bijv. 06 12345678."

    landcode = tekst["landcode"].upper() or "NL"
    kenteken = normaliseer(tekst["kenteken"])
    if not kenteken:
        fouten["kenteken"] = "Vul het kenteken van je auto in."
    elif landcode not in LANDCODES:
        fouten["kenteken"] = "Kies het land van je kenteken."
    elif len(kenteken) > 15 or not is_geldig_voor_invoer(kenteken, landcode):
        fouten["kenteken"] = f"Dit is geen geldig kenteken voor land {landcode}."

    opmerking = tekst["opmerking"]
    if len(opmerking) > 500:
        fouten["opmerking"] = "Maximaal 500 tekens."

    if fouten:
        raise Ongeldig(fouten)
    return NieuweReservering(v.id, aankomst, vertrek, personen, naam, email, telefoon,
                             kenteken, landcode, opmerking)


def telefoon_naar_db(telefoon: str) -> int | None:
    """bezoekers.telefoon_nummer is een INT: '06 12345678' -> 612345678.

    De 0 vooraan valt weg (zo werkt een INT). Past het nummer niet (lange
    buitenlandse nummers), dan blijft het leeg.
    """
    cijfers = re.sub(r"\D", "", telefoon)
    if telefoon.startswith("+31"):
        cijfers = cijfers[2:]
    elif cijfers.startswith("0031"):
        cijfers = cijfers[4:]
    if cijfers and int(cijfers) <= 2_147_483_647:
        return int(cijfers)
    return None


def telefoon_uit_db(waarde: int | None) -> str:
    """612345678 -> '0612345678' (Nederlands nummer zonder de 0 vooraan)."""
    if waarde is None:
        return ""
    tekst = str(waarde)
    return "0" + tekst if len(tekst) == 9 else tekst


_KENTEKEN_NORM = "REGEXP_REPLACE(UPPER(b.kenteken), '[^A-Z0-9]', '')"
_CAMERAREG_NORM = "REGEXP_REPLACE(UPPER(c.kenteken), '[^A-Z0-9]', '')"


def _laatste(gebeurtenis: str, tot: str = "v.vertrekdatum + INTERVAL 1 DAY") -> str:
    return (
        "(SELECT MAX(x.tijdstip) FROM camerareg x "
        f"WHERE x.gebeurtenis = '{gebeurtenis}' AND x.kenteken IS NOT NULL "
        f"AND REGEXP_REPLACE(UPPER(x.kenteken), '[^A-Z0-9]', '') = {_KENTEKEN_NORM} "
        f"AND x.tijdstip >= v.aankomstdatum AND x.tijdstip < {tot})"
    )


_LAATST_UIT = _laatste("B")


def bezette_plekken(conn, aankomst: date, vertrek: date) -> int:
    """Aantal verblijven dat overlapt met de nachten [aankomst, vertrek).

    Op de vertrekdag is de plek weer vrij voor de volgende gast (vertrek vóór 11:00).
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) AS bezet FROM verblijven WHERE aankomstdatum < %s AND vertrekdatum > %s",
            (vertrek, aankomst),
        )
        return int(cur.fetchone()["bezet"])


def beschikbaarheid(conn, aankomst: date, vertrek: date) -> dict:
    bezet = bezette_plekken(conn, aankomst, vertrek)
    return {"totaal": TOTAAL_PLEKKEN, "bezet": bezet, "vrij": max(0, TOTAAL_PLEKKEN - bezet)}


def voeg_toe(conn, r: NieuweReservering) -> dict:
    """Slaat de reservering op in bezoekers + verblijven. Gooit Vol als het niet kan.

    Een slot (GET_LOCK) zorgt dat twee gasten niet tegelijk de laatste plek boeken.
    """
    with conn.cursor() as cur:
        cur.execute("SELECT GET_LOCK('groeneweide_reserveren', 10) AS ok")
        if not cur.fetchone()["ok"]:
            raise RuntimeError("Het reserveringssysteem is even bezet. Probeer het opnieuw.")
        try:
            if bezette_plekken(conn, r.aankomst, r.vertrek) >= TOTAAL_PLEKKEN:
                raise Vol("Er is geen plek meer vrij in de gekozen periode.")

            cur.execute(
                "SELECT 1 FROM bezoekers b JOIN verblijven v ON v.bezoeker_id = b.bezoeker_id "
                f"WHERE {_KENTEKEN_NORM} = %s AND v.aankomstdatum <= %s AND v.vertrekdatum >= %s",
                (r.kenteken, r.vertrek, r.aankomst),
            )
            if cur.fetchone():
                raise Vol("Voor dit kenteken is er al een reservering in (een deel van) deze periode.")

            cur.execute("SELECT COALESCE(MAX(bezoeker_id), 0) + 1 AS id FROM bezoekers FOR UPDATE")
            bezoeker_id = cur.fetchone()["id"]
            cur.execute("SELECT COALESCE(MAX(verblijven_id), 0) + 1 AS id FROM verblijven FOR UPDATE")
            verblijf_id = cur.fetchone()["id"]

            cur.execute(
                "INSERT INTO bezoekers (bezoeker_id, naam, kenteken, telefoon_nummer, email_bezoeker) "
                "VALUES (%s, %s, %s, %s, %s)",
                (bezoeker_id, r.naam, r.kenteken, telefoon_naar_db(r.telefoon), r.email),
            )
            cur.execute(
                "INSERT INTO verblijven (verblijven_id, bezoeker_id, aankomstdatum, vertrekdatum) "
                "VALUES (%s, %s, %s, %s)",
                (verblijf_id, bezoeker_id, r.aankomst, r.vertrek),
            )
            conn.commit()
        finally:
            cur.execute("SELECT RELEASE_LOCK('groeneweide_reserveren')")

    return {
        "nummer": boekingsnummer(bezoeker_id), "naam": r.naam, "email": r.email,
        "telefoon": r.telefoon, "kenteken": r.kenteken, "landcode": r.landcode,
        "verblijf": r.verblijf, "aankomst": r.aankomst.isoformat(), "vertrek": r.vertrek.isoformat(),
        "personen": r.personen, "opmerking": r.opmerking,
        "totaal": float(bereken_prijs(r.verblijf, r.aankomst, r.vertrek, r.personen)),
    }


def alle_reserveringen(conn) -> list[dict]:
    """Alle verblijven voor het beheer, met wat de camera bij de slagboom zag.

    Ook verblijven van de receptie of testgast staan erin.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT b.bezoeker_id, b.naam, b.kenteken, b.email_bezoeker AS email, b.telefoon_nummer, "
            "v.aankomstdatum AS aankomst, v.vertrekdatum AS vertrek, "
            "MIN(c.tijdstip) AS eerste_aankomst, MAX(c.tijdstip) AS laatste_passage, "
            "COUNT(c.camerareg_id) AS passages, "
            f"{_LAATST_UIT} AS laatst_uit "
            "FROM bezoekers b JOIN verblijven v ON v.bezoeker_id = b.bezoeker_id "
            "LEFT JOIN camerareg c ON c.gebeurtenis = 'A' AND c.kenteken IS NOT NULL "
            f"  AND {_CAMERAREG_NORM} = {_KENTEKEN_NORM} "
            "  AND c.tijdstip >= v.aankomstdatum AND c.tijdstip < v.vertrekdatum + INTERVAL 1 DAY "
            "GROUP BY b.bezoeker_id, b.naam, b.kenteken, b.email_bezoeker, b.telefoon_nummer, "
            "v.aankomstdatum, v.vertrekdatum "
            "ORDER BY v.aankomstdatum, b.bezoeker_id"
        )
        rijen = cur.fetchall()
    uit = []
    for r in rijen:
        r = _naar_json(r)
        r["nummer"] = boekingsnummer(r["bezoeker_id"])
        r["telefoon"] = telefoon_uit_db(r.pop("telefoon_nummer"))
        uit.append(r)
    return uit


def passages(conn, dag: date) -> list[dict]:
    """Alle passages bij de slagboom (camerareg) op één dag, met de naam van de gast."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT c.camerareg_id, c.tijdstip, c.kenteken, c.gebeurtenis, b.naam, b.bezoeker_id "
            "FROM camerareg c "
            "LEFT JOIN (bezoekers b JOIN verblijven v ON v.bezoeker_id = b.bezoeker_id) "
            f"  ON {_KENTEKEN_NORM} = {_CAMERAREG_NORM} "
            "  AND DATE(c.tijdstip) BETWEEN v.aankomstdatum AND v.vertrekdatum "
            "WHERE c.tijdstip >= %s AND c.tijdstip < %s + INTERVAL 1 DAY "
            "ORDER BY c.tijdstip DESC, c.camerareg_id DESC",
            (dag, dag),
        )
        return [_naar_json(r) for r in cur.fetchall()]


def _naar_json(rij: dict) -> dict:
    uit = {}
    for k, w in rij.items():
        if isinstance(w, datetime):
            w = w.isoformat(timespec="seconds")
        elif isinstance(w, date):
            w = w.isoformat()
        elif isinstance(w, Decimal):
            w = float(w)
        uit[k] = w
    return uit


def _uitrij_status(r: dict, dag: date) -> tuple[str, str]:
    """(code, tekst) voor één verblijf, gezien vanaf het einde van `dag`."""
    binnen, uit = r["laatst_in"], r["laatst_uit"]
    if binnen is None and uit is None:
        return "niet_gekomen", "Niet binnengekomen"
    if binnen is not None and (uit is None or binnen > uit):
        return "op_terrein", "Nog op het terrein"
    if uit.date() == dag:
        return ("vertrokken", "Vertrokken") if r["vertrek"] == dag else ("even_weg", "Even weg")
    return "weg", "Al eerder weg"


def uitrijoverzicht(conn, dag: date) -> dict:
    """Wie rijdt er uit? Voor het beheer, op basis van camerareg A (in) en B (uit).

    vertrek:    verblijven met vertrekdatum `dag`, met hun status.
    uitgereden: alle uitritten ('B') op `dag`, nieuwste eerst.
    te_laat:    vertrekdatum is voorbij, maar de auto is nog niet uitgereden.
    op_terrein: gasten van wie de auto binnen is (ook wie te laat is).
    """
    tot = "LEAST(v.vertrekdatum, %s) + INTERVAL 1 DAY"
    with conn.cursor() as cur:
        cur.execute(
            "SELECT b.bezoeker_id, b.naam, b.kenteken, v.aankomstdatum AS aankomst, v.vertrekdatum AS vertrek, "
            f"{_laatste('A', tot)} AS laatst_in, {_laatste('B', tot)} AS laatst_uit "
            "FROM bezoekers b JOIN verblijven v ON v.bezoeker_id = b.bezoeker_id "
            "WHERE b.kenteken IS NOT NULL AND v.aankomstdatum <= %s AND v.vertrekdatum >= %s - INTERVAL 2 DAY "
            "ORDER BY b.naam",
            (dag, dag, dag, dag),
        )
        verblijven = cur.fetchall()
        cur.execute(
            "SELECT c.camerareg_id, c.tijdstip, c.kenteken, b.naam, b.bezoeker_id, "
            "v.aankomstdatum AS aankomst, v.vertrekdatum AS vertrek "
            "FROM camerareg c "
            "LEFT JOIN (bezoekers b JOIN verblijven v ON v.bezoeker_id = b.bezoeker_id) "
            f"  ON {_KENTEKEN_NORM} = {_CAMERAREG_NORM} "
            "  AND DATE(c.tijdstip) BETWEEN v.aankomstdatum AND v.vertrekdatum + INTERVAL 2 DAY "
            "WHERE c.gebeurtenis = 'B' AND c.tijdstip >= %s AND c.tijdstip < %s + INTERVAL 1 DAY "
            "ORDER BY c.tijdstip DESC, c.camerareg_id DESC",
            (dag, dag),
        )
        uitritten = cur.fetchall()

    def regel(r: dict) -> dict:
        code, tekst = _uitrij_status(r, dag)
        uit = _naar_json(r)
        uit.update(nummer=boekingsnummer(r["bezoeker_id"]), status=code, status_tekst=tekst)
        return uit

    vertrek, te_laat, op_terrein = [], [], []
    for r in verblijven:
        rij = regel(r)
        if r["vertrek"] == dag:
            vertrek.append(rij)
        if r["vertrek"] < dag and rij["status"] == "op_terrein":
            te_laat.append(rij)
        if r["aankomst"] <= dag and rij["status"] == "op_terrein":
            op_terrein.append(rij)

    uitgereden = []
    for u in uitritten:
        rij = _naar_json(u)
        if u["bezoeker_id"] is None:
            rij.update(soort="onbekend", nummer="")
        else:
            rij["nummer"] = boekingsnummer(u["bezoeker_id"])
            vertrekdag = u["vertrek"]
            rij["soort"] = ("vertrekdag" if vertrekdag == dag
                            else "te_laat" if vertrekdag < dag else "even_weg")
        uitgereden.append(rij)

    return {"datum": dag.isoformat(), "vertrek": vertrek, "uitgereden": uitgereden,
            "te_laat": te_laat, "op_terrein": op_terrein}
