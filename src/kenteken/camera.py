"""Live testen met een camera (webcam, telefoon als webcam of IP-camera).

Draai dit op je eigen computer (niet in Docker: Docker kan op Windows/Mac
niet bij de webcam). De database mag wel in Docker draaien.

    python -m kenteken.camera --lijst            welke camera's zijn er?
    python -m kenteken.camera --camera 0         camera 0 gebruiken
    python -m kenteken.camera --camera rtsp://gebruiker:wachtwoord@192.168.1.20/stream
    python -m kenteken.camera --richting uit     camera bij de uitrit (slagboom gaat altijd open)
    python -m kenteken.camera --camera ir        infraroodcamera van de laptop (Windows Hello)

Beeld en AI lopen los van elkaar: het beeld blijft soepel, ook op een trage
computer. De AI neemt steeds het nieuwste beeld.

Stoppen: druk op Q (of Esc) in het camerabeeld.
"""
from __future__ import annotations

import argparse
import statistics
import sys
import threading
import time
from collections import deque
from datetime import date, datetime

from kenteken import videobron  # vóór cv2: zet de camera-instellingen

import cv2  # noqa: E402

from kenteken import config, live, toegang
from kenteken.ai_proces import AiProces
from kenteken.beslissing import Besluit, Resultaat, beslis, beslis_toegang, beslis_uitrit
from kenteken.database import log_camerareg, verbinding, zoek_reserveringen
from kenteken.pipeline import Lezing
from kenteken.slagboom_beeld import SlagboomAnimatie, teken_slagboom
from kenteken.stemmen import Stemmer

VENSTER = "Slagboom - kentekenherkenning (Q = stoppen)"
GROEN, ROOD, GEEL, GRIJS, WIT = (0, 160, 0), (0, 0, 210), (0, 190, 255), (90, 90, 90), (255, 255, 255)

TOON_RESULTAAT_S = 5          # hoe lang OPEN/INTERCOM in beeld blijft
ZELFDE_KENTEKEN_NEGEREN_S = 30  # zelfde auto niet meteen opnieuw verwerken
GEEN_KENTEKEN_RESET_S = 1.0   # auto weg -> opnieuw beginnen
MAX_LEESTIJD_S = 10.0         # trage computer: nooit langer proberen dan dit
TOON_BREEDTE = 1280           # groter beeld verkleind tonen (de AI krijgt het volle beeld)


def lijst_cameras(max_index: int = 6) -> list[tuple[int, videobron.Meting]]:
    gevonden = []
    for i in range(max_index):
        cap, meting, _ = videobron.open_bron(str(i))
        if cap is not None:
            cap.release()
            gevonden.append((i, meting))
    return gevonden


