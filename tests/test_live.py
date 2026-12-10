from kenteken.live import BEWAAR_S, CAMERA_AAN_BINNEN_S, CameraStatus


def test_camera_aan_na_hartslag_en_uit_na_stilte():
    s = CameraStatus()
    assert s.overzicht(nu=1000)["aan"] is False
    s.verwerk({"soort": "hartslag", "bron": "camera 0"}, nu=1000)
    o = s.overzicht(nu=1005)
    assert o["aan"] is True and o["bron"] == "camera 0"
    assert s.overzicht(nu=1000 + CAMERA_AAN_BINNEN_S + 1)["aan"] is False


def test_camera_uit_bericht():
    s = CameraStatus()
    s.verwerk({"soort": "hartslag"}, nu=1000)
    s.verwerk({"soort": "uit"}, nu=1001)
    assert s.overzicht(nu=1002)["aan"] is False


def test_meldingen_nieuwste_eerst_en_verlopen():
    s = CameraStatus()
    s.verwerk({"soort": "besluit", "resultaat": "OPEN", "kenteken": "AB123C", "naam": "Jan"}, nu=1000)
    s.verwerk({"soort": "besluit", "resultaat": "iets raars", "reden": "geen reservering"}, nu=1010)
    meldingen = s.overzicht(nu=1020)["meldingen"]
    assert [m["resultaat"] for m in meldingen] == ["INTERCOM", "OPEN"]
    assert meldingen[1]["naam"] == "Jan" and "_ts" not in meldingen[1]
    assert len(s.overzicht(nu=1005 + BEWAAR_S)["meldingen"]) == 1


def test_ingang_en_uitrit_los_van_elkaar():
    s = CameraStatus()
    s.verwerk({"soort": "hartslag", "bron": "camera 0"}, nu=1000)
    s.verwerk({"soort": "hartslag", "bron": "camera 1", "richting": "uit"}, nu=1000)
    s.verwerk({"soort": "uit", "richting": "uit"}, nu=1001)
    o = s.overzicht(nu=1002)
    assert o["aan"] is True and o["cameras"]["in"]["aan"] is True
    assert o["cameras"]["uit"]["aan"] is False and o["cameras"]["uit"]["bron"] == "camera 1"
