# Boerencamping De Groene Weide – boekingssysteem

Project 4 · OpenICT · team **Hi-5**

Website voor de boerencamping van Boer Bert. Gasten bekijken hier informatie over de camping, checken de beschikbaarheid en reserveren een plek. Bert (de beheerder) ziet alle reserveringen in één overzicht.

## Gegevens uit de projectbeschrijving

| Onderwerp | Waarde |
|---|---|
| Plekken | 60: 40 tent of caravan (kampeerveld), 12 camper (camperveld), 8 safaritenten (achterste veld) |
| Seizoen | 1 april t/m 31 oktober. Buiten het seizoen kun je niet boeken. |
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

## Starten

Er is niets te installeren. Open `index.html` in de browser.

Inloggen bij Beheer: gebruikersnaam `bert`, wachtwoord `groeneweide`.

## Techniek

- HTML, CSS en JavaScript, zonder framework
- Reserveringen worden opgeslagen in `localStorage` van de browser. Bij het eerste bezoek worden voorbeeldreserveringen aangemaakt.
- Verblijven, prijzen en het seizoen staan bovenaan `js/app.js`
- Foto's staan in `img/` en komen van Wikimedia Commons, onder vrije licenties (CC BY, CC BY-SA, CC0). Auteurs en licenties staan in `fotos.html` en `img/CREDITS.json`.

## Bekende beperkingen

- Het inloggen gebeurt alleen in de browser. Dat is voor een demo, niet voor echt gebruik.
- Er wordt geen echte bevestigingsmail verstuurd.
- Reserveringen staan per browser opgeslagen en niet op een centrale server.
