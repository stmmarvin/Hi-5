"""Intercom: de gast belt, de receptie kiest open of dicht."""
import pytest

from kenteken.intercom import GEEN_ANTWOORD_S, MAX_WACHTEND, Intercom, TeVeelOproepen

def test_receptie_opent_slagboom():
    ic = Intercom()
    oproep = ic.bel(nu=100)
    assert oproep["status"] == "wacht"
    assert ic.beantwoord(oproep["id"], "open", nu=110)["status"] == "open"
    assert ic.status(oproep["id"], nu=111)["status"] == "open"

def test_receptie_laat_niet_binnen():
    ic = Intercom()
    oproep = ic.bel(nu=100)
    assert ic.beantwoord(oproep["id"], "dicht", nu=110)["status"] == "dicht"

def test_antwoord_kan_niet_meer_veranderen():
    ic = Intercom()
    oproep = ic.bel(nu=100)
    ic.beantwoord(oproep["id"], "dicht", nu=110)
    assert ic.beantwoord(oproep["id"], "open", nu=111)["status"] == "dicht"


def test_niemand_neemt_op():
    ic = Intercom()
    oproep = ic.bel(nu=100)
    assert ic.status(oproep["id"], nu=100 + GEEN_ANTWOORD_S + 1)["status"] == "geen_antwoord"


def test_onbekende_actie_en_oproep():
    ic = Intercom()
    oproep = ic.bel(nu=100)
    with pytest.raises(ValueError):
        ic.beantwoord(oproep["id"], "misschien", nu=101)
    assert ic.beantwoord("bestaat-niet", "open", nu=101) is None
    assert ic.status("bestaat-niet", nu=101) is None

def test_niet_eindeloos_bellen():
    ic = Intercom()
    for _ in range(MAX_WACHTEND):
        ic.bel(nu=100)
    with pytest.raises(TeVeelOproepen):
        ic.bel(nu=101)

def test_overzicht_nieuwste_eerst():
    ic = Intercom()
    eerste = ic.bel(nu=100)
    tweede = ic.bel(nu=200)
    assert[o["id"] for o in ic.overzicht(nu=201)] == [tweede["id"], eerste["id"]]
                         
                         