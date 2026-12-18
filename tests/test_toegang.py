"""Vaste toegang (medewerkers): dagen, tijden en de API in Beheer."""
from datetime import datetime, time

import pytest

from kenteken import reserveringen, toegang, website
from kenteken.beslissing import Resultaat, Toegang, beslis_toegang
from kenteken.landcode import kandidaten
from tests.test_website import _json, server  # noqa: F401

DREMPEL = 0.80
HENK = Toegang(1, "Henk", "medewerker", "AB123C", "NL", "12345", time(7, 0), time(18, 0))
NACHT = Toegang(2, "Nachtwaker", "medewerker", "12ABC3", "NL", "5", time(22, 0), time(6, 0))


def moment(dag, uur, minuut=0):
    return datetime(2026, 12, dag, uur, minuut)


def test_werkdag_binnen_tijd():
    assert HENK.geldig_op(moment(7, 7, 0))
    assert HENK.geldig_op(moment(11, 18, 0))


def test_buiten_tijd_of_weekend():
    assert not HENK.geldig_op(moment(7, 6, 59))
    assert not HENK.geldig_op(moment(7, 18, 1))
    assert not HENK.geldig_op(moment(12, 10, 0))


def test_nachtdienst_loopt_door_na_middernacht():
    assert NACHT.geldig_op(moment(11, 23, 0))
    assert NACHT.geldig_op(moment(12, 5, 30))
    assert not NACHT.geldig_op(moment(12, 23, 0))
    assert not NACHT.geldig_op(moment(11, 5, 30))


def test_slagboom_open_voor_medewerker_op_tijd():
    b = beslis_toegang(kandidaten("AB-123-C"), [HENK], 0.95, moment(8, 9), DREMPEL)
    assert b.resultaat is Resultaat.OPEN and b.toegang == HENK and b.naam == "Henk"


def test_intercom_buiten_tijd():
    b = beslis_toegang(kandidaten("AB-123-C"), [HENK], 0.95, moment(12, 9), DREMPEL)
    assert b.resultaat is Resultaat.INTERCOM and "buiten toegangstijden" in b.reden


def test_uitrit_altijd_open_en_onbekend_niet_op_lijst():
    assert beslis_toegang(kandidaten("AB-123-C"), [HENK], 0.95, moment(12, 3), DREMPEL, uitrit=True).resultaat is Resultaat.OPEN
    assert beslis_toegang(kandidaten("XX-999-X"), [HENK], 0.95, moment(8, 9), DREMPEL) is None
    assert beslis_toegang(kandidaten("AB-123-C"), [HENK], 0.50, moment(8, 9), DREMPEL) is None


def test_controleer_formulier():
    t = toegang.controleer({"naam": "Henk", "kenteken": "ab-123-c", "landcode": "NL",
                            "dagen": ["1", "5", "9"], "van": "7:00", "tot": "18:30"})
    assert t["kenteken"] == "AB123C" and t["dagen"] == "15" and t["van"] == time(7, 0)
    with pytest.raises(reserveringen.Ongeldig) as e:
        toegang.controleer({"naam": "", "kenteken": "??", "dagen": [], "van": "25:00", "tot": ""})
    assert set(e.value.velden) == {"naam", "kenteken", "dagen", "van", "tot"}


def test_api_toegang(server, monkeypatch):  # noqa: F811
    lijst = []
    monkeypatch.setattr(toegang, "lijst", lambda conn: list(lijst))
    monkeypatch.setattr(toegang, "voeg_toe", lambda conn, t: lijst.append(t) or len(lijst))
    monkeypatch.setattr(toegang, "verwijder", lambda conn, i: i == 1)

    assert _json(server, "/api/beheer/toegang")[0] == 401
    token = _json(server, "/api/login", data={"gebruiker": "bert", "wachtwoord": "geheim"})[1]["token"]

    status, inhoud = _json(server, "/api/beheer/toegang", token=token,
                           data={"naam": "Henk", "kenteken": "AB-123-C", "dagen": ["1"], "van": "07:00", "tot": "18:00"})
    assert status == 201 and inhoud["id"] == 1 and lijst[0]["kenteken"] == "AB123C"

    status, inhoud = _json(server, "/api/beheer/toegang", token=token, data={"naam": "", "dagen": []})
    assert status == 400 and "naam" in inhoud["fouten"]

    assert _json(server, "/api/beheer/toegang/verwijder", token=token, data={"id": 1})[0] == 200
    assert _json(server, "/api/beheer/toegang/verwijder", token=token, data={"id": 7})[0] == 404
