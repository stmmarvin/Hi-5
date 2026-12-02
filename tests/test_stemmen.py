from kenteken.stemmen import Stemmer


def test_beslist_pas_na_genoeg_gelijke_lezingen():
    s = Stemmer(nodig=3, venster=5)
    assert s.voeg_toe(("MAB1234", "D")) is None
    assert s.voeg_toe(("MAB1234", "D")) is None
    assert s.voeg_toe(("MAB1234", "D")) == ("MAB1234", "D")


def test_een_leesfout_telt_niet():
    s = Stemmer(nodig=3, venster=5)
    for sleutel in [("MAB1234", "D"), ("MA81234", "D"), None, ("MAB1234", "D")]:
        assert s.voeg_toe(sleutel) is None
    assert s.voeg_toe(("MAB1234", "D")) == ("MAB1234", "D")


def test_reset():
    s = Stemmer(nodig=2)
    s.voeg_toe(("AB123CD", "F"))
    s.reset()
    assert s.voeg_toe(("AB123CD", "F")) is None
