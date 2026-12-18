from kenteken.landcode import Kandidaat, is_geldig_voor_invoer, kandidaten, normaliseer, past_bij_land


def test_normaliseer():
    assert normaliseer("m-ab 1234") == "MAB1234"
    assert normaliseer("1-abc-123") == "1ABC123"
    assert normaliseer(None) == ""


def test_formaten_per_land():
    assert past_bij_land("1-ABC-123", "B")
    assert past_bij_land("AB-123-CD", "F")
    assert past_bij_land("M-AB 1234", "D")
    assert past_bij_land("B-XY 987", "D")
    assert past_bij_land("XX-999-X", "NL")
    assert not past_bij_land("AB-123-CD", "D")
    assert not past_bij_land("ABCDE12345", "D")


def test_kandidaten_frans_zonder_strook():
    k = kandidaten("AB-123-CD")
    assert [(c.kenteken, c.landcode) for c in k] == [("AB123CD", "F")]


def test_kandidaten_corrigeert_ocr_verwisseling():
    k = kandidaten("AB-I23-CD", band_code="F")
    assert k[0].kenteken == "AB123CD" and k[0].landcode == "F" and k[0].aanpassingen == 1


def test_duits_eerste_kandidaat_is_letterlijke_lezing():
    k = kandidaten("M AB 1234")
    assert (k[0].kenteken, k[0].landcode, k[0].aanpassingen) == ("MAB1234", "D", 0)


def test_belgisch_eerste_kandidaat():
    k = kandidaten("1-ABC-123")
    assert (k[0].kenteken, k[0].landcode) == ("1ABC123", "B")


def test_strook_beperkt_tot_land():
    assert all(c.landcode == "B" for c in kandidaten("1-ABC-123", band_code="B"))


def test_land_zonder_patroon_via_strook():
    assert [(c.kenteken, c.landcode) for c in kandidaten("WX 12345", band_code="PL")] == [("WX12345", "PL")]


def test_onleesbaar_geeft_geen_kandidaten():
    assert kandidaten("") == []
    assert kandidaten("???") == []


def test_invoer_receptie():
    assert is_geldig_voor_invoer("m-ab 1234", "D")
    assert not is_geldig_voor_invoer("m-ab 1234", "F")
    assert is_geldig_voor_invoer("WX12345", "PL")
    assert not is_geldig_voor_invoer("WX12345", "XX")


def _paren(k):
    return [(c.kenteken, c.landcode) for c in k]


def test_belgisch_met_0_en_reeks_met_2_letters():
    assert ("0AZA578", "B") in _paren(kandidaten("0-AZA-578", band_code="B"))
    assert ("9VW005", "B") in _paren(kandidaten("9-VW-005"))


def test_wenskenteken_met_strook():
    assert _paren(kandidaten("FIREGUY", band_code="B")) == [("FIREGUY", "B")]


def test_wenskenteken_zonder_strook_land_onbekend():
    assert _paren(kandidaten("BE-HAPPY")) == [("BEHAPPY", "?")]


def test_verkeerd_gelezen_strook_valt_terug_op_alle_landen():
    assert ("KLEB5H", "D") in _paren(kandidaten("KLEB5H", band_code="B"))


def test_kleine_letters_zijn_ruis():
    assert _paren(kandidaten("LERoF7"))[0] == ("LERF7", "D")


def test_zwart_wit_beeld_landcode_als_deel_van_kenteken():
    """IR-camera: geen blauwe strook te zien, dus 'NL' wordt mee gelezen."""
    k = kandidaten("NL65-XVJ-F")
    assert k[0].kenteken == "65XVJF" and k[0].landcode == "NL"
    assert kandidaten("B1ABC123")[0] == Kandidaat("1ABC123", "B", 0)


def test_gewoon_kenteken_niet_ingekort():
    assert kandidaten("BX-123-B")[0].kenteken == "BX123B"
    assert kandidaten("65-XVJ-F", "NL")[0].kenteken == "65XVJF"
