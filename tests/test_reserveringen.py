from datetime import date
from decimal import Decimal

import pytest

from kenteken import reserveringen
from kenteken.reserveringen import (
    Ongeldig, bereken_prijs, boekingsnummer, controleer, telefoon_naar_db, telefoon_uit_db,
)

VANDAAG = date(2027, 3, 1)


def _invoer(**anders):
    invoer = {
        "verblijf": "tent", "aankomst": "2027-05-01", "vertrek": "2027-05-04", "personen": 2,
        "naam": "Jan de Vries", "email": "jan@example.nl", "telefoon": "06 12345678",
        "kenteken": "ab-123-c", "landcode": "NL", "opmerking": "",
    }
    invoer.update(anders)
    return invoer


def test_geldige_reservering_wordt_genormaliseerd():
    r = controleer(_invoer(naam="  Jan   de Vries "), VANDAAG)
    assert r.kenteken == "AB123C"
    assert r.naam == "Jan de Vries"
    assert r.telefoon == "0612345678"
    assert (r.aankomst, r.vertrek, r.personen) == (date(2027, 5, 1), date(2027, 5, 4), 2)


def test_buitenlands_kenteken_met_land():
    assert controleer(_invoer(kenteken="M-AB 1234", landcode="D"), VANDAAG).kenteken == "MAB1234"
    assert controleer(_invoer(kenteken="1-ABC-123", landcode="B"), VANDAAG).landcode == "B"


@pytest.mark.parametrize("veld, waarde", [
    ("kenteken", "XYZ"),                      # geen NL-formaat
    ("kenteken", ""),
    ("email", "geen-email"),
    ("telefoon", "123"),
    ("naam", "R2-D2"),
    ("verblijf", "kasteel"),
    ("personen", 9),
    ("vertrek", "2027-04-30"),                # voor aankomst
    ("vertrek", "2027-11-02"),                # te lang en buiten seizoen
])
def test_foute_invoer_geeft_fout_bij_het_juiste_veld(veld, waarde):
    with pytest.raises(Ongeldig) as fout:
        controleer(_invoer(**{veld: waarde}), VANDAAG)
    assert veld in fout.value.velden


def test_seizoen_uit_dan_hele_jaar_boeken(monkeypatch):
    monkeypatch.setattr(reserveringen, "ALLEEN_IN_SEIZOEN", False)
    r = controleer(_invoer(aankomst="2026-12-02", vertrek="2026-12-05"), date(2026, 12, 2))
    assert r.aankomst == date(2026, 12, 2)


def test_seizoen_aan_dan_alleen_april_tot_en_met_oktober(monkeypatch):
    monkeypatch.setattr(reserveringen, "ALLEEN_IN_SEIZOEN", True)
    with pytest.raises(Ongeldig) as fout:
        controleer(_invoer(aankomst="2027-02-01", vertrek="2027-02-03"), VANDAAG)
    assert "aankomst" in fout.value.velden
    with pytest.raises(Ongeldig) as fout:
        controleer(_invoer(aankomst="2027-10-30", vertrek="2027-11-03"), VANDAAG)
    assert "seizoen" in fout.value.velden["vertrek"]
    assert controleer(_invoer(), VANDAAG).aankomst == date(2027, 5, 1)


def test_kenteken_past_niet_bij_gekozen_land():
    with pytest.raises(Ongeldig) as fout:
        controleer(_invoer(kenteken="AB-123-C", landcode="F"), VANDAAG)
    assert "F" in fout.value.velden["kenteken"]


def test_aankomst_in_verleden():
    with pytest.raises(Ongeldig) as fout:
        controleer(_invoer(aankomst="2027-05-01", vertrek="2027-05-03"), date(2027, 6, 1))
    assert "aankomst" in fout.value.velden


def test_te_veel_personen_voor_camper():
    with pytest.raises(Ongeldig) as fout:
        controleer(_invoer(verblijf="camper", personen=5), VANDAAG)
    assert "maximaal 4" in fout.value.velden["personen"]


def test_prijs_gelijk_aan_website():
    # 3 nachten tent, 2 personen: 3*24 + 2*3*4.50 + 2*3*1.25 = 72 + 27 + 7.50
    assert bereken_prijs("tent", date(2027, 5, 1), date(2027, 5, 4), 2) == Decimal("106.50")


def test_telefoon_in_int_kolom():
    assert telefoon_naar_db("0612345678") == 612345678
    assert telefoon_naar_db("+31612345678") == 612345678
    assert telefoon_uit_db(612345678) == "0612345678"
    assert telefoon_naar_db("+4915123456789") is None  # past niet in INT
    assert telefoon_uit_db(None) == ""


def test_boekingsnummer():
    assert boekingsnummer(7) == "GW-00007"
