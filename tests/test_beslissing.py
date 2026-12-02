"""Testgevallen uit het stappenplan (user story 185640)."""
from datetime import date, timedelta

from kenteken.beslissing import Reservering, Resultaat, beslis
from kenteken.landcode import kandidaten

VANDAAG = date(2026, 7, 12)
DREMPEL = 0.80


def res(id_, kenteken, land, aankomst_offset, vertrek_offset):
    return Reservering(id_, f"gast {id_}", kenteken, land,
                       VANDAAG + timedelta(days=aankomst_offset), VANDAAG + timedelta(days=vertrek_offset))


DUITS = res(1, "MAB1234", "D", -2, 5)


def besluit(ocr_tekst, reserveringen, band=None, betrouwbaarheid=0.95, vandaag=VANDAAG):
    return beslis(kandidaten(ocr_tekst, band), reserveringen, betrouwbaarheid, vandaag, DREMPEL)


def test_1_geldige_reservering_opent():
    b = besluit("M AB 1234", [DUITS])
    assert b.resultaat is Resultaat.OPEN and b.reservering == DUITS


def test_2_opnieuw_binnenrijden_tijdens_verblijf():
    assert besluit("M AB 1234", [DUITS], vandaag=VANDAAG + timedelta(days=3)).resultaat is Resultaat.OPEN


def test_vertrekdag_zelf_nog_open():
    assert besluit("M AB 1234", [DUITS], vandaag=DUITS.vertrek).resultaat is Resultaat.OPEN


def test_3_aankomst_morgen_intercom():
    b = besluit("M AB 1234", [res(2, "MAB1234", "D", 1, 8)])
    assert b.resultaat is Resultaat.INTERCOM and b.reden == "buiten reserveringsperiode"


def test_4_na_vertrekdatum_intercom():
    assert besluit("M AB 1234", [DUITS], vandaag=DUITS.vertrek + timedelta(days=1)).resultaat is Resultaat.INTERCOM


def test_6_geen_reservering_intercom():
    assert besluit("1-ABC-123", [DUITS]).resultaat is Resultaat.INTERCOM


def test_7_onleesbaar_intercom():
    assert besluit("", [DUITS]).resultaat is Resultaat.INTERCOM


def test_lage_betrouwbaarheid_intercom():
    assert besluit("M AB 1234", [DUITS], betrouwbaarheid=0.5).resultaat is Resultaat.INTERCOM


def test_8_zelfde_kenteken_ander_land_intercom():
    belgisch = res(3, "ABC123", "B", -1, 3)
    # Strook zegt D, reservering is Belgisch
    assert besluit("ABC 123", [belgisch], band="D").resultaat is Resultaat.INTERCOM


def test_9_ingetypt_met_streepjes_komt_overeen():
    b = besluit("MAB1234", [res(4, "MAB1234", "D", 0, 2)])
    assert b.resultaat is Resultaat.OPEN


def test_meerdere_mogelijke_reserveringen_intercom():
    # OCR-tekst past op twee verschillende geldige reserveringen: niet gokken
    a = res(5, "MAB1234", "D", -1, 3)
    b = res(6, "MABI234", "D", -1, 3)
    assert besluit("MAB1234", [a, b]).resultaat is Resultaat.INTERCOM


def test_database_zonder_landcode_matcht_op_kenteken():
    # De bestaande database 'groeneweide' slaat geen landcode op.
    zonder_land = Reservering(7, "gast 7", "AB123CD", None, VANDAAG, VANDAAG + timedelta(days=2))
    assert besluit("AB-123-CD", [zonder_land]).resultaat is Resultaat.OPEN


def test_wenskenteken_opent_bij_exacte_match():
    gast = Reservering(8, "gast 8", "FIREGUY", None, VANDAAG, VANDAAG + timedelta(days=2))
    assert besluit("FIREGUY", [gast]).resultaat is Resultaat.OPEN


def test_wenskenteken_opent_niet_zonder_reservering():
    assert besluit("FIREGUY", [DUITS]).resultaat is Resultaat.INTERCOM
