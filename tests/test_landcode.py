from kenteken.landcode import is_geldig_voor_invoer, kandidaten, normaliseer, past_bij_land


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
    assert not past_bij_land("ABCDE12345", "D")  # te lang voor Duitsland


def test_kandidaten_frans_zonder_strook():
    k = kandidaten("AB-123-CD")
    assert [(c.kenteken, c.landcode) for c in k] == [("AB123CD", "F")]


def test_kandidaten_corrigeert_ocr_verwisseling():
    # OCR leest I in plaats van 1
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
