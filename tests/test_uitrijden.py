"""Uitrit: alleen open met reservering, vertrek van gasten wordt herkend."""
from datetime import date, datetime, timedelta

from kenteken.beslissing import Reservering, Resultaat, beslis_uitrit
from kenteken.landcode import kandidaten
from kenteken.reserveringen import _uitrij_status

VANDAAG = date(2026, 7, 12)
DREMPEL = 0.80


def res(id_, kenteken, aankomst_offset, vertrek_offset):
    return Reservering(id_, f"gast {id_}", kenteken, None,
                       VANDAAG + timedelta(days=aankomst_offset), VANDAAG + timedelta(days=vertrek_offset))


def uit(ocr_tekst, reserveringen, betrouwbaarheid=0.95):
    return beslis_uitrit(kandidaten(ocr_tekst), reserveringen, betrouwbaarheid, VANDAAG, DREMPEL)


def test_vertrekdag():
    r = res(1, "AB123C", -3, 0)
    b = uit("AB-123-C", [r])
    assert b.resultaat is Resultaat.OPEN and b.reservering == r and b.reden == "vertrekdag"


def test_even_weg_tijdens_verblijf():
    b = uit("AB-123-C", [res(1, "AB123C", -1, 3)])
    assert b.resultaat is Resultaat.OPEN and b.reden == "even weg, komt terug"


def test_na_vertrekdatum_nog_steeds_gast():
    r = res(1, "AB123C", -5, -1)
    b = uit("AB-123-C", [r])
    assert b.reservering == r and b.reden == "na de vertrekdatum"


def test_onbekende_auto_intercom():
    b = uit("ZZ-999-Z", [res(1, "AB123C", -1, 3)])
    assert b.resultaat is Resultaat.INTERCOM and b.reservering is None


def test_twijfel_intercom():
    b = uit("AB-123-C", [res(1, "AB123C", -1, 3)], betrouwbaarheid=0.3)
    assert b.resultaat is Resultaat.INTERCOM and b.reservering is None


def test_geen_kenteken_intercom():
    assert uit("", []).resultaat is Resultaat.INTERCOM


def _rij(vertrek, laatst_in=None, laatst_uit=None):
    return {"vertrek": vertrek, "laatst_in": laatst_in, "laatst_uit": laatst_uit}


def test_uitrij_status():
    ochtend = datetime(2026, 7, 12, 9, 0)
    middag = datetime(2026, 7, 12, 11, 0)
    assert _uitrij_status(_rij(VANDAAG), VANDAAG)[0] == "niet_gekomen"
    assert _uitrij_status(_rij(VANDAAG, ochtend), VANDAAG)[0] == "op_terrein"
    assert _uitrij_status(_rij(VANDAAG, ochtend, middag), VANDAAG)[0] == "vertrokken"
    assert _uitrij_status(_rij(VANDAAG + timedelta(days=2), ochtend, middag), VANDAAG)[0] == "even_weg"
    assert _uitrij_status(_rij(VANDAAG, middag, ochtend), VANDAAG)[0] == "op_terrein"
    assert _uitrij_status(_rij(VANDAAG, ochtend - timedelta(days=1), ochtend - timedelta(hours=20)), VANDAAG)[0] == "weg"