def _balk(frame, tekst: str, kleur) -> None:
    cv2.rectangle(frame, (0, 0), (frame.shape[1], 60), kleur, -1)
    cv2.putText(frame, tekst, (15, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.0, WIT, 2, cv2.LINE_AA)


def _teken_lezing(frame, lezing: Lezing) -> None:
    if not lezing.box:
        return
    x1, y1, x2, y2 = lezing.box
    cv2.rectangle(frame, (x1, y1), (x2, y2), GEEL, 2)
    beste = lezing.kandidaten[0] if lezing.kandidaten else None
    label = f"{beste.kenteken} ({beste.landcode}) {lezing.betrouwbaarheid:.2f}" if beste else (lezing.ocr_tekst or "?")
    cv2.putText(frame, label, (x1, max(80, y1 - 10)), cv2.FONT_HERSHEY_SIMPLEX, 0.8, GEEL, 2, cv2.LINE_AA)


def _beslis_en_log(lezing: Lezing, vandaag: date, loggen: bool, uitrit: bool = False) -> Besluit:
    """Ingang: gast met reservering of kenteken op de toegangslijst (medewerkers) -> open.
    Uitrit: altijd open; bij een gast wordt het vertrek ('B') vastgelegd."""
    regels = beslis_uitrit if uitrit else beslis
    gebeurtenis = config.GEBEURTENIS_VERTREK if uitrit else config.GEBEURTENIS_AANKOMST
    moment = datetime.combine(vandaag, datetime.now().time())
    with verbinding() as conn:
        reserveringen = zoek_reserveringen(conn, lezing.kandidaten)
        besluit = regels(lezing.kandidaten, reserveringen, lezing.betrouwbaarheid, vandaag, config.MIN_BETROUWBAARHEID)
        if besluit.reservering is None:
            vast = beslis_toegang(lezing.kandidaten, toegang.zoek(conn, lezing.kandidaten),
                                  lezing.betrouwbaarheid, moment, config.MIN_BETROUWBAARHEID, uitrit)
            if vast and (uitrit or besluit.resultaat is not Resultaat.OPEN):
                besluit = vast
        if loggen:
            log_camerareg(conn, besluit, datetime.now(), gebeurtenis)
            if besluit.toegang and besluit.resultaat is Resultaat.OPEN:
                toegang.gezien(conn, besluit.toegang.id, datetime.now())
    return besluit


class Herkenner:
    """Verwerkt beelden tot een besluit. Los van het tonen, zodat het beeld soepel blijft."""

    def __init__(self, lees, bron_naam: str, stemmen: int, dag: date | None, loggen: bool,
                 uitrit: bool = False):
        self.lees = lees  # functie: beeld -> Lezing
        self.bron_naam = bron_naam
        self.uitrit = uitrit
        self.richting = "uit" if uitrit else "in"
        self.dag = dag
        self.loggen = loggen
        self.stemmer = Stemmer(nodig=stemmen)
        self.resultaat: tuple[str, tuple, float] | None = None  # (tekst, kleur, tonen tot)
        self.lezing: Lezing | None = None  # laatste lezing, om te tekenen
        self.nacht = False  # beeld was donker en is opgehelderd
        self.eerste_detectie: float | None = None
        self.leestijden: deque[float] = deque(maxlen=10)
        self._laatst_gezien = 0.0
        self._recent: dict = {}  # (kenteken, land) -> tijdstip verwerkt
        self.slagboom = SlagboomAnimatie()  # getekende slagboom in het beeld

    def max_tijd(self) -> float:
        """Normaal 3 s. Op een trage computer passen de nodige lezingen daar niet in;
        dan langer proberen in plaats van altijd naar de intercom."""
        if not self.leestijden:
            return config.MAX_VERWERKINGSTIJD_S
        nodig = (self.stemmer.nodig + 1) * statistics.median(self.leestijden)
        return min(MAX_LEESTIJD_S, max(config.MAX_VERWERKINGSTIJD_S, nodig))

    def begin_opnieuw(self) -> None:
        self.stemmer.reset()
        self.eerste_detectie = None
        self.lezing = None

    def _klaar(self) -> None:
        self.stemmer.reset()
        self.eerste_detectie = None

    def _toon(self, tekst: str, kleur, slagboom_open: bool = False) -> None:
        self.resultaat = (tekst, kleur, time.monotonic() + TOON_RESULTAAT_S)
        if slagboom_open:
            self.slagboom.open(time.monotonic(), TOON_RESULTAAT_S)

    def _intercom(self, reden: str) -> None:
        if self.uitrit:  # bij de uitrit wordt niemand opgesloten
            self._toon(f"UITRIT OPEN - {reden}", GROEN, slagboom_open=True)
            print(f"[{datetime.now():%H:%M:%S}] {reden} -> OPEN (uitrit)", flush=True)
            live.meld({"soort": "besluit", "bron": self.bron_naam, "richting": "uit",
                       "resultaat": "OPEN", "reden": reden})
        else:
            self._toon(f"INTERCOM - {reden}", ROOD)
            print(f"[{datetime.now():%H:%M:%S}] {reden} -> INTERCOM", flush=True)
            live.meld({"soort": "besluit", "bron": self.bron_naam, "richting": "in",
                       "resultaat": "INTERCOM", "reden": reden})
        self._klaar()

    def verwerk(self, frame, tijd: float) -> None:
        begin = time.monotonic()
        lezing = self.lees(frame)
        self.nacht = lezing.nacht
        self.lezing = lezing if lezing.gevonden else None
        if not lezing.gevonden:
            if tijd - self._laatst_gezien > GEEN_KENTEKEN_RESET_S:
                self.begin_opnieuw()
            return
        self.leestijden.append(time.monotonic() - begin)
        self._laatst_gezien = tijd
        if self.eerste_detectie is None:
            self.eerste_detectie = tijd
        beste = lezing.kandidaten[0] if lezing.kandidaten else None
        zeker = beste is not None and lezing.betrouwbaarheid >= config.MIN_BETROUWBAARHEID
        sleutel = (beste.kenteken, beste.landcode) if zeker else None
        akkoord = self.stemmer.voeg_toe(sleutel)
        if akkoord != sleutel:
            akkoord = None  # dit beeld zegt iets anders: wacht op een beeld dat klopt

        if akkoord and tijd - self._recent.get(akkoord, float("-inf")) > ZELFDE_KENTEKEN_NEGEREN_S:
            self._besluit(lezing, akkoord, tijd)
        elif akkoord:
            self._klaar()  # zelfde auto staat er nog: niet opnieuw verwerken
        elif time.monotonic() - self.eerste_detectie > self.max_tijd():
            self._intercom("kenteken niet herkend")

    def _besluit(self, lezing: Lezing, akkoord: tuple, tijd: float) -> None:
        try:
            besluit = _beslis_en_log(lezing, self.dag or date.today(), self.loggen, self.uitrit)
        except Exception as e:  # noqa: BLE001 - bij twijfel blijft de slagboom dicht
            print(f"Databasefout: {e}", file=sys.stderr)
            self._intercom("database niet bereikbaar")
            return
        verstreken = time.monotonic() - (self.eerste_detectie or tijd)
        self._recent[akkoord] = tijd
        kenteken = f"{akkoord[0]} ({akkoord[1]})"
        if self.uitrit:
            self._toon(f"UITRIT OPEN - {kenteken}: {besluit.naam or besluit.reden}", GROEN, slagboom_open=True)
        elif besluit.resultaat is Resultaat.OPEN:
            wie = f": {besluit.naam} ({besluit.reden})" if besluit.toegang else ""
            self._toon(f"SLAGBOOM OPEN - {kenteken}{wie}", GROEN, slagboom_open=True)
        else:
            self._toon(f"INTERCOM - {kenteken}: {besluit.reden}", ROOD)
        print(f"[{datetime.now():%H:%M:%S}] {kenteken} -> {besluit.resultaat.value} "
              f"({besluit.reden}) in {verstreken:.2f} s", flush=True)
        if verstreken > config.MAX_VERWERKINGSTIJD_S:
            print(f"  Let op: langer dan {config.MAX_VERWERKINGSTIJD_S:.0f} s. Deze computer is traag; "
                  "sluit andere programma's.", flush=True)
        live.meld({
            "soort": "besluit", "bron": self.bron_naam, "richting": self.richting,
            "resultaat": besluit.resultaat.value, "reden": besluit.reden,
            "kenteken": akkoord[0], "land": akkoord[1],
            "naam": besluit.naam
            if besluit.toegang or self.uitrit or besluit.resultaat is Resultaat.OPEN else "",
        })
        self._klaar()

    def lus(self, bron, stop: threading.Event) -> None:
        """Draait in een eigen thread: steeds het nieuwste beeld, nooit twee keer hetzelfde."""
        vorige = 0
        while not stop.is_set():
            nummer, frame, tijd = bron.nieuwste()
            vers = bron.vers()
            r = self.resultaat
            tonen = r is not None and time.monotonic() < r[2]
            if not vers or tonen:
                self.begin_opnieuw()
            if not vers or tonen or frame is None or nummer == vorige:
                stop.wait(0.01)
                continue
            vorige = nummer
            try:
                self.verwerk(frame, tijd)
            except Exception as e:  # noqa: BLE001 - één mislukt beeld stopt de camera niet
                print(f"Fout bij herkennen: {e}", file=sys.stderr)
                self.begin_opnieuw()
                stop.wait(0.5)


def _teken(frame, herkenner: Herkenner, vers: bool, fps: float, ir: bool = False):
    beeld = frame.copy()
    lezing, r, bezig = herkenner.lezing, herkenner.resultaat, herkenner.eerste_detectie is not None
    if vers and lezing is not None:
        _teken_lezing(beeld, lezing)
    if beeld.shape[1] > TOON_BREEDTE:
        hoogte = round(beeld.shape[0] * TOON_BREEDTE / beeld.shape[1])
        beeld = cv2.resize(beeld, (TOON_BREEDTE, hoogte), interpolation=cv2.INTER_AREA)
    teken_slagboom(beeld, herkenner.slagboom.hoek(time.monotonic()))
    if not vers:
        _balk(beeld, "GEEN BEELD - opnieuw verbinden...", ROOD)
    elif r is not None and time.monotonic() < r[2]:
        _balk(beeld, r[0], r[1])
    elif bezig:
        _balk(beeld, "Kenteken lezen...", GEEL)
    else:
        _balk(beeld, "Wachten op auto...", GRIJS)
    nacht = "  |  INFRAROOD" if ir else "  |  NACHTSTAND" if herkenner.nacht else ""
    cv2.putText(beeld, f"{fps:.0f} beelden/s{nacht}", (15, beeld.shape[0] - 15),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, WIT, 1, cv2.LINE_AA)
    return beeld


def _geen_camera(bron: str) -> None:
    if videobron.is_ir(bron):
        from kenteken.ir_camera import beschikbaar
        if not beschikbaar():
            print("De infraroodcamera kan alleen op Windows, met de winrt-pakketten. "
                  "Installeer: pip install -r requirements.txt", file=sys.stderr)
            return
        print("De infraroodcamera kan niet geopend worden. Sluit Windows Hello / de Camera-app "
              "en kijk of de laptop een IR-camera heeft (Apparaatbeheer > Camera's).", file=sys.stderr)
        return
    naam = f"Camera '{bron}'" if bron.isdigit() else "De IP-camera"  # het adres bevat een wachtwoord
    print(f"{naam} kan niet geopend worden. Controleer:\n"
          "  1. Is de camera open in een ander programma (Teams, Zoom, tweede camera-venster)? Sluit dat.\n"
          "  2. Mag deze app de camera gebruiken? (Windows/Mac: Instellingen > Privacy > Camera)\n"
          "  3. Is het nummer goed? Kijk met --lijst.", file=sys.stderr)


def _toon_lijst() -> int:
    print("Camera's zoeken (kan een halve minuut duren)...", flush=True)
    cameras = lijst_cameras()
    if not cameras:
        print("Geen camera's gevonden.")
        return 1
    for i, m in cameras:
        standaard = "  <- standaard (CAMERA in .env)" if str(i) == config.CAMERA else ""
        zwart = "  ZWART BEELD (bezet of afgedekt?)" if m.zwart else ""
        print(f"Camera {i}: {m.breedte}x{m.hoogte}, {m.fps:.0f} beelden/s{zwart}{standaard}")
    print("\nUitproberen:  python -m kenteken.camera --camera <nummer>")
    print("Vast instellen: zet in .env de regel CAMERA=<nummer>")
    return 0


def _toon_beeld(bron, herkenner: Herkenner, hartslag) -> None:
    """Toont het beeld tot Q, Esc of het kruisje."""
    vorige, tijden = -1, deque(maxlen=30)
    getekend, getoond = 0.0, False
    while True:
        nummer, frame, _ = bron.nieuwste()
        vers, nu = bron.vers(), time.monotonic()
        if vers:
            hartslag.tik()
        if frame is not None and (nummer != vorige or nu - getekend > 0.2):
            if nummer != vorige:
                tijden.append(nu)
                vorige = nummer
            fps = (len(tijden) - 1) / (tijden[-1] - tijden[0]) if len(tijden) > 1 else 0.0
            ir = videobron.is_ir_bron(bron)
            cv2.imshow(VENSTER, _teken(frame, herkenner, vers, fps, ir))
            getekend, getoond = nu, True
        if getoond:
            toets = cv2.waitKey(10) & 0xFF
            if toets in (ord("q"), ord("Q"), 27) or cv2.getWindowProperty(VENSTER, cv2.WND_PROP_VISIBLE) < 1:
                return
        else:
            time.sleep(0.01)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Live kentekenherkenning met een camera.")
    p.add_argument("--camera", default=None,
                   help=f"cameranummer (0, 1, 2 ...), ir (infraroodcamera laptop) of adres (rtsp://...). Standaard uit .env: "
                        f"CAMERA={config.CAMERA} (ingang), CAMERA_UITRIT={config.CAMERA_UITRIT} (uitrit)")
    p.add_argument("--lijst", action="store_true", help="toon welke camera's er zijn")
    p.add_argument("--richting", choices=["in", "uit"], default=config.CAMERA_RICHTING,
                   help="in = ingang (standaard), uit = uitrit: slagboom gaat altijd open en vertrek wordt vastgelegd")
    p.add_argument("--stemmen", type=int, default=3, help="hoe vaak dezelfde lezing nodig is (standaard 3)")
    p.add_argument("--datum", type=date.fromisoformat, default=None, help="simuleer een andere datum")
    p.add_argument("--niet-loggen", action="store_true", help="niet opslaan in camerareg")
    args = p.parse_args(argv)
    if args.lijst:
        return _toon_lijst()

    uitrit = args.richting == "uit"
    if args.camera is None:
        args.camera = config.CAMERA_UITRIT if uitrit else config.CAMERA
    camera = str(args.camera).strip()
    print("Camera openen...", flush=True)
    bron, meting = videobron.van(camera, config.CAMERA_IR, config.IR_AAN_ONDER, config.IR_UIT_BOVEN)
    if bron is None:
        _geen_camera(camera)
        return 2
    print(f"Camera: {meting.breedte}x{meting.hoogte}, {meting.fps:.0f} beelden/s", flush=True)
    if isinstance(bron, videobron.AutoIr):
        print("Infraroodcamera gevonden: gaat vanzelf aan als het donker is "
              f"(helderheid onder {config.IR_AAN_ONDER:.0f}) en weer uit als het licht is.", flush=True)
    elif videobron.is_ir(camera):
        print("Infraroodcamera: alleen beelden met het IR-lampje aan worden gebruikt. "
              "Bereik ongeveer 1 meter (bedoeld voor Windows Hello).", flush=True)
    elif meting.zwart:
        print("Let op: het beeld is ZWART. Meestal gebruikt een ander programma de camera "
              "(Teams, Zoom, tweede camera-venster) of zit het klepje dicht.", file=sys.stderr)
    elif meting.fps < videobron.MIN_FPS:
        print("Let op: de camera geeft weinig beelden. Meer licht of een andere USB-poort helpt vaak.",
              file=sys.stderr)

    # Geen camera-adres meesturen: bij een IP-camera staat daar het wachtwoord in.
    naam = "IR-camera" if videobron.is_ir(camera) else f"camera {camera}" if camera.isdigit() else "IP-camera"
    hartslag = live.Hartslag(naam, args.richting)
    ai = AiProces()
    herkenner = Herkenner(ai.lees, naam, args.stemmen, args.datum, not args.niet_loggen, uitrit)
    stop = threading.Event()
    werker = threading.Thread(target=herkenner.lus, args=(bron, stop), daemon=True)
    try:
        print("Modellen laden (eerste keer kan even duren)...", flush=True)
        ai.wacht_tot_klaar()
        print(f"Camera bij de {'uitrit' if uitrit else 'ingang'} draait. Houd een kenteken voor de camera. "
              "Stoppen: Q in het camerabeeld.", flush=True)
        werker.start()
        _toon_beeld(bron, herkenner, hartslag)
    except KeyboardInterrupt:
        pass
    except RuntimeError as e:
        print(f"AI starten mislukt: {e}", file=sys.stderr)
        return 3
    finally:
        stop.set()
        if werker.is_alive():
            werker.join(timeout=2)
        ai.sluit()
        bron.sluit()
        cv2.destroyAllWindows()
        live.meld({"soort": "uit", "richting": args.richting}, wacht=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
