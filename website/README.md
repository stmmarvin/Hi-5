# Camping De Groene Weide – boekingssysteem

Project 4 · OpenICT · team **Hi-5**

Website waarop gasten informatie over de camping bekijken, de beschikbaarheid checken en een verblijf reserveren. Bert (de beheerder) ziet alle reserveringen in één overzicht.

## Pagina's

| Pagina | User story |
|---|---|
| `index.html` | 189294 – Voorpagina Groene Weide (homepage, navigatie, footer, knop "Reserveer nu") |
| `beschikbaarheid.html` | 189306 – Beschikbaarheid checken (datumkiezer, vrije en bezette verblijven) |
| `reserveren.html` | 189307 – Reserveringspagina (formulier, kenteken, veldcontrole, totaalprijs) |
| `bevestiging.html` | 189309 – Bevestiging van de boeking |
| `admin.html` | 189310 – Overzicht voor Bert (inloggen, tabel, zoekbalk, kentekenoverzicht) |

## Starten

Er is niets te installeren. Open `index.html` in de browser.

Inloggen bij Beheer: gebruikersnaam `bert`, wachtwoord `groeneweide`.

## Techniek

- HTML, CSS en JavaScript, zonder framework
- Reserveringen worden opgeslagen in `localStorage` van de browser. Bij het eerste bezoek worden voorbeeldreserveringen aangemaakt.
- Verblijven en prijzen staan bovenaan `js/app.js`

## Bekende beperkingen

- Het inloggen gebeurt alleen in de browser. Dat is voor een demo, niet voor echt gebruik.
- Er wordt geen echte bevestigingsmail verstuurd.
- Reserveringen staan per browser opgeslagen en niet op een centrale server.
