"""Nachtstand: donker beeld ophelderen."""
import numpy as np

from kenteken.voorbewerking import helderheid, verhelder, verbeter_voor_ocr


def test_helderheid():
    assert helderheid(np.zeros((90, 160, 3), np.uint8)) == 0
    assert helderheid(np.full((720, 1280, 3), 200, np.uint8)) == 200


def test_donker_beeld_wordt_lichter():
    donker = np.random.default_rng(0).integers(0, 25, (360, 640, 3)).astype(np.uint8)
    assert helderheid(verhelder(donker)) > helderheid(donker) + 40


def test_licht_beeld_blijft_ongeveer_gelijk():
    licht = np.full((360, 640, 3), 150, np.uint8)
    assert abs(helderheid(verhelder(licht)) - 150) < 10


def test_donker_kenteken_voor_ocr():
    plaat = np.full((40, 160, 3), 12, np.uint8)
    uit = verbeter_voor_ocr(plaat, nacht=True)
    assert uit.shape[0] >= 64 and helderheid(uit) > helderheid(plaat)
