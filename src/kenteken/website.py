"""Website van De Groene Weide, gekoppeld aan de database en de camera.

    python -m kenteken.website            -> opent http://localhost:8000
    python -m kenteken.website --poort 8001

- Levert de pagina's uit de map website/.
- Reserveren schrijft in 'bezoekers' + 'verblijven' (database groeneweide).
  Daar kijkt de camera bij de slagboom in, dus voor dat kenteken gaat de
  slagboom tijdens het verblijf vanzelf open.
- Beheer (na inloggen) toont de reserveringen, wie de camera heeft
  binnengelaten (camerareg) en live wat de camera nu ziet.

API (JSON):
    GET  /api/beschikbaarheid?aankomst=JJJJ-MM-DD&vertrek=JJJJ-MM-DD
    POST /api/reserveringen                 formulier van reserveren.html
    POST /api/login                         {gebruiker, wachtwoord} -> {token}
    POST /api/logout
    GET  /api/beheer/reserveringen          (ingelogd)
    GET  /api/beheer/slagboom?datum=...     (ingelogd) passages + live camera
    GET  /api/beheer/uitrijden?datum=...    (ingelogd) wie rijdt er uit (camerareg 'B')
    GET  /api/beheer/toegang                (ingelogd) vaste toegang (medewerkers e.d.)
    POST /api/beheer/toegang                (ingelogd) toevoegen, of wijzigen als er een id bij zit
    POST /api/beheer/toegang/verwijder      (ingelogd) {id}
    POST /api/camera                        alleen vanaf deze computer (kenteken.camera)
    POST /api/intercom                      
    GET /api/intercom/<id>
    GET /api/beheer/intercom
    POST /api/beheer/intercom/<id>
"""
from __future__ import annotations

import argparse
import hmac
import json
import mimetypes
import secrets
import sys
import threading
import time
import webbrowser
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from kenteken import config, reserveringen, toegang
from kenteken.database import verbinding
from kenteken.intercom import Intercom, TeVeelOproepen
from kenteken.live import CameraStatus

WEBSITE_MAP = Path(__file__).resolve().parents[2] / "website"
MAX_BODY = 20_000
SESSIE_DUUR_S = 12 * 3600

camera_status = CameraStatus()
intercom = Intercom()
_sessies: dict[str, float] = {}
_sessies_slot = threading.Lock()


def _nieuwe_sessie() -> str:
    token = secrets.token_urlsafe(32)
    with _sessies_slot:
        nu = time.time()
        for t in [t for t, tot in _sessies.items() if tot < nu]:
            del _sessies[t]
        _sessies[token] = nu + SESSIE_DUUR_S
    return token


def _sessie_geldig(token: str) -> bool:
    with _sessies_slot:
        tot = _sessies.get(token)
        return tot is not None and tot >= time.time()


def _klopt(invoer: str, verwacht: str) -> bool:
    return hmac.compare_digest(invoer.encode("utf-8"), verwacht.encode("utf-8"))


class DatabaseFout(Exception):
    pass


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


