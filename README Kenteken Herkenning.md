# Hi-5: Kentekenherkenning buitenlandse kentekens

Prototype voor **user story 185640**: een kampeerder met een buitenlands kenteken (BE, DE, FR en andere Europese landen) wordt herkend, en de slagboom gaat open als er een geldig verblijf is.

```
foto → YOLO (zoekt het kenteken) → PaddleOCR (leest de tekens)
     → formaatcontrole per land → MySQL 'groeneweide': verblijf geldig?
     → OPEN  of  INTERCOM
```

- **Alles al geïnstalleerd?** → [Snel testen](#snel-testen-alles-is-al-geïnstalleerd)
- **Eerste keer?** → [Stappenplan: testen in Docker](#stappenplan-testen-in-docker) (installeren, stap voor stap)

---

## Snel testen (alles is al geïnstalleerd)

Gebruik dit als Docker, Python 3.11, `.venv`, `.env` en `models/best.pt` al klaarstaan.
Nog niet? Volg dan eerst het [stappenplan](#stappenplan-testen-in-docker).

### 1. Opstarten (elke keer)
1. Start **Docker Desktop** en wacht tot hij groen is.
2. Open **PowerShell** in de projectmap (Windows) of een terminal (Mac/Linux) en typ:

| | 🪟 Windows | 🍎 Mac / 🐧 Linux |
|---|---|---|
| Naar de projectmap | `cd C:\Hi-5` | `cd ~/Hi-5` *(of waar je het project hebt)* |
| Database starten | `docker compose --profile test up -d db` | `docker compose --profile test up -d db` |
| Python aanzetten | `.venv\Scripts\Activate.ps1` | `source .venv/bin/activate` |

Je ziet nu **`(.venv)`** vooraan de regel. Alle opdrachten hieronder typ je in **dit** venster.

### 2. Een testgast inschrijven
Gebruik het kenteken dat je voor de camera gaat houden:
```
python -m kenteken.testgast --kenteken "FUK 1407H" --naam "Familie Weber"
python -m kenteken.receptie lijst
```

### 3. Testen met een foto
```
python -m kenteken.herken testfotos/duits.jpg
```
Verwacht: **`>>> SLAGBOOM OPEN`** (als het kenteken op de foto bij een ingeschreven gast hoort).

### 4. Testen met de camera
**Makkelijkst** (werkt altijd, ook zonder `(.venv)`):

| 🪟 Windows | 🍎 Mac / 🐧 Linux |
|---|---|
| `.\camera.bat --lijst` | `./camera.sh --lijst` |
| `.\camera.bat --camera 0` | `./camera.sh --camera 0` |
| `.\camera.bat` *(camera uit `.env`)* | `./camera.sh` |

Of met `(.venv)` aan:
```
python -m kenteken.camera --lijst
python -m kenteken.camera --camera 0
```
> Zie je `C:\Python314\python.exe: ... No module named 'kenteken'`? Dan staat `.venv` niet aan. Gebruik `camera.bat`, of typ eerst `.venv\Scripts\Activate.ps1`.
Houd een foto van het kenteken (op je telefoon of geprint) voor de camera.
Verwacht: groene balk **SLAGBOOM OPEN**. Stoppen: klik op het beeld en druk op **Q**.

**Een andere camera gebruiken (bijv. een USB-camera):**
1. Sluit de camera aan en wacht ± 10 seconden (Windows/Mac installeert hem vanzelf).
2. Kijk welk nummer hij krijgt: `python -m kenteken.camera --lijst`. De nieuwe camera is het nummer dat er **net bij is gekomen**.
3. Probeer hem: `python -m kenteken.camera --camera <nummer>`. Zie je het goede beeld? Dan is het de goede.
4. **Vast instellen:** open `.env` (`notepad .env`) en zet het nummer bij `CAMERA=`, bijv. `CAMERA=1`.
   Daarna start `python -m kenteken.camera` (zonder `--camera`) altijd met die camera.

Later de **IP-camera** bij de slagboom? Zet dan in `.env`: `CAMERA=rtsp://gebruiker:wachtwoord@192.168.1.20:554/stream1` (adres staat in de handleiding van de camera).

### Website met reserveren en beheer
In Docker: `docker compose --profile test up -d --build` → http://localhost:8000 (start ook de database).
Zonder Docker: `.\website.bat` (Mac/Linux: `./website.sh`). Gebruik één van de twee, niet tegelijk (zelfde poort).

AI-model testen in Docker:
```
docker compose run --rm --no-deps app python -m kenteken.herken testfotos/be_01_1ABC123.jpg --niet-loggen
docker compose run --rm --no-deps app python evaluate.py
```
De webcam werkt niet in Docker op Windows/Mac; gebruik daarvoor `camera.bat` / `camera.sh`.

Een reservering op de website komt in
`bezoekers` + `verblijven`, dus de camera opent daarna de slagboom voor dat kenteken. Start de camera in een tweede
venster: het beheer (http://localhost:8000/admin.html) toont dan live of de camera aan staat, wat hij ziet en wie er
binnen is. Zie [website/README.md](website/README.md).

### 5. Testgevallen afvinken
Vervang `<datum>` door een datum (jaar-maand-dag, bijv. `2026-12-02`). Kijk met `python -m kenteken.receptie lijst` wat de aankomst- en vertrekdatum van je testgast is.

| ✔ | # | Test | Opdracht | Verwacht |
|---|---|---|---|---|
| ☐ | 1 | Gast komt aan | `python -m kenteken.herken testfotos/duits.jpg` | `SLAGBOOM OPEN` |
| ☐ | 2 | Gast komt later terug (binnen verblijf) | `python -m kenteken.herken testfotos/duits.jpg --datum <dag tussen aankomst en vertrek>` | `SLAGBOOM OPEN` |
| ☐ | 3 | Vertrekdag zelf | `... --datum <vertrekdatum>` | `SLAGBOOM OPEN` |
| ☐ | 4 | Te vroeg | `... --datum <dag vóór aankomst>` | intercom *(buiten reserveringsperiode)* |
| ☐ | 5 | Na vertrek | `... --datum <dag ná vertrek>` | intercom |
| ☐ | 6 | Onbekend kenteken | Foto van een auto die **niet** is ingeschreven | intercom *(geen reservering)* |
| ☐ | 7 | Onleesbaar | Wazige foto of foto zonder auto | intercom *(niet herkend)* |
| ☐ | 8 | Snelheid | Kijk bij **Verwerkingstijd** | **≤ 3 s** |
| ☐ | 9 | Camera | `python -m kenteken.camera --camera 0` + kenteken voor de camera | groene balk binnen 3 s |
| ☐ | 10 | Register | Zie stap 6 | regel met `A` (aankomst) erbij |
| ☐ | 11 | Receptie wijzigt kenteken | `python -m kenteken.receptie wijzig-kenteken --bezoeker 1 --kenteken "FUK 1408H" --land D` | `Kenteken ... gewijzigd` |
| ☐ | 12 | Verwijderen na vertrek (AVG) | Zie stap 7 | kenteken `(verwijderd)` |
| ☐ | 13 | Automatische tests | `python -m pytest -q` | `63 passed` |

*`...` = `python -m kenteken.herken testfotos/duits.jpg`. Een foto in een andere map kan ook: `python -m kenteken.herken C:\pad\naar\foto.jpg`.*

### 6. Register bekijken (camerareg)
```
docker compose --profile test exec db mysql -u kenteken -p groeneweide -e "SELECT * FROM camerareg;"
```
Typ het `DB_PASSWORD` uit je `.env` (je ziet de tekens niet, dat is normaal).

### 7. Verwijderen na vertrek testen (AVG)
```
python -m kenteken.opruimen --datum <dag ná vertrek>
python -m kenteken.receptie lijst
```
Verwacht: `1 kenteken(s) verwijderd.` en bij de gast staat **`(verwijderd)`**.

### 8. Opnieuw beginnen met een lege database
```
docker compose --profile test down -v
docker compose --profile test up -d db
```

### Kwaliteitscriteria meten (voor de sprint review)
1. Zet **eigen** foto's (niet gebruikt bij het trainen) in `testfotos/`, per land, bij daglicht.
2. Maak `testfotos/labels.csv` aan zoals `testfotos/labels.voorbeeld.csv` (bestand, kenteken, land, omstandigheid).
3. `python evaluate.py` → rapport in `rapporten/` met **% correct per land (doel ≥ 95%)** en **tijd (doel ≤ 3 s)**.

---

## Regels (gasten)
| Situatie | Resultaat |
|---|---|
| Kenteken hoort bij een gast, en vandaag ligt tussen aankomst en vertrek (inclusief de vertrekdag) | **OPEN** (ook als de gast even weg was en terugkomt) |
| Buiten de verblijfsperiode, onbekend kenteken, onleesbaar of te onzeker | **INTERCOM** |
| Vertrekdag voorbij | Kenteken binnen 24 uur verwijderd (de service `opruimen` draait elk uur) |
| Verkeerd kenteken ingevoerd | Alleen de receptie kan het wijzigen |

Precies 1 kenteken per verblijf. Medewerkers en leveranciers vallen onder andere user stories.

## Database
Gebruikt de MySQL-database `groeneweide`. De tabellen worden **niet** aangepast.
- `bezoekers` (`bezoeker_id`, `naam`, `kenteken`, ...)
- `verblijven` (`verblijven_id`, `bezoeker_id`, `aankomstdatum`, `vertrekdatum`)
- `camerareg` (`camerareg_id`, `kenteken`, `tijdstip`, `gebeurtenis`). `gebeurtenis`: `A` = aankomst, `B` = vertrek.
  Er is geen uitgangscamera, dus deze app schrijft alleen `A`, en alleen als de slagboom opengaat.
  Bij intercom wordt niets opgeslagen.

Kentekens worden vergeleken zonder spaties/streepjes en in hoofdletters (`1-abc-123` = `1ABC123`).
De tabelstructuur staat in [database/](database/) (dumps van `groeneweide`, ongewijzigd).

---

# Stappenplan: testen in Docker

Dit stappenplan is voor iedereen, ook als je nog nooit iets met code hebt gedaan.
Doe de stappen **één voor één**, van boven naar beneden.

### Wat gaan we doen?
Stel je voor dat de computer een **speelgoedcamping** wordt:
- **Docker** is een grote doos waarin alles al klaarligt. Je hoeft zelf niets anders te installeren.
- **MySQL** is het **schrift van de receptie**: daarin staat welke gasten er zijn en met welke auto.
- **Het AI-model** is de **slimme camera**: die kijkt naar een foto van een auto en leest het kenteken.
- Daarna zegt de computer **"SLAGBOOM OPEN"** of **"meld u aan via de intercom"**.

### Woordjes die je tegenkomt
| Woord | Wat het betekent |
|---|---|
| **Terminal** | Een venster waarin je opdrachten typt. Op Windows heet het **PowerShell**. |
| **Opdracht** | Een regel tekst in een grijs vak, zoals `docker --version`. Die kopieer je, plak je in de terminal en dan druk je op **Enter**. |
| **Map** | Hetzelfde als een folder op je computer. |

> **Tip:** kopieer opdrachten altijd precies. Een spatie of een letter verschil maakt het al kapot.

---

## Stap 1: Docker installeren (eenmalig)

Kies **jouw** computer.

### 🪟 Windows
1. Ga naar https://www.docker.com/products/docker-desktop/
2. Klik op **Download for Windows**.
3. Dubbelklik op het gedownloade bestand en klik steeds op **OK / Next**.
   Laat het vinkje bij **"Use WSL 2"** aan staan.
4. Start je computer **opnieuw op** als daarom gevraagd wordt.
5. Open **Docker Desktop** via het Startmenu. Wacht tot je linksonder een **groen** bolletje of de tekst *"Engine running"* ziet.
6. Accepteer de voorwaarden. Een account maken mag je overslaan (**Skip**).

### 🍎 Mac
1. Klik linksboven op het **appeltje** → **Over deze Mac**. Kijk bij **Chip**:
   - staat er **Apple M1/M2/M3/M4**, dan kies je straks **Apple Silicon**;
   - staat er **Intel**, dan kies je straks **Intel chip**.
2. Ga naar https://www.docker.com/products/docker-desktop/ en download de juiste versie.
3. Open het gedownloade `.dmg`-bestand en sleep het **walvis-icoon** naar de map **Programma's**.
4. Open **Docker** vanuit Programma's. Klik op **Open** als je Mac vraagt of je het zeker weet.
5. Wacht tot de walvis bovenin je scherm stil staat (niet meer beweegt).

### 🐧 Linux (Ubuntu/Debian)
1. Open de **Terminal** (toetsen `Ctrl` + `Alt` + `T`).
2. Kopieer deze opdracht, plak hem in de terminal en druk op **Enter**. Vul je wachtwoord in als dat gevraagd wordt (je ziet geen tekens als je typt, dat is normaal):
   ```bash
   curl -fsSL https://get.docker.com | sudo sh
   ```
3. Geef jezelf toestemming om Docker te gebruiken:
   ```bash
   sudo usermod -aG docker $USER
   ```
4. **Log uit en log weer in** (of start de computer opnieuw op).

Andere Linux-versie? Volg https://docs.docker.com/engine/install/

### ✅ Controleren of het gelukt is (alle computers)
Open een terminal (zie stap 3 hoe) en typ:
```bash
docker --version
docker compose version
```
Zie je twee regels met versienummers? **Top, Docker werkt!**
Zie je een foutmelding? Kijk dan bij [Problemen oplossen](#problemen-oplossen).

---

## Stap 2: Het project downloaden (eenmalig)

**Makkelijkste manier: als ZIP-bestand**
1. Open het project in Azure DevOps → **Repos** → **Files**.
2. Kies bovenaan de branch **`AI-Model-Kentekenherkenning-Buitenland`**.
3. Klik rechtsboven op de **drie puntjes (⋮)** → **Download as Zip**.
4. **Pak het ZIP-bestand uit** (rechtermuisknop → *Alles uitpakken* op Windows, dubbelklikken op Mac/Linux).
5. Zet de uitgepakte map op een makkelijke plek, bijvoorbeeld je **Bureaublad**.

**Ken je Git al?** Dan kan het ook zo:
```bash
git clone <link-van-de-repo>
cd Hi-5
git checkout AI-Model-Kentekenherkenning-Buitenland
```

---

## Stap 3: Een terminal openen *in* de projectmap

Dit doe je **elke keer** als je gaat testen.

| Computer | Zo doe je het |
|---|---|
| 🪟 **Windows** | Open de projectmap in de Verkenner. Klik bovenin op de **adresbalk** (waar het pad staat), typ `powershell` en druk op **Enter**. |
| 🍎 **Mac** | Open **Terminal** (zoek met `Cmd` + `Spatie` op "Terminal"). Typ `cd ` (met een spatie erachter), **sleep de projectmap** in het venster en druk op **Enter**. |
| 🐧 **Linux** | Open de projectmap, klik met de **rechtermuisknop** in de map → **Open in Terminal**. |

Controleer of je op de goede plek bent: typ `ls` en druk op **Enter**. Je moet onder andere **`compose.yaml`** en **`README.md`** zien staan.

---

## Stap 4: Het instellingenbestand maken (eenmalig)

Het project heeft een bestand `.env` nodig met wachtwoorden. Er is een voorbeeld dat je kopieert.

| Computer | Opdracht |
|---|---|
| 🪟 Windows | `copy .env.example .env` |
| 🍎 Mac / 🐧 Linux | `cp .env.example .env` |

**Wachtwoorden invullen.** Open het bestand `.env`:

| Computer | Opdracht |
|---|---|
| 🪟 Windows | `notepad .env` |
| 🍎 Mac | `open -e .env` |
| 🐧 Linux | `nano .env` (opslaan: `Ctrl`+`O`, `Enter`, sluiten: `Ctrl`+`X`) |

Verander deze twee regels in een **eigen wachtwoord** (zonder spaties), bijvoorbeeld:
```
DB_PASSWORD=Kamperen2026
MYSQL_ROOT_PASSWORD=Receptie2026
```
Sla het bestand op en sluit het. **Laat `DB_HOST=db` staan.**

---

## Stap 5: Het AI-model neerzetten

De slimme camera heeft een **"brein"** nodig: het bestand **`best.pt`**.
Dit bestand staat **niet** in het project (het is te groot).

1. Vraag **`best.pt`** aan het team (of train het zelf, zie [Trainen](#trainen-yolo)).
2. Zet het bestand in de map **`models`** in de projectmap.

Daarna moet dit bestaan: `models/best.pt`

---

## Stap 6: De database (het schrift van de receptie) starten

Typ in de terminal:
```bash
docker compose --profile test up -d db
```
De eerste keer downloadt Docker MySQL. Dat duurt **1 tot 5 minuten**. Wacht tot je je terminal weer kunt gebruiken.

Controleer of hij draait:
```bash
docker compose --profile test ps
```
Bij `db` moet **`healthy`** staan. Staat er `starting`? Wacht 30 seconden en probeer het opnieuw.

De database heeft nu dezelfde tabellen als `groeneweide`, maar is nog **leeg**.

---

## Stap 7: De app bouwen (eenmalig, duurt lang)

```bash
docker compose build app
```
⏳ Dit kan **10 tot 30 minuten** duren. Haal rustig wat te drinken. Het is klaar als je weer kunt typen.
Zie je aan het eind geen rode `ERROR`? Dan is het gelukt.

---

## Stap 8: Een testgast inschrijven

We schrijven een gast in, net als de receptie. Gebruik het **kenteken dat op jouw testfoto staat**.

Voorbeeld: een Duitse auto met kenteken `M-AB 1234` die vandaag aankomt en over 3 dagen vertrekt:
```bash
docker compose run --rm app python -m kenteken.testgast --kenteken "M-AB 1234"
```
Je ziet: `Testgast toegevoegd: bezoeker 1, kenteken MAB1234, ...`

Andere datums kiezen kan ook (jaar-maand-dag):
```bash
docker compose run --rm app python -m kenteken.testgast --kenteken "1-ABC-123" --aankomst 2026-12-01 --vertrek 2026-12-05
```

Wie staat er in het schrift? Bekijk het zo:
```bash
docker compose run --rm app python -m kenteken.receptie lijst
```

---

## Stap 9: Een foto testen 📸

1. Zoek een **duidelijke foto** van een auto met een buitenlands kenteken (België, Duitsland of Frankrijk), van voren of van achteren, bij daglicht.
2. Zet de foto in de map **`testfotos`** en geef hem een simpele naam zonder spaties, bijvoorbeeld `duits.jpg`.
3. Typ:
   ```bash
   docker compose run --rm app python -m kenteken.herken testfotos/duits.jpg
   ```
   De eerste keer worden de leesmodellen gedownload. Dat duurt even.

**Wat zie je?**
```
OCR-tekst       : M AB 1234
Kenteken        : MAB1234  |  Land: D
Betrouwbaarheid : 0.95 (drempel 0.80)
Verwerkingstijd : 0.84 s (max 3 s)
Verblijf        : bezoeker 1 Testgast (2026-11-30 t/m 2026-12-03)

>>> SLAGBOOM OPEN
```
- **`SLAGBOOM OPEN`**: de camera heeft de gast herkend. 🎉
- **`SLAGBOOM DICHT - meld u aan via de intercom`**: niet herkend, of de gast mag nu niet naar binnen. Tussen haakjes staat **waarom**.

---

## Stap 10: Alle situaties uitproberen

Gebruik steeds dezelfde foto (`testfotos/duits.jpg`, met een gast ingeschreven zoals in stap 8).
Met `--datum` doe je alsof het een andere dag is.

| # | Wat test je? | Opdracht | Wat moet je zien? |
|---|---|---|---|
| 1 | Gast komt aan | `docker compose run --rm app python -m kenteken.herken testfotos/duits.jpg` | `SLAGBOOM OPEN` |
| 2 | Gast komt terug op een latere dag in het verblijf | `... herken testfotos/duits.jpg --datum` *(datum tussen aankomst en vertrek)* | `SLAGBOOM OPEN` |
| 3 | Gast komt **te vroeg** | `... herken testfotos/duits.jpg --datum` *(dag vóór aankomst)* | intercom *(buiten reserveringsperiode)* |
| 4 | Gast komt **na vertrek** | `... herken testfotos/duits.jpg --datum` *(dag ná vertrek)* | intercom |
| 5 | Auto **zonder** inschrijving | Foto van een ander kenteken | intercom *(geen reservering)* |
| 6 | **Onleesbare** foto | Wazige foto of foto zonder auto | intercom *(niet herkend)* |
| 7 | Verkeerd kenteken verbeteren (receptie) | `docker compose run --rm app python -m kenteken.receptie wijzig-kenteken --bezoeker 1 --kenteken "M-AB 1235" --land D` | `Kenteken ... gewijzigd` |

*`...` = `docker compose run --rm app python -m kenteken.herken`. Een datum schrijf je zo: `--datum 2026-12-02`.*

---

## Stap 11: Kijken wat er is opgeslagen (camerareg)

Elke keer dat de slagboom opengaat, komt er een regel bij in `camerareg`.
```bash
docker compose --profile test exec db mysql -u kenteken -p groeneweide -e "SELECT * FROM camerareg;"
```
Typ je **`DB_PASSWORD`** uit stap 4 en druk op **Enter** (je ziet de tekens niet, dat is normaal).
Je ziet nu regels met het kenteken, de tijd en `A` (= aankomst).

---

## Stap 12: Testen of kentekens worden verwijderd (privacy/AVG)

Na de vertrekdag moet het kenteken weg zijn. We doen alsof het een dag **na** de vertrekdatum is:
```bash
docker compose run --rm app python -m kenteken.opruimen --datum 2026-12-10
```
*(kies een datum ná de vertrekdatum van je testgast)*

Je ziet: `1 kenteken(s) verwijderd.` Controleer het:
```bash
docker compose run --rm app python -m kenteken.receptie lijst
```
Bij de gast staat nu **`(verwijderd)`**. ✅

In het echt doet de service `opruimen` dit **elk uur vanzelf**. Aanzetten:
```bash
docker compose up -d opruimen
```

---

## Stap 13: Automatische tests (zonder foto of database)

```bash
docker compose run --rm app pytest -q
```
Je moet iets zien als **`63 passed`**. Alles groen = de beslisregels kloppen.

---

## Stap 14: Live testen met een camera 🎥

Nu gebruiken we een **echte camera** in plaats van een foto.

> **Waarom niet in Docker?** Docker kan op Windows en Mac niet bij je webcam.
> Daarom draait dit stukje gewoon op je eigen computer. De database (stap 6) blijft wél in Docker draaien.

Je hebt nodig: stap 4 (`.env`), stap 5 (`models/best.pt`), stap 6 (database draait) en stap 8 (testgast ingeschreven).

### 14a. Python installeren (eenmalig)
Je hebt **Python 3.11** nodig (nieuwere versies werken nog niet met alle AI-onderdelen).

| Computer | Zo doe je het |
|---|---|
| 🪟 Windows | Ga naar https://www.python.org/downloads/ → zoek **Python 3.11** → download de **Windows installer (64-bit)**. Zet bij het installeren een vinkje bij **"Add python.exe to PATH"**. |
| 🍎 Mac | Ga naar https://www.python.org/downloads/ → zoek **Python 3.11** → download de **macOS installer** en dubbelklik erop. |
| 🐧 Linux | `sudo apt install python3 python3-venv python3-pip` (Python 3.10 t/m 3.12 is goed) |

### 14b. Een eigen Python-omgeving maken (eenmalig)
Open een terminal in de projectmap (stap 3) en typ deze opdrachten één voor één:

**🪟 Windows (PowerShell)**
```powershell
py -3.11 -m venv .venv
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e .
```
*(bij de tweede opdracht type je `J` of `Y` en druk je op Enter)*

**🍎 Mac**
```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

**🐧 Linux**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```
⏳ Het installeren duurt **5 tot 15 minuten**. Als het goed is, staat er daarna **`(.venv)`** vooraan in je terminal.

### 14c. Elke keer als je met de camera wilt testen
1. Open een terminal in de projectmap (stap 3).
2. Zet de Python-omgeving aan:
   - 🪟 Windows: `.venv\Scripts\Activate.ps1`
   - 🍎 Mac / 🐧 Linux: `source .venv/bin/activate`
3. Zorg dat de database draait: `docker compose --profile test up -d db`

### 14d. Kijken welke camera's er zijn
```bash
python -m kenteken.camera --lijst
```
Je ziet bijvoorbeeld:
```
Camera 0: 1280x720
Camera 1: 1920x1080
```
Meestal is **0** de ingebouwde webcam en **1** een losse USB-camera of je telefoon.

### 14e. De camera starten
Kies het nummer van de camera die je wilt gebruiken, bijvoorbeeld camera 1:
```bash
python -m kenteken.camera --camera 1
```
Er gaat een venster open met het camerabeeld. Bovenin zie je een balk:

| Balk | Betekenis |
|---|---|
| ⬛ **Wachten op auto...** | Er is geen kenteken in beeld |
| 🟨 **Kenteken lezen...** | Kenteken gevonden (geel kader), de camera leest het een paar keer om zeker te zijn |
| 🟩 **SLAGBOOM OPEN** | Gast herkend en welkom |
| 🟥 **INTERCOM** | Niet herkend of geen geldig verblijf. Erachter staat waarom. |

**Stoppen:** klik op het camerabeeld en druk op **Q**.

> **Tip: je hebt geen echte auto nodig!**
> Zoek op je telefoon een foto van een buitenlands kenteken op, of print er een, en **houd die voor de camera**.
> Schrijf eerst een testgast in met hetzelfde kenteken (stap 8).

**Telefoon als camera gebruiken?** Dat kan met een app zoals **DroidCam** of **Iriun** (Android/iPhone), of op een Mac met **Continuity Camera** (iPhone). Je telefoon verschijnt dan als extra camera in `--lijst`.

**Van webcam naar IP-camera.** Test eerst met een webcam. Voor de echte slagboom gebruik je later dezelfde opdracht, maar met het adres van de IP-camera in plaats van een nummer (het adres staat in de handleiding van de camera):
```bash
python -m kenteken.camera --camera "rtsp://gebruiker:wachtwoord@192.168.1.20/stream"
```

---

## Stap 15: Stoppen en opruimen

| Wat wil je? | Opdracht |
|---|---|
| Alles stoppen (gegevens blijven bewaard) | `docker compose --profile test stop` |
| Later weer verder | `docker compose --profile test up -d db` |
| **Alles wissen** en opnieuw beginnen met een lege database | `docker compose --profile test down -v` |

---

## Problemen oplossen

| Probleem | Oplossing |
|---|---|
| `docker: command not found` / `docker wordt niet herkend` | Docker is niet (goed) geïnstalleerd. Doe stap 1 opnieuw en start de computer opnieuw op. |
| `Cannot connect to the Docker daemon` / `error during connect` | **Docker Desktop staat niet aan.** Open Docker Desktop en wacht tot het groen is. Linux: `sudo systemctl start docker`. |
| `permission denied` (Linux) | Je bent na stap 1.3 niet uit- en ingelogd. Doe dat alsnog. |
| `no configuration file provided` | Je terminal staat niet in de projectmap. Doe stap 3 opnieuw. |
| `YOLO-model niet gevonden` | `models/best.pt` ontbreekt. Doe stap 5. |
| `Kan afbeelding niet openen` | De naam van de foto klopt niet. Controleer de naam en gebruik `testfotos/naam.jpg` (zonder spaties). |
| `Can't connect to MySQL server` / `Unknown MySQL server host 'db'` | De database draait niet. Doe stap 6 en wacht tot hij `healthy` is. |
| `Access denied for user` | Het wachtwoord in `.env` is veranderd nadat de database al gemaakt was. Wis alles met `docker compose --profile test down -v` en start opnieuw vanaf stap 6. |
| `port is already allocated` | Poort 3307 is bezet. Verander in `.env` de regel `DB_POORT_HOST=3307` in `DB_POORT_HOST=3308`. |
| Mac met Apple-chip is traag | Normaal: de app draait daar via een vertaallaag. De 3-secondenmeting doe je op een Windows- of Linux-pc. |
| `Camera '0' kan niet geopend worden` | Kijk met `--lijst` welke nummers er zijn. Sluit andere programma's die de camera gebruiken (Teams, Zoom, de Camera-app). |
| Mac: zwart beeld of geen camera | Geef Terminal toegang: **Systeeminstellingen → Privacy en beveiliging → Camera** → zet **Terminal** aan. Start Terminal daarna opnieuw. |
| Windows: `Activate.ps1 kan niet worden geladen` | Typ eerst `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` en kies `J`/`Y`. |
| `py` of `python3.11` wordt niet herkend | Python 3.11 is niet (goed) geïnstalleerd. Doe stap 14a opnieuw (Windows: vinkje **Add to PATH**). |
| Camera staat lang op "Kenteken lezen..." en geeft dan INTERCOM | Houd het kenteken **stil, recht en dichterbij**, met genoeg licht. |
| Altijd `intercom`, terwijl de gast is ingeschreven | Kijk wat er bij *OCR-tekst* staat. Is dat anders dan het kenteken van de testgast? Dan heeft de camera het verkeerd gelezen. Probeer een scherpere foto. |

---

# Voor ontwikkelaars

## Eigen MySQL op je pc gebruiken (in plaats van de test-database)
Zet in `.env`: `DB_HOST=host.docker.internal` en vul de gegevens van je eigen `groeneweide` in.
De MySQL-gebruiker moet vanuit Docker mogen verbinden (dus niet alleen `'user'@'localhost'`) en heeft
`SELECT` op `bezoekers` en `verblijven`, `UPDATE` op `bezoekers`, en `SELECT`/`INSERT`/`UPDATE` op `camerareg` nodig.

## Trainen (YOLO)
Train op een GPU (eigen pc met NVIDIA of **Google Colab**). De Docker-image is alleen voor CPU.

**Makkelijkst: Google Colab (gratis GPU, niets installeren).** Ga naar https://colab.research.google.com → **Bestand → Notebook uploaden** → kies [colab/train_kenteken.ipynb](colab/train_kenteken.ipynb) en volg de stappen in het notebook. Aan het eind download je `best.pt` en zet je die in `models/`.

Of op je eigen pc met een NVIDIA-kaart:

1. Download een gelabelde Europese kentekendataset van [Roboflow Universe](https://universe.roboflow.com) in **YOLO-formaat** en zet die in `data/` (of gebruik de `data.yaml` van Roboflow).
2. Train:
   ```bash
   pip install ultralytics
   python train.py --data data/data.yaml --epochs 150 --device 0
   ```
3. Het beste model komt in `models/best.pt`.

Klassen: `license_plate` (verplicht) en `eu_band` (optioneel; zonder deze klasse wordt de blauwe strook via kleur gevonden).

### Meerdere datasets samenvoegen
Download datasets van Roboflow (formaat YOLOv11) in `data/roboflow/` en voeg ze samen tot één dataset met één klasse `license_plate`:
```bash
python samenvoegen.py data/roboflow/License-plate-1 data/roboflow/dataset2/Licence-plate-1 \
    data/roboflow/belgisch/belgian-3 data/roboflow/belgisch2/belgianplates-1 \
    data/roboflow/frans/plaque-immatriculation-1 \
    data/roboflow/frankrijk/French-License-Plate-Recognition-2 \
    --negeer-klasse LOC --negeer-klasse 07617-102-42
python train.py --data data/samengevoegd/data.yaml --model models/startmodel.pt --epochs 30
```
`--negeer-klasse` = labels die geen kenteken zijn. Gebruikte datasets (Roboflow Universe, licentie **CC BY 4.0**):
`detection-yn4e4/license-plate-k9ynp` (DE/PL), `ensam-lhha5/licence-plate-szauv` (gemengd),
`new-workspace-mpkse/belgian` (BE), `ruben-schuddinck-student-pxl-be/belgianplates` (BE), `geekblads-workspace/french-license-plate-recognition` (FR),
`yacine/plaque-immatriculation` (Algerije, alleen voor detectie).

## Kwaliteitscriteria meten (≥ 95% bij daglicht, ≤ 3 s)
1. Zet echte testfoto's in `testfotos/` (niet gebruikt bij het trainen).
2. Maak `testfotos/labels.csv` aan volgens `testfotos/labels.voorbeeld.csv`.
3. Draai:
   ```bash
   docker compose run --rm app python evaluate.py
   ```
   Het testrapport komt in `rapporten/`.

## Projectstructuur
```
compose.yaml, Dockerfile     app + opruimtaak (+ test-database met profiel 'test')
database/                    tabelstructuur groeneweide (ongewijzigd, voor de test-database)
src/kenteken/
  herken.py                  foto → OPEN/INTERCOM (prototype slagboom)
  pipeline.py                YOLO + OCR + landcode
  detectie.py                YOLO
  ocr.py                     PaddleOCR
  voorbewerking.py           uitsnijden, blauwe stroken, contrast
  landcode.py                normaliseren, formaat per land, OCR-correcties
  beslissing.py              beslisregels slagboom
  database.py                MySQL groeneweide: verblijven, camerareg, kenteken wijzigen, opruimen
  receptie.py, opruimen.py   beheer-scripts
  testgast.py                alleen voor testen: testgast inschrijven
  camera.py                  live testen met webcam / IP-camera (buiten Docker)
  website.py                 website + beheer (website.bat), gekoppeld aan de database
  reserveringen.py           reserveringen van de website in bezoekers/verblijven
  live.py                    camera meldt live aan het beheer wat hij ziet
  stemmen.py                 stemmen over meerdere camerabeelden
train.py, evaluate.py        trainen en kwaliteitscriteria meten
tests/                       unit-tests
```

## Let op
- **Licentie:** Ultralytics YOLO valt onder AGPL-3.0. Voor een schoolprototype is dat geen probleem; bij commercieel gebruik is een licentie nodig.
- **AVG:** testfoto's en trainingsdata bevatten kentekens. Ze staan in `.gitignore` en horen niet in git.

## Documentatie
- Docker Desktop: https://docs.docker.com/desktop/
- Ultralytics YOLO: https://docs.ultralytics.com
- PaddleOCR: https://github.com/PaddlePaddle/PaddleOCR
- Roboflow Universe: https://universe.roboflow.com
- AVG artikel 5: https://gdpr-info.eu/art-5-gdpr/

## Independent emergency-vehicle AI

The emergency-vehicle detector is a separate YOLO model. It does not import the
plate-recognition pipeline or load `models/best.pt`; its weights are stored as
`models/emergency_vehicle_best.pt`. The two systems are intentionally not
combined until this detector has been trained and validated on its own.

The emergency dataset uses four mutually exclusive YOLO classes:
`ambulance`, `politie`, `brandweer`, and `voertuig` (ordinary, non-emergency
vehicles). The class label is recorded in each image's YOLO label file, not in
the image folder name. Put images and YOLO-format labels in separate `train`,
`val`, and held-out `test` splits under `data/emergency_vehicles/`. Class IDs
in every label must match the order in `data/emergency_vehicles.yaml`.

The expected layout is:
```
data/emergency_vehicles/
  images/{train,val,test}/
  labels/{train,val,test}/
```
Each image must have a matching `.txt` label file with one YOLO row per
object: `class_id x_center y_center width height`, using normalized
coordinates. Use class IDs `0` ambulance, `1` politie, `2` brandweer, and `3`
ordinary voertuig. Split by recording/source where possible so frames from
the same video do not leak across train, validation, and test sets. Include
varied viewpoints, distances, lighting, and backgrounds for each class.
For emergency classes, label the whole vehicle consistently. The detector
learns the combination of vehicle shape, livery, decals, and colors from these
examples; provide varied examples of each class and keep train/val/test photos
from the same source together. Training uses only mild hue, saturation, and
brightness augmentation so distinctive livery colors are not heavily altered.

Start the local annotation and testing website from the project folder:
```powershell
.\.venv\Scripts\python.exe -m emergency_vehicle.web
```
It opens at `http://127.0.0.1:8765`. Choose a split and a default class, then
suggest boxes for the whole split or the current image. Suggestions are saved
as separate drafts and shown in the gallery with their boxes and classes.
For dataset imports, choose a vehicle class, select images or a folder, check
for duplicates, and import the ready images. Large selections are processed in
batches; each image must be 20 MiB or smaller. Files that fail to check or
import remain listed with an error so they can be retried.
Images with no detections are marked so you can open them and draw missing
boxes. Review and correct images individually, then select only the images
you have inspected and approve them in bulk. Existing YOLO labels are not
replaced unless you explicitly enable the overwrite option. Drafts remain
separate under `labels/.drafts/` until approval; approved labels are saved as
YOLO `.txt` files in the matching split. The progress panel reports approved
and draft boxes by class. Invalid existing labels are flagged and left
untouched until you correct and explicitly overwrite them. Shortcuts: `Ctrl+S`
saves a draft, `S` skips to the next image, and the left/right arrows navigate.

The test tab can run pretrained YOLO11 on images; it finds common vehicle
types but does not recognize emergency markings. The app does not start
training. The old LabelImg desktop tool crashed on mouse-wheel scrolling
because it passed a fractional scroll value to Qt's integer-only scrollbar
API; use this local browser app instead.

Run a short training smoke test without replacing the emergency model weights:
```bash
python train_emergency_vehicle.py --data data/emergency_vehicles.yaml --epochs 5 --batch 8 --device cpu --output runs/emergency_vehicle/smoke_test.pt
```
The normal prototype defaults to 20 epochs and early-stopping patience 5.
Do not treat smoke-test weights trained only on regular vehicles as emergency
recognition. After adding reviewed emergency-vehicle labels, fine-tune the
pretrained YOLO11 weights and evaluate on the held-out test split. To continue
from an existing emergency-vehicle model, keep the same class IDs and use:
```bash
python train_emergency_vehicle.py --data data/emergency_vehicles.yaml --pretrained models/emergency_vehicle_best.pt --epochs 20 --patience 5 --device 0
```

Evaluate the independently trained weights on the held-out test split:
```bash
python evaluate_emergency_vehicle.py --split test
```
The metrics and per-class mAP report are saved under
`rapporten/emergency_vehicle/`. For live camera testing, start only this model:
```bash
python -m emergency_vehicle.camera --camera 0
```
For smaller or distant vehicles, try a larger inference image size. Test-time
augmentation can also improve recognition in some cases, at the cost of speed:
```bash
python -m emergency_vehicle.camera --camera 0 --image-size 960 --augment
```
It reuses the same `kenteken.videobron.Videobron` capture component as the
license-plate camera, which tries platform-specific camera backends, keeps a
fresh BGR frame available, and reconnects after stream interruptions. The
emergency detector passes the full OpenCV BGR frame directly to YOLO, matching
the plate detector's frame input; plate-only crop, color-strip, and OCR
preprocessing is not applied. Neither the plate model nor plate OCR, database,
or camera decision pipeline is started.
