"""TESTVERSIE - wordt later vervangen door een betere versie en dan verwijderd.

Overzichtsportaal voor de beheerder (Boer Bert): wie is er bij de slagboom
binnengekomen, wie wordt nog verwacht, en alle passages van een dag.

Leest alleen uit de database 'groeneweide' (bezoekers, verblijven, camerareg).
Draait alleen op deze computer (AVG: kentekens zijn persoonsgegevens).

    python -m kenteken.overzicht            -> opent http://localhost:8080
    python -m kenteken.overzicht --poort 8081
"""
from __future__ import annotations

import argparse
import html
import sys
import webbrowser
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from kenteken.database import overzicht, verbinding

VERVERS_S = 30  # pagina ververst zichzelf elke 30 seconden

_STIJL = """
:root { --groen:#1f7a3a; --groen-licht:#e7f4ea; --oranje:#b45309; --oranje-licht:#fdf0e1;
        --grijs:#5b6470; --lijn:#dde2e7; --achtergrond:#f5f7f9; --tekst:#1d2329; }
* { box-sizing: border-box; }
body { margin:0; font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
       background: var(--achtergrond); color: var(--tekst); font-size: 17px; }
header { background: var(--groen); color: white; padding: 18px 24px; }
header h1 { margin: 0; font-size: 24px; }
header p { margin: 4px 0 0; opacity: .85; font-size: 15px; }
main { max-width: 1100px; margin: 0 auto; padding: 20px 16px 40px; }
nav { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-bottom: 20px; }
nav a, nav button { background:white; border:1px solid var(--lijn); color:var(--tekst);
       padding:9px 14px; border-radius:8px; text-decoration:none; font-size:16px; cursor:pointer; }
nav a:hover, nav button:hover { border-color: var(--groen); }
nav input { padding:8px 10px; border:1px solid var(--lijn); border-radius:8px; font-size:16px; }
nav .dag { font-weight:600; font-size:19px; margin-right:auto; }
.tegels { display:grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap:12px; margin-bottom: 24px; }
.tegel { background:white; border:1px solid var(--lijn); border-radius:12px; padding:16px 18px; }
.tegel .getal { font-size: 40px; font-weight: 700; line-height: 1.1; }
.tegel .label { color: var(--grijs); }
.tegel.groen .getal { color: var(--groen); }
.tegel.oranje .getal { color: var(--oranje); }
section { background:white; border:1px solid var(--lijn); border-radius:12px; padding: 4px 0 8px; margin-bottom: 20px; }
section h2 { font-size: 19px; margin: 12px 18px; }
.tabel { overflow-x: auto; }
table { width:100%; border-collapse: collapse; }
th, td { text-align:left; padding: 10px 18px; border-top: 1px solid var(--lijn); white-space: nowrap; }
th { color: var(--grijs); font-weight: 600; font-size: 15px; }
.kenteken { font-family: Consolas, monospace; font-weight: 700; background:#fff8d6; border:1px solid #e5d58a;
            padding: 2px 8px; border-radius: 4px; letter-spacing: 1px; }
.badge { padding: 3px 10px; border-radius: 999px; font-size: 14px; font-weight: 600; }
.badge.binnen { background: var(--groen-licht); color: var(--groen); }
.badge.verwacht { background: var(--oranje-licht); color: var(--oranje); }
.leeg { color: var(--grijs); padding: 6px 18px 12px; }
.uitleg { color: var(--grijs); font-size: 14px; }
.fout { background:#fde8e8; border:1px solid #f5b5b5; color:#8a1c1c; padding:16px; border-radius:12px; }
"""


def _e(waarde) -> str:
    return html.escape("" if waarde is None else str(waarde))


def _datum(d) -> str:
    return d.strftime("%d-%m-%Y") if d else "-"


def _tijd(t) -> str:
    return t.strftime("%H:%M") if t else "-"


def _dagnaam(dag: date, vandaag: date) -> str:
    namen = ["maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag"]
    tekst = f"{namen[dag.weekday()]} {_datum(dag)}"
    if dag == vandaag:
        return f"Vandaag, {tekst}"
    if dag == vandaag - timedelta(days=1):
        return f"Gisteren, {tekst}"
    return tekst.capitalize()


def _tabel(koppen: list[str], rijen: list[str], leeg: str) -> str:
    if not rijen:
        return f'<p class="leeg">{_e(leeg)}</p>'
    kop = "".join(f"<th>{_e(k)}</th>" for k in koppen)
    return f'<div class="tabel"><table><thead><tr>{kop}</tr></thead><tbody>{"".join(rijen)}</tbody></table></div>'


def _kenteken(k) -> str:
    return f'<span class="kenteken">{_e(k)}</span>' if k else "-"