class _Handler(BaseHTTPRequestHandler):
    server_version = "GroeneWeide"
    protocol_version = "HTTP/1.1"

    def _stuur(self, status: int, data: bytes, soort: str, cache: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", soort)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "max-age=300" if cache else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if self.command == "POST":
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, status: int, inhoud) -> None:
        self._stuur(status, json.dumps(inhoud, ensure_ascii=False).encode("utf-8"),
                    "application/json; charset=utf-8")

    def _lees_json(self) -> dict | None:
        try:
            lengte = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if lengte <= 0 or lengte > MAX_BODY:
            return None
        try:
            data = json.loads(self.rfile.read(lengte).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def _ingelogd(self) -> bool:
        kop = self.headers.get("Authorization", "")
        return kop.startswith("Bearer ") and _sessie_geldig(kop[7:].strip())

    def _van_deze_computer(self) -> bool:
        return self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    def _database(self, functie):
        """Voert functie(conn) uit; database onbereikbaar -> 503 met nette melding."""
        try:
            with verbinding() as conn:
                return functie(conn)
        except (reserveringen.Ongeldig, reserveringen.Vol):
            raise
        except Exception as e:
            print(f"Databasefout: {e}", file=sys.stderr)
            self._json(503, {"fout": "De database is niet bereikbaar. Probeer het later opnieuw."})
            raise DatabaseFout from e

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        try:
            if url.path == "/api/beschikbaarheid":
                return self._beschikbaarheid(query)
            if url.path == "/api/beheer/reserveringen":
                if not self._ingelogd():
                    return self._json(401, {"fout": "Log opnieuw in."})
                lijst = self._database(reserveringen.alle_reserveringen)
                return self._json(200, {"vandaag": date.today().isoformat(), "reserveringen": lijst})
            if url.path == "/api/beheer/slagboom":
                if not self._ingelogd():
                    return self._json(401, {"fout": "Log opnieuw in."})
                try:
                    dag = date.fromisoformat(query.get("datum", [""])[0])
                except ValueError:
                    dag = date.today()
                lijst = self._database(lambda conn: reserveringen.passages(conn, dag))
                return self._json(200, {"datum": dag.isoformat(), "passages": lijst,
                                        "camera": camera_status.overzicht()})
            if url.path == "/api/beheer/uitrijden":
                if not self._ingelogd():
                    return self._json(401, {"fout": "Log opnieuw in."})
                try:
                    dag = date.fromisoformat(query.get("datum", [""])[0])
                except ValueError:
                    dag = date.today()
                return self._json(200, self._database(lambda conn: reserveringen.uitrijoverzicht(conn, dag)))
            if url.path == "/api/beheer/toegang":
                if not self._ingelogd():
                    return self._json(401, {"fout": "Log opnieuw in."})
                return self._json(200, {"toegang": self._database(toegang.lijst)})
            if url.path == "/api/beheer/intercom":                      
                # Los van de database: de intercom moet ook werken als die plat ligt.
                if not self._ingelogd():
                    return self._json(401, {"fout": "Log opnieuw in."})
                return self._json(200, {"oproepen": intercom.overzicht()})
            if url.path.startswith("/api/intercom/"):                    
                oproep = intercom.status(url.path.removeprefix("/api/intercom/"))
                if oproep is None:
                    return self._json(404, {"fout": "Oproep niet gevonden."})
                return self._json(200, oproep)
            if url.path.startswith("/api/"):
                return self._json(404, {"fout": "Onbekend adres."})
            return self._bestand(url.path)
        except DatabaseFout:
            return None

    def _beschikbaarheid(self, query) -> None:
        aankomst = reserveringen._datum(query.get("aankomst", [""])[0])
        vertrek = reserveringen._datum(query.get("vertrek", [""])[0])
        fouten = reserveringen.controleer_periode(aankomst, vertrek, date.today())
        if fouten:
            return self._json(400, {"fouten": fouten})
        self._json(200, self._database(lambda conn: reserveringen.beschikbaarheid(conn, aankomst, vertrek)))

    def _bestand(self, pad: str) -> None:
        pad = unquote(pad)
        if pad in ("", "/"):
            pad = "/index.html"
        bestand = (WEBSITE_MAP / pad.lstrip("/")).resolve()
        if not bestand.is_relative_to(WEBSITE_MAP) or not bestand.is_file():
            return self._stuur(404, "Pagina niet gevonden".encode("utf-8"), "text/plain; charset=utf-8")
        soort = mimetypes.guess_type(bestand.name)[0] or "application/octet-stream"
        if soort.startswith("text/") or soort in ("application/javascript", "application/json"):
            soort += "; charset=utf-8"
        self._stuur(200, bestand.read_bytes(), soort, cache=bestand.suffix in (".jpg", ".png", ".svg"))

    def do_POST(self):
        url = urlparse(self.path)
        try:
            if url.path == "/api/reserveringen":
                return self._reserveer()
            if url.path == "/api/login":
                return self._login()
            if url.path == "/api/logout":
                kop = self.headers.get("Authorization", "")
                with _sessies_slot:
                    _sessies.pop(kop[7:].strip(), None)
                return self._json(200, {"ok": True})
            if url.path in ("/api/beheer/toegang", "/api/beheer/toegang/verwijder"):
                if not self._ingelogd():
                    return self._json(401, {"fout": "Log opnieuw in."})
                return self._toegang(url.path.endswith("/verwijder"))
            if url.path == "/api/intercom":
                return self._bel_intercom()
            if url.path.startswith("/api/beheer/intercom/"):
                if not self._ingelogd():
                    return self._json(401, {"fout": "Log opnieuw in."})
                return self._beantwoord_intercom(url.path.removeprefix("/api/beheer/intercom/"))
            if url.path == "/api/camera":
                if not self._van_deze_computer():
                    return self._json(403, {"fout": "Alleen de camera op deze computer mag dit."})
                bericht = self._lees_json()
                if bericht is None:
                    return self._json(400, {"fout": "Ongeldig bericht."})
                camera_status.verwerk(bericht)
                return self._json(200, {"ok": True})
            return self._json(404, {"fout": "Onbekend adres."})
        except DatabaseFout:
            return None

    def _reserveer(self) -> None:
        invoer = self._lees_json()
        if invoer is None:
            return self._json(400, {"fout": "Ongeldige invoer."})
        try:
            r = reserveringen.controleer(invoer, date.today())
            bevestiging = self._database(lambda conn: reserveringen.voeg_toe(conn, r))
        except reserveringen.Ongeldig as e:
            return self._json(400, {"fout": "Controleer de rood gemarkeerde velden.", "fouten": e.velden})
        except reserveringen.Vol as e:
            return self._json(409, {"fout": str(e)})
        print(f"Nieuwe reservering {bevestiging['nummer']}: {r.aankomst} t/m {r.vertrek}")
        self._json(201, bevestiging)

    def _toegang(self, verwijderen: bool) -> None:
        invoer = self._lees_json()
        if invoer is None:
            return self._json(400, {"fout": "Ongeldige invoer."})
        try:
            nummer = int(invoer["id"]) if invoer.get("id") not in (None, "") else None
        except (TypeError, ValueError):
            return self._json(400, {"fout": "Ongeldig nummer."})
        if verwijderen:
            if nummer is None:
                return self._json(400, {"fout": "Ongeldig nummer."})
            if not self._database(lambda conn: toegang.verwijder(conn, nummer)):
                return self._json(404, {"fout": "Deze toegang bestaat niet meer."})
            return self._json(200, {"ok": True})
        try:
            t = toegang.controleer(invoer)
            if nummer is None:
                nummer = self._database(lambda conn: toegang.voeg_toe(conn, t))
                return self._json(201, {"id": nummer})
            gelukt = self._database(lambda conn: toegang.wijzig(conn, nummer, t))
        except reserveringen.Ongeldig as e:
            return self._json(400, {"fout": "Controleer de rood gemarkeerde velden.", "fouten": e.velden})
        if not gelukt:
            return self._json(404, {"fout": "Deze toegang bestaat niet meer."})
        self._json(200, {"id": nummer})
    def _bel_intercom(self) -> None:
        try:
            oproep = intercom.bel()
        except TeVeelOproepen as e:
            return self._json(429, {"fout": str(e)})
        print(f"[{oproep['tijd'][11:]}] Intercom: gast bij de slagboom belt de receptie", flush=True)
        self._json(201, oproep)

    def _beantwoord_intercom(self, id_: str) -> None:
        actie = str((self._lees_json() or {}).get("actie") or "")
        try:
            oproep = intercom.beantwoord(id_, actie)
        except ValueError as e:
            return self._json(400, {"fout": str(e)})
        if oproep is None:
            return self._json(404, {"fout": "Deze oproep bestaat niet meer."})
        print(f"[{time.strftime('%H:%M:%S')}] Intercom: receptie -> {oproep['status']}", flush=True)
        self._json(200, oproep)
    def _login(self) -> None:
        invoer = self._lees_json() or {}
        gebruiker = str(invoer.get("gebruiker") or "").strip().lower()
        wachtwoord = str(invoer.get("wachtwoord") or "")
        goed_gebruiker = _klopt(gebruiker, config.BEHEER_GEBRUIKER.lower())
        goed_wachtwoord = _klopt(wachtwoord, config.BEHEER_WACHTWOORD)
        if not (goed_gebruiker and goed_wachtwoord):
            time.sleep(0.5)
            return self._json(401, {"fout": "Onjuiste gebruikersnaam of wachtwoord."})
        self._json(200, {"token": _nieuwe_sessie()})

    def log_message(self, *args):
        pass


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Website De Groene Weide met database en camera.")
    p.add_argument("--host", default="127.0.0.1",
                   help="127.0.0.1 = alleen deze computer (standaard). 0.0.0.0 = ook andere apparaten in het netwerk.")
    p.add_argument("--poort", type=int, default=config.WEBSITE_POORT)
    p.add_argument("--geen-browser", action="store_true", help="browser niet automatisch openen")
    args = p.parse_args(argv)

    try:
        with verbinding() as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM verblijven")
            print(f"Database '{config.DB_NAME}' op {config.DB_HOST}:{config.DB_PORT} bereikbaar "
                  f"({cur.fetchone()['n']} verblijven).")
    except Exception as e:
        print(f"Let op: database niet bereikbaar ({e}).\n"
              "De website start wel, maar reserveren en beheer werken pas als de database draait.",
              file=sys.stderr)

    server = _Server((args.host, args.poort), _Handler)
    adres = f"http://localhost:{args.poort}"
    print(f"Website draait op {adres}  (beheer: {adres}/admin.html, stoppen: Ctrl + C)", flush=True)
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
