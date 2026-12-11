# Demo: uitrit-camera (Amer)

## Wat doet het?
- **Ingang-camera** (laptop A): kenteken herkend → slagboom open voor gasten → schrijft **`A`** (aankomst) in `camerareg`.
- **Uitrit-camera** (laptop B): slagboom gaat **altijd** open (niemand wordt opgesloten) → schrijft **`B`** (vertrek) in `camerareg`.
- **Beheer → Uitrijden → "Op het terrein"**: iedereen van wie de laatste `A` nieuwer is dan de laatste `B`.
  De auto wordt niet gewist, het register blijft bewaard. Kentekens worden na het verblijf automatisch verwijderd (AVG).

## Wat heb ik toegevoegd?
- `CAMERA_LAPTOPS` in `.env`: de website accepteert nu ook live meldingen van de uitrit-camera op een **andere laptop**.
  Aangepast: `src/kenteken/config.py`, `src/kenteken/website.py`, `.env.example`, plus een test in `tests/test_website.py`.
- Stappenplan voor drie laptops (beheer, ingang, uitrit): **README stap 4b**.

## Belangrijke bestanden
| Bestand | Wat |
|---|---|
| `camera-uitrit.sh` / `.bat` | start de camera met `--richting uit` |
| `src/kenteken/beslissing.py` → `beslis_uitrit()` | regels bij de uitrit (altijd open + reden) |
| `src/kenteken/camera.py` → `_beslis_en_log()` | schrijft `A` of `B` in de database |
| `src/kenteken/reserveringen.py` → `uitrijoverzicht()` | berekent wie er op het terrein is |
| `tests/test_uitrijden.py` | tests voor de uitrit |

## Snelle test zonder camera (met een foto)
```
.venv/bin/python demo_in_uit.py testfotos/nepkenteken_FUK1407H.jpg
```
Verwacht: begin "niemand" → na INGANG staat Familie Weber op het terrein → na UITRIT weer "niemand".

## Demo op één laptop met camera (± 5 minuten)
```
cd ~/Hi_projecten/Hi-5
docker compose --profile test up -d          # database + website
./camera.sh --camera 0                       # kenteken voor de camera → SLAGBOOM OPEN, daarna Q
```
Open http://localhost:8000/admin.html → **Uitrijden** → de gast staat bij **Op het terrein**.
```
./camera-uitrit.sh --camera 0                # zelfde kenteken → UITRIT OPEN, daarna Q
```
Ververs het beheer → de gast staat nu bij **Uitgereden**.

Testkenteken: **FUK 1407H** (Familie Weber). Foto: `testfotos/nepkenteken_FUK1407H.jpg` (op je telefoon zetten en voor de camera houden).
Testgast verlopen? `.venv/bin/python -m kenteken.testgast --kenteken "FUK 1407H" --naam "Familie Weber"`

## Let op
- `models/best.pt` staat **niet in git**. Ik gebruik nu een kant-en-klaar model (Hugging Face, morsetechlab yolov11, AGPL).
  Voor de sprint review: het model van het team gebruiken.
- "Op het terrein" toont alleen gasten, geen medewerkers of leveranciers.
