import numpy as np

from kenteken.slagboom_beeld import BEWEEG_S, SlagboomAnimatie, teken_slagboom


def test_slagboom_gaat_open_en_weer_dicht():
    s = SlagboomAnimatie()
    assert s.hoek(0) == 0
    s.open(10.0, duur=5)
    assert s.hoek(10.0) == 0
    assert 0 < s.hoek(10.0 + BEWEEG_S / 2) < 90
    assert s.hoek(10.0 + BEWEEG_S) == 90
    assert s.hoek(14.9) == 90
    assert 0 < s.hoek(15.0 + BEWEEG_S / 2) < 90
    assert s.hoek(15.0 + BEWEEG_S) == 0


def test_opnieuw_open_tijdens_dichtgaan_springt_niet():
    s = SlagboomAnimatie()
    s.open(0.0, duur=5)
    halverwege = s.hoek(5.0 + BEWEEG_S / 2)
    s.open(5.0 + BEWEEG_S / 2, duur=5)
    assert abs(s.hoek(5.0 + BEWEEG_S / 2) - halverwege) < 1e-6
    assert s.hoek(5.0 + BEWEEG_S) == 90


def test_tekenen_dicht_en_open():
    for hoek in (0, 45, 90):
        beeld = np.zeros((480, 640, 3), np.uint8)
        teken_slagboom(beeld, hoek)
        assert beeld.any()
    klein = np.zeros((100, 100, 3), np.uint8)
    teken_slagboom(klein, 90)  # te klein: niets tekenen, geen fout


def test_camera_opent_slagboom_bij_uitrit():
    from kenteken import camera
    h = camera.Herkenner(lambda f: None, "camera 1", 3, None, False, uitrit=True)
    h._intercom("kenteken niet herkend")
    import time
    assert h.slagboom._open_tot is not None and h.slagboom._open_tot > time.monotonic()
