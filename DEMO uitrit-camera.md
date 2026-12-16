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

---

# Volgende keer: drie laptops opstarten (checklist)
Getest en werkend op 11 december 2026. Volledige uitleg: README stap 4b.

| Laptop | Rol |
|---|---|
| **Amer (Mac)** | database + website + ingang-camera |
| **Groepsgenoot (Windows)** | uitrij-camera |
| **Boer Bert** | alleen browser: `http://<IP Amer>:8000/admin.html` (bert / wachtwoord uit `.env`) |

### 1. Netwerk (iedereen)
- [ ] Alle laptops op **de hotspot van een telefoon** (schoolwifi blokkeert verkeer tussen laptops).
- [ ] IP opzoeken: Mac `ipconfig getifaddr en0`, Windows `ipconfig` → IPv4-adres.
  **IP's veranderen per keer!** Vorige keer: Amer `172.20.10.3`, uitrit-laptop `172.20.10.2`.

### 2. Laptop Amer (Mac)
- [ ] Docker Desktop starten.
- [ ] In `.env`: `CAMERA_LAPTOPS=<IP van de uitrit-laptop>` (het IP van de laptop met de **camera**, niet van Bert).
- [ ] Terminal 1 (laten openstaan):
  ```
  cd ~/Hi_projecten/Hi-5
  docker compose --profile test up -d db
  docker compose stop website
  ./website.sh --host 0.0.0.0
  ```
  "Address already in use"? Er draait al een website: `lsof -nP -iTCP:8000` → `kill <PID>`, opnieuw starten.
- [ ] Terminal 2 (**Cmd + N**): `./camera.sh --camera 0`

### 3. Uitrit-laptop (Windows, PowerShell, in de map Hi-5)
- [ ] `git checkout uit` en `git pull`
- [ ] `.env` aanpassen (`notepad .env`): `DB_HOST` en `WEBSITE_URL` = **IP van Amer**:
  ```
  DB_HOST=<IP Amer>
  DB_PORT=3307
  DB_NAME=groeneweide
  DB_USER=kenteken
  DB_PASSWORD=<zelfde als in .env van Amer>
  WEBSITE_URL=http://<IP Amer>:8000
  CAMERA_UITRIT=0
  ```
- [ ] `.\camera-uitrit.bat`

### 4. Controleren
- [ ] Beheer → **Slagboom/Uitrijden**: **beide camera's AAN**.
- [ ] Kenteken voor ingang → **Op het terrein**. Zelfde kenteken voor uitrit → **Uitgereden**.

### Waar we vorige keer tegenaan liepen
| Probleem | Oplossing |
|---|---|
| Uitrit-camera staat "uit" in het beheer, maar draait wel | `CAMERA_LAPTOPS` bevat het verkeerde IP → juiste IP van de **camera-laptop** erin zetten |
| `.env` aangepast, maar er verandert niets | Website herstarten (**Ctrl + C**, daarna `./website.sh --host 0.0.0.0`); `.env` wordt alleen bij het opstarten gelezen |
| Andere laptops kunnen de website niet openen | Website draaide nog in Docker → `docker compose stop website` en zonder Docker starten |
| "Address already in use" | Er draait al een website op poort 8000 (ander Terminal-venster) |
| Windows: `.env` werkt niet | Kladblok maakte er `.env.txt` van → `ren .env.txt .env` |
| Kenteken gelezen, maar slagboom dicht | Kenteken staat niet in de database → reserveren op de website of `python -m kenteken.testgast --kenteken "..." --naam "..."` |
| Model ontbreekt op een nieuwe laptop | `curl.exe -L -o models\best.pt https://huggingface.co/morsetechlab/yolov11-license-plate-detection/resolve/main/license-plate-finetune-v1s.pt` |
