# Boerencamping De Groene Weide – boekingssysteem

Project 4 · OpenICT · team **Hi-5**

Website voor de boerencamping van Boer Bert. Gasten bekijken hier informatie over de camping, checken de beschikbaarheid en reserveren een plek. Bert (de beheerder) ziet alle reserveringen in één overzicht.

## Gegevens uit de projectbeschrijving

| Onderwerp | Waarde |
|---|---|
| Plekken | 60: 40 tent of caravan (kampeerveld), 12 camper (camperveld), 8 safaritenten (achterste veld) |
| Seizoen | Het hele jaar open. Alleen 1 april t/m 31 oktober kan weer aan met `ALLEEN_IN_SEIZOEN = true`. |
| Terrein | 5 hectare, buitengebied, 4 km van het dorp |
| Faciliteiten | Sanitairgebouw (12 douches, 14 toiletten), wasruimte, buitenzwembad, speelweide, winkeltje, kantine in de oude melkstal |

Zelf ingevuld omdat de casus het niet noemt: de prijzen, het adres (Weideweg 12), de openingstijden van de receptie en dat de safaritenten op het achterste veld staan.

## Pagina's

| Pagina | User story |
|---|---|
| `index.html` | 189294 – Voorpagina Groene Weide (homepage, navigatie, footer, knop "Reserveer nu") |
| `beschikbaarheid.html` | 189306 – Beschikbaarheid checken (datumkiezer, vrije en bezette verblijven) |
| `reserveren.html` | 189307 – Reserveringspagina (formulier, kenteken, veldcontrole, totaalprijs) |
| `bevestiging.html` | 189309 – Bevestiging van de boeking |
| `admin.html` | 189310 – Overzicht voor Bert (inloggen, tabel, zoekbalk, kentekenoverzicht) |
| `fotos.html` | Bronvermelding van de foto's |

## Koppeling met de camera bij de slagboom

```
reserveren.html ──► database groeneweide (bezoekers + verblijven) ◄── camera: kenteken bekend en verblijf loopt?
                                                                       │  ja  → SLAGBOOM OPEN + regel in camerareg
admin.html ◄── reserveringen + camerareg + live meldingen van de camera ◄┘  nee → INTERCOM
```

- Een reservering op de website komt in de tabellen `bezoekers` (naam, kenteken, telefoon, e-mail) en `verblijven` (aankomst, vertrek). Daar kijkt de camera in. Van aankomst t/m de vertrekdag gaat de slagboom voor dat kenteken vanzelf open.
- Beheer laat echte gegevens uit de database zien: alle verblijven, wanneer de auto binnenkwam (`camerareg`) en live of de camera aan staat en wat hij ziet (ook auto's die naar de intercom moesten; die worden niet opgeslagen).
- Kentekens uit Nederland, België, Duitsland, Frankrijk en andere landen kunnen worden ingevoerd. Het formaat wordt per land gecontroleerd, op dezelfde manier als de camera dat doet.

## Starten

Je hebt de database en de Python-omgeving nodig (zie `README Kenteken Herkenning.md`, stap 4, 6 en 14b).

1. Database starten (`docker compose --profile test up -d db`, of je eigen MySQL met de gegevens in `.env`).
2. Website starten: dubbelklik op `website.bat` (Mac/Linux: `./website.sh`). De browser opent op **http://localhost:8000**.
3. Camera starten in een tweede venster: `camera.bat`. Het beheer ziet dan meteen dat de camera aan staat.

Inloggen bij Beheer: gebruikersnaam en wachtwoord uit `.env` (`BEHEER_GEBRUIKER`, `BEHEER_WACHTWOORD`). Staat daar niets, dan is het `bert` / `groeneweide`.

Alleen `index.html` openen (zonder server) gaat ook, maar dan werken beschikbaarheid, reserveren en beheer niet.

## Techniek

- HTML, CSS en JavaScript, zonder framework
- Server: `src/kenteken/website.py` (Python, alleen de standaardbibliotheek en PyMySQL). Database-queries in `src/kenteken/reserveringen.py`.
- De server controleert alle invoer opnieuw en rekent de prijs zelf na.
- Verblijven, prijzen en het seizoen staan bovenaan `js/app.js` en in `src/kenteken/reserveringen.py` (gelijk houden).
- Foto's staan in `img/` en komen van Wikimedia Commons, onder vrije licenties (CC BY, CC BY-SA, CC0). Auteurs en licenties staan in `fotos.html` en `img/CREDITS.json`.

## Bekende beperkingen

- De database heeft geen kolommen voor verblijftype, aantal personen, prijs en opmerking. Die staan wel op de bevestiging, maar worden niet opgeslagen.
- Beschikbaarheid telt daarom alle 60 plekken samen, niet per type verblijf.
- `telefoon_nummer` is een getal (INT): de 0 vooraan valt weg (het beheer zet hem er weer voor) en lange buitenlandse nummers passen er niet in.
- Het boekingsnummer is `GW-` + het bezoekernummer.
- Er wordt geen echte bevestigingsmail verstuurd.
- De server draait standaard alleen op deze computer (`127.0.0.1`).
