"""Camera: beeld en beslissen, zonder echte camera, AI of database."""
import threading
import time

import numpy as np
import pytest

from kenteken import camera, videobron
from kenteken.ai_proces import AiProces
from kenteken.beslissing import Besluit, Resultaat
from kenteken.landcode import Kandidaat
from kenteken.pipeline import Lezing
from kenteken.website_docker import gateway

BEELD = np.full((48, 64, 3), 120, np.uint8)


class NepCam:
    def __init__(self, beelden=10**9, kleur=120, pauze=0.005):
        self.over, self.pauze, self.vrij = beelden, pauze, False
        self.beeld = np.full((48, 64, 3), kleur, np.uint8)

    def isOpened(self):
        return True

    def read(self):
        time.sleep(self.pauze)
        if self.over <= 0:
            return False, None
        self.over -= 1
        return True, self.beeld

    def release(self):
        self.vrij = True


def _wacht(voorwaarde, s=3.0):
    eind = time.monotonic() + s
    while time.monotonic() < eind:
        if voorwaarde():
            return True
        time.sleep(0.01)
    return False


def test_bron_leest_door_en_stopt():
    cap = NepCam()
    b = videobron.Videobron(cap, lambda: None)
    assert _wacht(lambda: b.nieuwste()[0] > 5) and b.vers()
    b.sluit()
    assert cap.vrij


def test_bron_verbindt_opnieuw(monkeypatch):
    monkeypatch.setattr(videobron, "MAX_MISLUKT_S", 0.05)
    monkeypatch.setattr(videobron, "OPNIEUW_NA_S", 0.05)
    eerste = NepCam(beelden=3)
    pogingen = []

    def heropen():
        pogingen.append(1)
        return None if len(pogingen) < 3 else NepCam()

    b = videobron.Videobron(eerste, heropen)
    assert _wacht(lambda: b.nieuwste()[0] > 10)
    assert eerste.vrij and len(pogingen) == 3
    b.sluit()


@pytest.fixture
def snel(monkeypatch):
    monkeypatch.setattr(videobron, "_backends", lambda: [1, 2])
    echte = videobron.meet
    monkeypatch.setattr(videobron, "meet", lambda cap: echte(cap, 0.3))


def test_zwart_beeld_probeert_andere_manier(monkeypatch, snel):
    monkeypatch.setattr(videobron, "_open_webcam", lambda i, b, *a: NepCam(kleur=0 if b == 1 else 120))
    _, meting, inst = videobron.open_bron("0")
    assert inst[0] == 2 and meting.goed


def test_trage_camera_krijgt_lagere_resolutie(monkeypatch, snel):
    monkeypatch.setattr(videobron, "_open_webcam",
                        lambda i, b, mjpg, w, h: NepCam(pauze=0.2 if w == 1280 else 0.005))
    assert videobron.open_bron("0")[2][2] == 640


def test_alles_zwart_geeft_beeld_met_waarschuwing(monkeypatch, snel):
    monkeypatch.setattr(videobron, "_open_webcam", lambda *a: NepCam(kleur=0))
    cap, meting, _ = videobron.open_bron("0")
    assert cap is not None and meting.zwart


def test_geen_camera(monkeypatch, snel):
    monkeypatch.setattr(videobron, "_open_webcam", lambda *a: NepCam(beelden=0))
    assert videobron.open_bron("0") == (None, None, None)


# --- beslissen ---

def _lezing(kenteken="1ABC123", zekerheid=0.95):
    return Lezing(True, kenteken, "B", zekerheid, 0.9, [Kandidaat(kenteken, "B", 0)], 0.1, (1, 1, 9, 9))


@pytest.fixture
def herkenner(monkeypatch):
    monkeypatch.setattr(camera.live, "meld", lambda *a, **k: None)
    h = camera.Herkenner(lambda f: None, "camera 0", 3, None, False)
    h.besluiten = []

    def beslis(lezing, dag, loggen, uitrit=False):
        h.besluiten.append(lezing.ocr_tekst)
        return Besluit(Resultaat.OPEN, "ok")

    monkeypatch.setattr(camera, "_beslis_en_log", beslis)
    return h


def _voer(h, monkeypatch, *lezingen):
    for lz in lezingen:
        h.lees = lambda f, lz=lz: lz
        h.verwerk(BEELD, time.monotonic())


def test_opent_pas_na_drie_gelijke_lezingen(herkenner, monkeypatch):
    _voer(herkenner, monkeypatch, _lezing(), _lezing())
    assert herkenner.besluiten == [] and herkenner.resultaat is None
    _voer(herkenner, monkeypatch, _lezing())
    assert herkenner.besluiten == ["1ABC123"] and "OPEN" in herkenner.resultaat[0]


def test_zelfde_auto_niet_twee_keer(herkenner, monkeypatch):
    _voer(herkenner, monkeypatch, *[_lezing()] * 6)
    assert len(herkenner.besluiten) == 1


def test_onzeker_opent_nooit(herkenner, monkeypatch):
    _voer(herkenner, monkeypatch, *[_lezing(zekerheid=0.5)] * 6)
    assert herkenner.besluiten == []


def test_database_weg_geeft_intercom(herkenner, monkeypatch):
    def stuk(*a):
        raise OSError("weg")

    monkeypatch.setattr(camera, "_beslis_en_log", stuk)
    _voer(herkenner, monkeypatch, *[_lezing()] * 3)
    assert "INTERCOM" in herkenner.resultaat[0]