def maak_pagina(gegevens: dict, dag: date, vandaag: date) -> str:
    aanwezig, verwacht, passages = gegevens["aanwezig"], gegevens["verwacht"], gegevens["passages"]
    aankomsten_vandaag = [p for p in passages if p.get("gebeurtenis") == "A"]

    rijen_aanwezig = [
        "<tr>"
        f"<td>{_e(v['naam'])}</td><td>{_kenteken(v['kenteken'])}</td>"
        f"<td>{_datum(v['eerste_aankomst'])} {_tijd(v['eerste_aankomst'])}</td>"
        f"<td>{_datum(v['laatste_passage'])} {_tijd(v['laatste_passage'])}</td>"
        f"<td>{_datum(v['aankomstdatum'])} t/m {_datum(v['vertrekdatum'])}</td>"
        '<td><span class="badge binnen">Binnen</span></td>'
        "</tr>"
        for v in aanwezig
    ]
    rijen_verwacht = [
        "<tr>"
        f"<td>{_e(v['naam'])}</td><td>{_kenteken(v['kenteken'])}</td>"
        f"<td>{_datum(v['aankomstdatum'])} t/m {_datum(v['vertrekdatum'])}</td>"
        '<td><span class="badge verwacht">Nog niet binnen</span></td>'
        "</tr>"
        for v in verwacht
    ]
    rijen_passages = [
        "<tr>"
        f"<td>{_tijd(p['tijdstip'])}</td><td>{_kenteken(p['kenteken'])}</td>"
        f"<td>{_e(p['naam']) if p.get('naam') else '<span class=uitleg>onbekend</span>'}</td>"
        f"<td>{'Aankomst' if p.get('gebeurtenis') == 'A' else 'Vertrek' if p.get('gebeurtenis') == 'B' else _e(p.get('gebeurtenis'))}</td>"
        "</tr>"
        for p in passages
    ]

    vorige, volgende = dag - timedelta(days=1), dag + timedelta(days=1)
    return f"""<!doctype html>
<html lang="nl"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="{VERVERS_S}">
<title>Slagboom-overzicht</title><style>{_STIJL}</style>
</head><body>
<header><h1>Slagboom-overzicht</h1>
<p>Gasten met een reservering die bij de slagboom zijn herkend. Ververst elke {VERVERS_S} seconden.</p></header>
<main>
<nav>
  <span class="dag">{_e(_dagnaam(dag, vandaag))}</span>
  <a href="/?datum={vorige.isoformat()}">&larr; Vorige dag</a>
  <a href="/">Vandaag</a>
  <a href="/?datum={volgende.isoformat()}">Volgende dag &rarr;</a>
  <form method="get" action="/" style="display:flex;gap:6px">
    <input type="date" name="datum" value="{dag.isoformat()}"><button type="submit">Toon</button>
  </form>
</nav>

<div class="tegels">
  <div class="tegel groen"><div class="getal">{len(aanwezig)}</div><div class="label">Op het terrein</div></div>
  <div class="tegel oranje"><div class="getal">{len(verwacht)}</div><div class="label">Nog niet binnengekomen</div></div>
  <div class="tegel"><div class="getal">{len(aankomsten_vandaag)}</div><div class="label">Aankomsten bij de slagboom deze dag</div></div>
</div>

<section><h2>Op het terrein</h2>
{_tabel(["Naam", "Kenteken", "Eerste aankomst", "Laatst gezien", "Verblijf", "Status"], rijen_aanwezig,
        "Nog niemand binnengekomen.")}
</section>

<section><h2>Nog niet binnengekomen</h2>
{_tabel(["Naam", "Kenteken", "Verblijf", "Status"], rijen_verwacht, "Iedereen met een reservering is binnen.")}
</section>

<section><h2>Alle passages bij de slagboom</h2>
{_tabel(["Tijd", "Kenteken", "Gast", "Gebeurtenis"], rijen_passages, "Geen passages op deze dag.")}
</section>

<p class="uitleg">Er is alleen een camera bij de ingang. "Op het terrein" betekent: tijdens het verblijf
binnengekomen. Of de gast het terrein even verlaten heeft, is niet bekend.
Kentekens worden binnen 24 uur na de vertrekdag automatisch verwijderd (AVG).</p>
</main></body></html>"""


def _foutpagina(melding: str) -> str:
    return f"""<!doctype html><html lang="nl"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="{VERVERS_S}"><title>Slagboom-overzicht</title><style>{_STIJL}</style></head>
<body><header><h1>Slagboom-overzicht</h1></header><main>
<div class="fout"><strong>De database is niet bereikbaar.</strong><br>{_e(melding)}<br><br>
Staat de database aan? (Docker Desktop starten en <code>docker compose --profile test up -d db</code>)</div>
</main></body></html>"""


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 (naam is vastgelegd door http.server)
        url = urlparse(self.path)
        if url.path != "/":
            self.send_error(404, "Pagina bestaat niet")
            return
        vandaag = date.today()
        try:
            dag = date.fromisoformat(parse_qs(url.query).get("datum", [""])[0])
        except ValueError:
            dag = vandaag
        try:
            with verbinding() as conn:
                pagina = maak_pagina(overzicht(conn, dag), dag, vandaag)
            status = 200
        except Exception as e:  # database uit: nette melding i.p.v. crash
            pagina, status = _foutpagina(str(e)), 503
        data = pagina.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):  # geen regel per bezoek in de terminal
        pass


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Overzichtsportaal slagboom voor de beheerder.")
    p.add_argument("--host", default="127.0.0.1",
                   help="127.0.0.1 = alleen deze computer (standaard). 0.0.0.0 = ook andere apparaten in het netwerk.")
    p.add_argument("--poort", type=int, default=8080)
    p.add_argument("--geen-browser", action="store_true", help="browser niet automatisch openen")
    args = p.parse_args(argv)

    server = ThreadingHTTPServer((args.host, args.poort), _Handler)
    adres = f"http://localhost:{args.poort}"
    print(f"Overzicht draait op {adres}  (stoppen: Ctrl + C)", flush=True)
    if not args.geen_browser:
        webbrowser.open(adres)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nGestopt.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
