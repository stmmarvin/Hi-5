from datetime import date, datetime

from kenteken.overzicht import maak_pagina

DAG = date(2026, 12, 1)


def _gegevens():
    weber = {
        "bezoeker_id": 1, "naam": "Familie Weber", "kenteken": "FUK1407H",
        "aankomstdatum": date(2026, 11, 30), "vertrekdatum": date(2026, 12, 3),
        "eerste_aankomst": datetime(2026, 11, 30, 14, 5), "laatste_passage": datetime(2026, 12, 1, 9, 40), "passages": 2,
    }
    peeters = {
        "bezoeker_id": 2, "naam": "Familie <Peeters>", "kenteken": "1ABC123",
        "aankomstdatum": date(2026, 12, 1), "vertrekdatum": date(2026, 12, 5),
        "eerste_aankomst": None, "laatste_passage": None, "passages": 0,
    }
    passages = [
        {"tijdstip": datetime(2026, 12, 1, 9, 40), "kenteken": "FUK1407H", "gebeurtenis": "A", "naam": "Familie Weber", "bezoeker_id": 1},
    ]
    return {"aanwezig": [weber], "verwacht": [peeters], "passages": passages}


def test_pagina_toont_gasten_en_tellingen():
    pagina = maak_pagina(_gegevens(), DAG, DAG)
    assert "Familie Weber" in pagina and "FUK1407H" in pagina
    assert "Nog niet binnen" in pagina and "1ABC123" in pagina
    assert "Vandaag, dinsdag 01-12-2026" in pagina
    assert "09:40" in pagina


def test_namen_worden_veilig_getoond():
    pagina = maak_pagina(_gegevens(), DAG, DAG)
    assert "Familie &lt;Peeters&gt;" in pagina
    assert "<Peeters>" not in pagina


def test_lege_dag():
    pagina = maak_pagina({"aanwezig": [], "verwacht": [], "passages": []}, DAG, date(2026, 12, 5))
    assert "Nog niemand binnengekomen." in pagina
    assert "Geen passages op deze dag." in pagina