def test_trage_computer_krijgt_meer_tijd_maar_niet_eindeloos(herkenner):
    assert herkenner.max_tijd() == 3.0
    herkenner.leestijden.extend([1.5] * 5)
    assert herkenner.max_tijd() == 6.0
    herkenner.leestijden.extend([9.0] * 10)
    assert herkenner.max_tijd() == camera.MAX_LEESTIJD_S


def test_niet_herkend_geeft_intercom(herkenner, monkeypatch):
    _voer(herkenner, monkeypatch, _lezing(zekerheid=0.5))
    herkenner.eerste_detectie -= 4
    _voer(herkenner, monkeypatch, _lezing(zekerheid=0.5))
    assert "INTERCOM" in herkenner.resultaat[0]


def _draai(herkenner, seconden):
    b = videobron.Videobron(NepCam(), lambda: None)
    stop = threading.Event()
    t = threading.Thread(target=herkenner.lus, args=(b, stop), daemon=True)
    t.start()
    begin = b.nieuwste()[0]
    time.sleep(seconden)
    beelden, leeft = b.nieuwste()[0] - begin, t.is_alive()
    stop.set()
    t.join(2)
    b.sluit()
    return beelden, leeft


def test_beeld_loopt_door_terwijl_ai_traag_is(herkenner, monkeypatch):
    def traag(f):
        time.sleep(0.5)
        return _lezing(zekerheid=0.5)

    herkenner.lees = traag
    beelden, _ = _draai(herkenner, 1.2)
    assert beelden > 30
    assert 1 <= len(herkenner.leestijden) <= 3


def test_fout_in_ai_stopt_de_lus_niet(herkenner, monkeypatch):
    def stuk(f):
        raise RuntimeError("kapot")

    herkenner.lees = stuk
    assert _draai(herkenner, 0.3)[1]


# --- AI in eigen proces ---

def _nep_ai(pijp):
    pijp.send(("klaar", None))
    while True:
        beeld = pijp.recv()
        if beeld == "stop":
            return
        pijp.send(("fout", "kapot") if beeld == "fout" else ("ok", beeld * 2))


def test_ai_proces_leest_meldt_fout_en_start_opnieuw():
    ai = AiProces(_nep_ai)
    assert ai.lees(2) == 4
    with pytest.raises(RuntimeError, match="kapot"):
        ai.lees("fout")
    with pytest.raises(RuntimeError, match="gestopt"):
        ai.lees("stop")
    ai._proces.join(5)
    assert ai.lees(3) == 6
    ai.sluit()


def test_docker_gateway():
    kop = "Iface\tDestination\tGateway\tFlags\n"
    assert gateway(kop + "eth0\t00000000\t010012AC\t0003\n") == "172.18.0.1"
    assert gateway(kop + "eth0\t000012AC\t00000000\t0001\n") is None


def test_uitrit_dicht_als_niet_herkend(monkeypatch):
    meldingen = []
    monkeypatch.setattr(camera.live, "meld", lambda bericht, **k: meldingen.append(bericht))
    h = camera.Herkenner(lambda f: None, "camera 1", 3, None, False, uitrit=True)
    h._intercom("kenteken niet herkend")
    assert meldingen[-1]["resultaat"] == "INTERCOM" and meldingen[-1]["richting"] == "uit"
    assert h.resultaat[0].startswith("INTERCOM")
    assert h.slagboom._open_tot is None


def test_ir_bron_herkend():
    assert videobron.is_ir("ir") and videobron.is_ir(" IR ")
    assert not videobron.is_ir("0") and not videobron.is_ir("rtsp://x/ir")


class _NepBron:
    def __init__(self, helderheid):
        self.helderheid, self.n, self.gesloten = helderheid, 0, False

    def nieuwste(self):
        self.n += 1
        return self.n, np.full((64, 64, 3), self.helderheid, np.uint8), time.monotonic()

    def vers(self):
        return True

    def sluit(self):
        self.gesloten = True


def test_infrarood_vanzelf_aan_in_donker_en_uit_bij_licht():
    kleur, ir = _NepBron(120), _NepBron(200)
    auto = videobron.AutoIr(kleur, ir, aan_onder=50, uit_boven=70, wacht_s=0)
    assert auto.nieuwste()[1].mean() == 120 and not videobron.is_ir_bron(auto)
    kleur.helderheid = 20                      # wordt donker
    auto.nieuwste()
    assert videobron.is_ir_bron(auto) and auto.nieuwste()[1].mean() == 200
    kleur.helderheid = 60                      # schemer: tussen de grenzen, blijft IR
    auto.nieuwste()
    assert videobron.is_ir_bron(auto)
    kleur.helderheid = 90                      # weer licht
    auto.nieuwste()
    assert not videobron.is_ir_bron(auto)
    auto.sluit()
    assert kleur.gesloten and ir.gesloten


def test_infrarood_pas_na_een_paar_seconden():
    kleur = _NepBron(20)
    auto = videobron.AutoIr(kleur, _NepBron(200), aan_onder=50, uit_boven=70, wacht_s=60)
    auto.nieuwste()
    assert not videobron.is_ir_bron(auto)      # even een schaduw: nog niet omschakelen


def test_nummers_lopen_door_bij_wisselen():
    kleur, ir = _NepBron(20), _NepBron(200)
    auto = videobron.AutoIr(kleur, ir, aan_onder=50, uit_boven=70, wacht_s=0)
    nummers = [auto.nieuwste()[0] for _ in range(4)]
    assert nummers == sorted(set(nummers))
