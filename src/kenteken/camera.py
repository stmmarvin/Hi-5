"""Live testen met een camera (webcam, telefoon als webcam of IP-camera).

Draai dit op je eigen computer (niet in Docker: Docker kan op Windows/Mac
niet bij de webcam). De database mag wel in Docker draaien.

    python -m kenteken.camera --lijst            welke camera's zijn er?
    python -m kenteken.camera --camera 0         camera 0 gebruiken
    python -m kenteken.camera --camera rtsp://gebruiker:wachtwoord@192.168.1.20/stream
    python -m kenteken.camera --richting uit     camera bij de uitrit (legt vertrek vast)

Stoppen: druk op Q (of Esc) in het camerabeeld.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import date, datetime

os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")

import cv2

from kenteken import config, live
from kenteken import toegang
from kenteken.beslissing import Besluit, Resultaat, beslis, beslis_toegang, beslis_uitrit
from kenteken.database import log_camerareg, verbinding, zoek_reserveringen
from kenteken.pipeline import Lezing, laad_modellen, lees_kenteken
from kenteken.stemmen import Stemmer

VENSTER = "Slagboom - kentekenherkenning (Q = stoppen)"
GROEN, ROOD, GEEL, GRIJS, WIT = (0, 160, 0), (0, 0, 210), (0, 190, 255), (90, 90, 90), (255, 255, 255)

TOON_RESULTAAT_S = 5
ZELFDE_KENTEKEN_NEGEREN_S = 30
GEEN_KENTEKEN_RESET_S = 1.0


def _open(bron: str) -> cv2.VideoCapture:
    if bron.isdigit():
        index = int(bron)
        cap = cv2.VideoCapture(index, cv2.CAP_DSHOW) if sys.platform == "win32" else cv2.VideoCapture(index)
    else:
        cap = cv2.VideoCapture(bron)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    return cap


def lijst_cameras(max_index: int = 6) -> list[tuple[int, int, int]]:
    gevonden = []
    for i in range(max_index):
        cap = _open(str(i))
        if cap.isOpened():
            ok, frame = cap.read()
            if ok and frame is not None:
                gevonden.append((i, frame.shape[1], frame.shape[0]))
        cap.release()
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


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Live kentekenherkenning met een camera.")
    p.add_argument("--camera", default=None,
                   help=f"cameranummer (0, 1, 2 ...) of adres (rtsp://...). Standaard uit .env: "
                        f"CAMERA={config.CAMERA} (ingang), CAMERA_UITRIT={config.CAMERA_UITRIT} (uitrit)")
    p.add_argument("--lijst", action="store_true", help="toon welke camera's er zijn")
    p.add_argument("--richting", choices=["in", "uit"], default=config.CAMERA_RICHTING,
                   help="in = ingang (standaard), uit = uitrit: slagboom gaat altijd open en vertrek wordt vastgelegd")
    p.add_argument("--stemmen", type=int, default=3, help="hoe vaak dezelfde lezing nodig is (standaard 3)")
    p.add_argument("--datum", type=date.fromisoformat, default=None, help="simuleer een andere datum")
    p.add_argument("--niet-loggen", action="store_true", help="niet opslaan in camerareg")
    args = p.parse_args(argv)

    if args.camera is None:
        args.camera = config.CAMERA_UITRIT if args.richting == "uit" else config.CAMERA

    if args.lijst:
        cameras = lijst_cameras()
        if not cameras:
            print("Geen camera's gevonden.")
            return 1
        for i, w, h in cameras:
            standaard = "  <- standaard (CAMERA in .env)" if str(i) == config.CAMERA else ""
            print(f"Camera {i}: {w}x{h}{standaard}")
        print("\nUitproberen:  python -m kenteken.camera --camera <nummer>")
        print("Vast instellen: zet in .env de regel CAMERA=<nummer>")
        return 0

    cap = _open(args.camera)
    if not cap.isOpened():
        print(f"Camera '{args.camera}' kan niet geopend worden. Kijk welke er zijn met --lijst.", file=sys.stderr)
        return 2

    print("Modellen laden (eerste keer kan even duren)...")
    laad_modellen()
    uitrit = args.richting == "uit"
    plek = "UITRIT" if uitrit else "INGANG"
    print(f"Camera bij de {'uitrit' if uitrit else 'ingang'} draait. Houd een kenteken voor de camera. "
          "Stoppen: Q in het camerabeeld.")

    stemmer = Stemmer(nodig=args.stemmen)
    eerste_detectie: float | None = None
    laatst_gezien = 0.0
    resultaat: tuple[str, tuple, float] | None = None
    recent: dict = {}
    hartslag = live.Hartslag(f"camera {args.camera}" if str(args.camera).isdigit() else "IP-camera", args.richting)

    try:
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                print("Geen beeld meer van de camera.", file=sys.stderr)
                break
            hartslag.tik()
            nu = time.monotonic()
            bezig_met_tonen = resultaat is not None and nu < resultaat[2]

            if not bezig_met_tonen:
                lezing = lees_kenteken(frame)
                _teken_lezing(frame, lezing)
                if lezing.gevonden:
                    laatst_gezien = nu
                    eerste_detectie = eerste_detectie or nu
                    beste = lezing.kandidaten[0] if lezing.kandidaten else None
                    zeker = beste is not None and lezing.betrouwbaarheid >= config.MIN_BETROUWBAARHEID
                    akkoord = stemmer.voeg_toe((beste.kenteken, beste.landcode) if zeker else None)
                    verstreken = time.monotonic() - eerste_detectie

                    if akkoord and nu - recent.get(akkoord, float("-inf")) > ZELFDE_KENTEKEN_NEGEREN_S:
                        besluit = _beslis_en_log(lezing, args.datum or date.today(), not args.niet_loggen, uitrit)
                        verstreken = time.monotonic() - eerste_detectie
                        recent[akkoord] = nu
                        kenteken = f"{akkoord[0]} ({akkoord[1]})"
                        if uitrit:
                            wie = besluit.naam or besluit.reden
                            resultaat = (f"UITRIT OPEN - {kenteken}: {wie}", GROEN, nu + TOON_RESULTAAT_S)
                        elif besluit.resultaat is Resultaat.OPEN:
                            wie = f": {besluit.naam} ({besluit.reden})" if besluit.toegang else ""
                            resultaat = (f"SLAGBOOM OPEN - {kenteken}{wie}", GROEN, nu + TOON_RESULTAAT_S)
                        else:
                            resultaat = (f"INTERCOM - {kenteken}: {besluit.reden}", ROOD, nu + TOON_RESULTAAT_S)
                        print(f"[{datetime.now():%H:%M:%S}] {kenteken} -> {besluit.resultaat.value} "
                              f"({besluit.reden}) in {verstreken:.2f} s")
                        live.meld({
                            "soort": "besluit", "bron": hartslag.bron, "richting": args.richting,
                            "resultaat": besluit.resultaat.value, "reden": besluit.reden,
                            "kenteken": akkoord[0], "land": akkoord[1],
                            "naam": besluit.naam
                            if besluit.toegang or uitrit or besluit.resultaat is Resultaat.OPEN else "",
                        })
                        stemmer.reset()
                        eerste_detectie = None
                    elif akkoord:
                        stemmer.reset()
                        eerste_detectie = None
                    elif verstreken > config.MAX_VERWERKINGSTIJD_S:
                        if uitrit:
                            resultaat = ("UITRIT OPEN - kenteken niet herkend", GROEN, nu + TOON_RESULTAAT_S)
                        else:
                            resultaat = ("INTERCOM - kenteken niet herkend binnen 3 s", ROOD, nu + TOON_RESULTAAT_S)
                        print(f"[{datetime.now():%H:%M:%S}] niet herkend binnen "
                              f"{config.MAX_VERWERKINGSTIJD_S:.0f} s -> {'OPEN (uitrit)' if uitrit else 'INTERCOM'}")
                        live.meld({"soort": "besluit", "bron": hartslag.bron, "richting": args.richting,
                                   "resultaat": "OPEN" if uitrit else "INTERCOM",
                                   "reden": "kenteken niet herkend binnen 3 s"})
                        stemmer.reset()
                        eerste_detectie = None
                elif nu - laatst_gezien > GEEN_KENTEKEN_RESET_S:
                    stemmer.reset()
                    eerste_detectie = None

            if resultaat is not None and time.monotonic() < resultaat[2]:
                _balk(frame, resultaat[0], resultaat[1])
            elif eerste_detectie is not None:
                _balk(frame, "Kenteken lezen...", GEEL)
            else:
                _balk(frame, f"{plek}: wachten op auto...", GRIJS)

            cv2.imshow(VENSTER, frame)
            toets = cv2.waitKey(1) & 0xFF
            if toets in (ord("q"), ord("Q"), 27):
                break
            if cv2.getWindowProperty(VENSTER, cv2.WND_PROP_VISIBLE) < 1:
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()
        live.meld({"soort": "uit", "richting": args.richting}, wacht=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
