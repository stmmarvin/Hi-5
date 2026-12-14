"""Websiteserver testen zonder echte database (de databasefuncties worden vervangen)."""
import json
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import date

import pytest

from kenteken import reserveringen, website


@pytest.fixture
def server(monkeypatch):
    opgeslagen = []

    @contextmanager
    def nep_verbinding():
        yield object()

    def nep_voeg_toe(conn, r):
        opgeslagen.append(r)
        return {"nummer": "GW-00001", "kenteken": r.kenteken, "aankomst": r.aankomst.isoformat()}

    monkeypatch.setattr(website, "verbinding", nep_verbinding)
    monkeypatch.setattr(reserveringen, "voeg_toe", nep_voeg_toe)
    monkeypatch.setattr(reserveringen, "beschikbaarheid", lambda conn, a, v: {"totaal": 60, "bezet": 3, "vrij": 57})
    monkeypatch.setattr(reserveringen, "alle_reserveringen", lambda conn: [{"naam": "Jan", "kenteken": "AB123C"}])
    monkeypatch.setattr(reserveringen, "passages", lambda conn, dag: [])
    monkeypatch.setattr(reserveringen, "uitrijoverzicht", lambda conn, dag: {
        "datum": dag.isoformat(), "vertrek": [], "uitgereden": [{"naam": "Jan"}], "te_laat": [], "op_terrein": []})
    monkeypatch.setattr(website.config, "BEHEER_GEBRUIKER", "bert")
    monkeypatch.setattr(website.config, "BEHEER_WACHTWOORD", "geheim")

    srv = website._Server(("127.0.0.1", 0), website._Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    srv.opgeslagen = opgeslagen
    srv.adres = f"http://127.0.0.1:{srv.server_address[1]}"
    yield srv
    srv.shutdown()
    srv.server_close()


def _vraag(srv, pad, data=None, token=None, methode=None):
    headers = {"Content-Type": "application/json"} if data is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    verzoek = urllib.request.Request(srv.adres + pad, headers=headers, method=methode,
                                     data=None if data is None else json.dumps(data).encode())
    try:
        with urllib.request.urlopen(verzoek, timeout=5) as antwoord:
            return antwoord.status, antwoord.read(), antwoord.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def _json(srv, *args, **kwargs):
    status, inhoud, _ = _vraag(srv, *args, **kwargs)
    return status, json.loads(inhoud)


def _seizoen():
    jaar = date.today().year + 1
    return f"{jaar}-05-01", f"{jaar}-05-04"


def test_website_pagina_en_geen_bestanden_buiten_de_map(server):
    status, inhoud, headers = _vraag(server, "/")
    assert status == 200 and b"<html" in inhoud.lower()
    assert headers["Content-Type"].startswith("text/html")
    assert _vraag(server, "/../src/kenteken/config.py")[0] == 404
    assert _vraag(server, "/%2e%2e/.env.example")[0] == 404


def test_beschikbaarheid(server):
    aankomst, vertrek = _seizoen()
    status, inhoud = _json(server, f"/api/beschikbaarheid?aankomst={aankomst}&vertrek={vertrek}")
    assert status == 200 and inhoud["vrij"] == 57
    status, inhoud = _json(server, f"/api/beschikbaarheid?aankomst={vertrek}&vertrek={aankomst}")
    assert status == 400 and "vertrek" in inhoud["fouten"]


def test_reserveren_schrijft_naar_database(server):
    aankomst, vertrek = _seizoen()
    status, inhoud = _json(server, "/api/reserveringen", data={
        "verblijf": "tent", "aankomst": aankomst, "vertrek": vertrek, "personen": 2,
        "naam": "Jan de Vries", "email": "jan@example.nl", "telefoon": "0612345678",
        "kenteken": "ab-123-c", "landcode": "NL",
    })
    assert status == 201 and inhoud["nummer"] == "GW-00001"
    assert server.opgeslagen[0].kenteken == "AB123C"


def test_reserveren_met_fouten(server):
    status, inhoud = _json(server, "/api/reserveringen", data={"verblijf": "tent"})
    assert status == 400 and {"naam", "kenteken", "aankomst"} <= set(inhoud["fouten"])
    assert server.opgeslagen == []


def test_beheer_alleen_na_inloggen(server):
    assert _json(server, "/api/beheer/reserveringen")[0] == 401
    assert _json(server, "/api/login", data={"gebruiker": "bert", "wachtwoord": "fout"})[0] == 401

    status, inhoud = _json(server, "/api/login", data={"gebruiker": "Bert", "wachtwoord": "geheim"})
    assert status == 200
    token = inhoud["token"]
    status, inhoud = _json(server, "/api/beheer/reserveringen", token=token)
    assert status == 200 and inhoud["reserveringen"][0]["kenteken"] == "AB123C"

    _json(server, "/api/logout", data={}, token=token)
    assert _json(server, "/api/beheer/reserveringen", token=token)[0] == 401


def test_camera_meldt_live_aan_beheer(server):
    website.camera_status.__init__()
    _json(server, "/api/camera", data={"soort": "hartslag", "bron": "camera 0"})
    _json(server, "/api/camera", data={"soort": "besluit", "resultaat": "OPEN", "kenteken": "AB123C"})
    token = _json(server, "/api/login", data={"gebruiker": "bert", "wachtwoord": "geheim"})[1]["token"]
    status, inhoud = _json(server, "/api/beheer/slagboom", token=token)
    assert status == 200
    assert inhoud["camera"]["aan"] is True
    assert inhoud["camera"]["meldingen"][0]["kenteken"] == "AB123C"


def test_database_onbereikbaar_geeft_nette_melding(server, monkeypatch):
    @contextmanager
    def kapot():
        raise ConnectionError("geen database")
        yield

    monkeypatch.setattr(website, "verbinding", kapot)
    aankomst, vertrek = _seizoen()
    status, inhoud = _json(server, f"/api/beschikbaarheid?aankomst={aankomst}&vertrek={vertrek}")
    assert status == 503 and "database" in inhoud["fout"].lower()


def test_uitrijden_alleen_na_inloggen(server):
    assert _json(server, "/api/beheer/uitrijden")[0] == 401
    token = _json(server, "/api/login", data={"gebruiker": "bert", "wachtwoord": "geheim"})[1]["token"]
    status, inhoud = _json(server, "/api/beheer/uitrijden?datum=2026-07-12", token=token)
    assert status == 200 and inhoud["datum"] == "2026-07-12" and inhoud["uitgereden"][0]["naam"] == "Jan"


def test_uitrit_camera_apart_zichtbaar(server):
    website.camera_status.__init__()
    _json(server, "/api/camera", data={"soort": "hartslag", "bron": "camera 1", "richting": "uit"})
    _json(server, "/api/camera", data={"soort": "besluit", "resultaat": "OPEN", "richting": "uit",
                                        "kenteken": "AB123C", "naam": "Jan"})
    token = _json(server, "/api/login", data={"gebruiker": "bert", "wachtwoord": "geheim"})[1]["token"]
    camera = _json(server, "/api/beheer/slagboom", token=token)[1]["camera"]
    assert camera["cameras"]["uit"]["aan"] is True and camera["cameras"]["in"]["aan"] is False
    assert camera["meldingen"][0]["richting"] == "uit"

def test_intercom_belt_receptie_en_receptie_opent(server, monkeypatch):
    monkeypatch.setattr(website, "intercom", website.Intercom())
    status, oproep = _json(server, "/api/intercom", data={}, methode="POST")
    assert status == 201 and oproep["status"] == "wacht"
    assert _json(server, f"/api/intercom/{oproep['id']}")[1]["status"] == "wacht"


    # Zonder inloggen mag niemand de slagboom openen.
    assert _json(server, f"/api/beheer/intercom/{oproep['id']}", data={"actie": "open"})[0] == 401
    assert _json(server, "/api/beheer/intercom")[0] == 401

    token = _json(server, "/api/login", data={"gebruiker": "bert", "wachtwoord": "geheim"})[1]["token"]
    status, inhoud = _json(server, "/api/beheer/intercom", token=token)
    assert status == 200 and inhoud["oproepen"][0]["id"] == oproep["id"]
    status, inhoud = _json(server, f"/api/beheer/intercom/{oproep['id']}", data={"actie": "open"}, token=token)
    assert status == 200 and inhoud["status"] == "open"
    assert _json(server, f"/api/intercom/{oproep['id']}")[1]["status"] == "open"

def test_intercom_werkt_zonder_database(server, monkeypatch):
    @contextmanager
    def kapot():
        raise ConnectionError("geen database")
        yield # pragma: no cover

    monkeypatch.setattr(website, "verbinding", kapot)
    monkeypatch.setattr(website, "intercom", website.Intercom())
    status, oproep = _json(server, "/api/intercom", data={}, methode="POST")
    assert status == 201
    token = _json(server, "/api/login", data={"gebruiker": "bert", "wachtwoord": "geheim"})[1]["token"]
    assert _json(server, "/api/beheer/intercom", token=token)[1]["oproepen"][0]["id"] == oproep["id"]    

def test_intercom_onbekende_oproep(server):
    assert _json(server, "/api/intercom/bestaat-niet"[0] == 404)

    assert _json(server, "/api/beheer/intercom", token=token)[1]["oproepen"][0]["id"] == oproep["id"]