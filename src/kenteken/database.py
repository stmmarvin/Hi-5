"""Toegang tot de bestaande database 'groeneweide'.

Tabellen (bestaand, niet door deze code aangemaakt):
    bezoekers  (bezoeker_id PK, naam, kenteken NULL, ...)
    verblijven (verblijven_id PK, bezoeker_id UNIQUE, aankomstdatum, vertrekdatum)
    camerareg  (camerareg_id PK, kenteken NULL, tijdstip, gebeurtenis 'A'=aankomst/'B'=vertrek)

Kentekens worden vergeleken in genormaliseerde vorm (hoofdletters, zonder
spaties/streepjes), zodat '1-abc-123' en '1ABC123' overeenkomen.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime

import pymysql
import pymysql.cursors

from kenteken import config
from kenteken.beslissing import Besluit, Reservering, Resultaat
from kenteken.landcode import Kandidaat, is_geldig_voor_invoer, normaliseer

# Kenteken uit de database in dezelfde vorm als normaliseer() in Python.
_KENTEKEN_NORM = "REGEXP_REPLACE(UPPER(b.kenteken), '[^A-Z0-9]', '')"

_SELECT_VERBLIJF = (
    f"SELECT b.bezoeker_id, b.naam, {_KENTEKEN_NORM} AS kenteken, "
    "v.aankomstdatum, v.vertrekdatum "
    "FROM bezoekers b JOIN verblijven v ON v.bezoeker_id = b.bezoeker_id"
)


@contextmanager
def verbinding():
    conn = pymysql.connect(
        host=config.DB_HOST,
        port=config.DB_PORT,
        user=config.DB_USER,
        password=config.DB_PASSWORD,
        database=config.DB_NAME,
        charset="utf8mb4",
        autocommit=False,
        cursorclass=pymysql.cursors.DictCursor,
    )
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _naar_reservering(rij: dict) -> Reservering:
    return Reservering(
        id=rij["bezoeker_id"], naam=rij["naam"], kenteken=rij["kenteken"],
        landcode=None,  # de database slaat (nog) geen landcode op
        aankomst=rij["aankomstdatum"], vertrek=rij["vertrekdatum"],
    )


# --- Slagboom -----------------------------------------------------------------

def zoek_reserveringen(conn, kandidaten: list[Kandidaat]) -> list[Reservering]:
    kentekens = sorted({k.kenteken for k in kandidaten[: config.MAX_KANDIDATEN]})
    if not kentekens:
        return []
    plekken = ", ".join(["%s"] * len(kentekens))
    with conn.cursor() as cur:
        cur.execute(f"{_SELECT_VERBLIJF} WHERE {_KENTEKEN_NORM} IN ({plekken})", kentekens)
        return [_naar_reservering(r) for r in cur.fetchall()]


def log_camerareg(conn, besluit: Besluit, tijdstip: datetime) -> int | None:
    """Aankomst ('A') opslaan in camerareg als de slagboom opengaat.

    Bij intercom is er (nog) geen aankomst: dan wordt niets opgeslagen, dus
    ook geen kenteken van onbekende auto's (AVG).
    """
    if besluit.resultaat is not Resultaat.OPEN or besluit.reservering is None:
        return None
    kenteken = besluit.reservering.kenteken
    with conn.cursor() as cur:
        # camerareg_id heeft geen AUTO_INCREMENT: volgend nummer zelf bepalen.
        cur.execute("SELECT COALESCE(MAX(camerareg_id), 0) + 1 AS id FROM camerareg FOR UPDATE")
        nieuw_id = cur.fetchone()["id"]
        cur.execute(
            "INSERT INTO camerareg (camerareg_id, kenteken, tijdstip, gebeurtenis) VALUES (%s, %s, %s, %s)",
            (nieuw_id, kenteken, tijdstip.replace(microsecond=0), config.GEBEURTENIS_AANKOMST),
        )
    return nieuw_id


# --- Receptie -----------------------------------------------------------------

def lijst_verblijven(conn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(f"{_SELECT_VERBLIJF} ORDER BY v.aankomstdatum, b.bezoeker_id")
        return cur.fetchall()


def wijzig_kenteken(conn, bezoeker_id: int, kenteken: str, landcode: str, vandaag: date) -> None:
    """Alleen via de receptie: gast heeft een verkeerd kenteken opgegeven.

    De landcode wordt gebruikt om het formaat te controleren.
    """
    k, land = normaliseer(kenteken), landcode.strip().upper()
    if not is_geldig_voor_invoer(k, land):
        raise ValueError(f"'{kenteken}' is geen geldig kenteken voor land '{land}'.")

    with conn.cursor() as cur:
        cur.execute(f"{_SELECT_VERBLIJF} WHERE b.bezoeker_id = %s FOR UPDATE", (bezoeker_id,))
        verblijf = cur.fetchone()
        if verblijf is None:
            raise ValueError(f"Bezoeker {bezoeker_id} heeft geen verblijf.")
        if verblijf["vertrekdatum"] < vandaag:
            raise ValueError("Verblijf is voorbij; kenteken kan niet meer gewijzigd worden.")

        # 1 kenteken mag niet bij twee verblijven in dezelfde periode horen.
        cur.execute(
            f"{_SELECT_VERBLIJF} WHERE {_KENTEKEN_NORM} = %s AND b.bezoeker_id <> %s "
            "AND v.aankomstdatum <= %s AND v.vertrekdatum >= %s",
            (k, bezoeker_id, verblijf["vertrekdatum"], verblijf["aankomstdatum"]),
        )
        dubbel = cur.fetchone()
        if dubbel:
            raise ValueError(
                f"Kenteken {k} hoort al bij bezoeker {dubbel['bezoeker_id']} in dezelfde periode."
            )

        cur.execute("UPDATE bezoekers SET kenteken = %s WHERE bezoeker_id = %s", (k, bezoeker_id))


# --- Overzichtsportaal (alleen lezen) -----------------------------------------

_CAMERAREG_NORM = "REGEXP_REPLACE(UPPER(c.kenteken), '[^A-Z0-9]', '')"


def overzicht(conn, dag: date) -> dict:
    """Gegevens voor het portaal voor één dag. Leest alleen, schrijft niets.

    aanwezig: verblijf loopt op `dag` en de auto is tijdens het verblijf
              minstens één keer binnengekomen (camerareg 'A').
    verwacht: verblijf loopt op `dag`, maar de auto is nog niet binnengekomen.
    passages: alle camerareg-regels van `dag`, met de naam van de gast.
    Er is geen uitgangscamera: of iemand het terrein weer verlaten heeft is onbekend.
    """
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT b.bezoeker_id, b.naam, {_KENTEKEN_NORM} AS kenteken, "
            "v.aankomstdatum, v.vertrekdatum, "
            "MIN(c.tijdstip) AS eerste_aankomst, MAX(c.tijdstip) AS laatste_passage, "
            "COUNT(c.camerareg_id) AS passages "
            "FROM bezoekers b JOIN verblijven v ON v.bezoeker_id = b.bezoeker_id "
            "LEFT JOIN camerareg c ON c.gebeurtenis = 'A' AND c.kenteken IS NOT NULL "
            f"  AND {_CAMERAREG_NORM} = {_KENTEKEN_NORM} "
            "  AND c.tijdstip >= v.aankomstdatum AND c.tijdstip < %s + INTERVAL 1 DAY "
            "WHERE v.aankomstdatum <= %s AND v.vertrekdatum >= %s AND b.kenteken IS NOT NULL "
            "GROUP BY b.bezoeker_id, b.naam, b.kenteken, v.aankomstdatum, v.vertrekdatum "
            "ORDER BY b.naam",
            (dag, dag, dag),
        )
        verblijven = cur.fetchall()
        cur.execute(
            "SELECT c.tijdstip, c.kenteken, c.gebeurtenis, b.naam, b.bezoeker_id "
            "FROM camerareg c "
            "LEFT JOIN (bezoekers b JOIN verblijven v ON v.bezoeker_id = b.bezoeker_id) "
            f"  ON {_KENTEKEN_NORM} = {_CAMERAREG_NORM} "
            "  AND DATE(c.tijdstip) BETWEEN v.aankomstdatum AND v.vertrekdatum "
            "WHERE c.tijdstip >= %s AND c.tijdstip < %s + INTERVAL 1 DAY "
            "ORDER BY c.tijdstip DESC",
            (dag, dag),
        )
        passages = cur.fetchall()
    return {
        "aanwezig": [v for v in verblijven if v["passages"]],
        "verwacht": [v for v in verblijven if not v["passages"]],
        "passages": passages,
    }


# --- AVG ----------------------------------------------------------------------

def verwijder_verlopen_kentekens(conn, vandaag: date) -> int:
    """Wist het kenteken van bezoekers van wie de vertrekdatum voorbij is,
    en uit hun camerareg-regels tijdens dat verblijf.

    Naam en verblijf blijven staan (die vallen buiten deze user story).
    """
    with conn.cursor() as cur:
        # Eerst camerareg, want daarvoor is het kenteken van de bezoeker nog nodig.
        cur.execute(
            "UPDATE camerareg c "
            f"JOIN bezoekers b ON REGEXP_REPLACE(UPPER(c.kenteken), '[^A-Z0-9]', '') = {_KENTEKEN_NORM} "
            "JOIN verblijven v ON v.bezoeker_id = b.bezoeker_id "
            "SET c.kenteken = NULL "
            "WHERE v.vertrekdatum < %s AND c.tijdstip < v.vertrekdatum + INTERVAL 1 DAY",
            (vandaag,),
        )
        cur.execute(
            "UPDATE bezoekers b JOIN verblijven v ON v.bezoeker_id = b.bezoeker_id "
            "SET b.kenteken = NULL WHERE v.vertrekdatum < %s AND b.kenteken IS NOT NULL",
            (vandaag,),
        )
        return cur.rowcount
