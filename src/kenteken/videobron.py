"""Camerabeeld ophalen: soepel en voor zoveel mogelijk soorten camera's.

- Een aparte thread leest steeds het nieuwste beeld. Oude beelden worden
  overgeslagen, dus het beeld loopt niet achter als de AI bezig is.
- Webcam: probeert meerdere manieren van openen en neemt de eerste die vlot,
  niet-zwart beeld geeft. Zo werkt het ook met andere of tragere camera's.
- Valt de camera weg, dan wordt vanzelf opnieuw verbonden.
"""
from __future__ import annotations

import os
import sys
import threading
import time
from typing import Callable, NamedTuple

# Moet vóór het laden van cv2 staan.
os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")  # MSMF opent anders erg traag
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|fflags;nobuffer|max_delay;500000")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

MIN_FPS = 10.0         # langzamer dan dit: probeer een andere instelling
MEETTIJD_S = 1.0       # zo lang meten per instelling
ZWART_ONDER = 3.0      # gemiddelde helderheid (0-255) waaronder het beeld zwart is
VERS_S = 2.0           # beeld ouder dan dit telt niet meer
OPNIEUW_NA_S = 2.0     # wachten tussen twee pogingen om te verbinden
MAX_MISLUKT_S = 2.0    # zo lang geen beeld -> opnieuw verbinden


class Meting(NamedTuple):
    fps: float
    helderheid: float
    breedte: int
    hoogte: int

    @property
    def zwart(self) -> bool:
        return self.helderheid < ZWART_ONDER

    @property
    def goed(self) -> bool:
        return self.fps >= MIN_FPS and not self.zwart


def _backends() -> list[int]:
    if sys.platform == "win32":
        return [cv2.CAP_DSHOW, cv2.CAP_MSMF]
    if sys.platform == "darwin":
        return [cv2.CAP_AVFOUNDATION]
    return [cv2.CAP_V4L2, cv2.CAP_ANY]


def _instellingen() -> list[tuple[int, bool, int, int]]:
    """(backend, MJPG, breedte, hoogte) in volgorde van voorkeur."""
    uit = []
    for b in _backends():
        # MJPG: veel USB-camera's halen alleen daarmee 30 beelden/s op 720p.
        uit += [(b, True, 1280, 720), (b, False, 1280, 720), (b, True, 640, 480), (b, False, 640, 480)]
    return uit


def _open_webcam(index: int, backend: int, mjpg: bool, breedte: int, hoogte: int):
    cap = cv2.VideoCapture(index, backend)
    if cap.isOpened():
        if mjpg:
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, breedte)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, hoogte)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


def _open_stroom(adres: str):
    return cv2.VideoCapture(adres, cv2.CAP_FFMPEG, [
        cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000,
    ])


def meet(cap, meettijd: float = MEETTIJD_S) -> Meting | None:
    """Hoe vlot en helder is het beeld? None = geen beeld."""
    # De eerste beelden zijn vaak traag of donker (camera stelt zich in): niet meetellen.
    begin = time.monotonic()
    frame = None
    while time.monotonic() - begin < 2.0:
        ok, f = cap.read()
        if ok and f is not None:
            frame = f
            if time.monotonic() - begin > 0.5:
                break
        else:
            time.sleep(0.02)
    if frame is None:
        return None
    n, helder, begin = 0, 0.0, time.monotonic()
    while time.monotonic() - begin < meettijd:
        ok, f = cap.read()
        if ok and f is not None:
            n, frame = n + 1, f
            helder = max(helder, float(f[::16, ::16].mean()))
        else:
            time.sleep(0.02)
    if n == 0:
        return None
    return Meting(n / (time.monotonic() - begin), helder, frame.shape[1], frame.shape[0])


def _open_ir():
    from kenteken.ir_camera import IrCamera
    return IrCamera()


def is_ir(bron: str) -> bool:
    return bron.strip().lower() == "ir"


def open_bron(bron: str):
    """Geeft (cap, meting, instelling) of (None, None, None). Neemt de eerste goede
    instelling, anders de beste die wel beeld geeft."""
    if is_ir(bron):  # infraroodcamera van de laptop (Windows Hello)
        cap = _open_ir()
        meting = meet(cap) if cap.isOpened() else None
        if meting is None:
            cap.release()
            return None, None, None
        return cap, meting, None
    if not bron.isdigit():
        cap = _open_stroom(bron)
        meting = meet(cap) if cap.isOpened() else None
        if meting is None:
            cap.release()
            return None, None, None
        return cap, meting, None

    index = int(bron)
    beste: tuple[tuple, tuple] | None = None  # (score, instelling)
    dicht: set[int] = set()
    for inst in _instellingen():
        if inst[0] in dicht:
            continue
        cap = _open_webcam(index, *inst)
        meting = meet(cap) if cap.isOpened() else None
        if meting is None:
            cap.release()
            dicht.add(inst[0])  # deze manier werkt niet met deze camera
            continue
        if meting.goed:
            return cap, meting, inst
        cap.release()
        if meting.zwart:
            dicht.add(inst[0])  # andere resolutie helpt niet tegen zwart beeld
        score = (not meting.zwart, meting.fps)
        if beste is None or score > beste[0]:
            beste = (score, inst)
    if beste is None:
        return None, None, None
    cap = _open_webcam(index, *beste[1])
    meting = meet(cap) if cap.isOpened() else None
    if meting is None:
        cap.release()
        return None, None, None
    return cap, meting, beste[1]


class Videobron:
    """Leest op de achtergrond; nieuwste() geeft (nummer, beeld, tijdstip)."""

    def __init__(self, cap, heropen: Callable[[], object | None]):
        self._cap = cap
        self._heropen = heropen
        self._slot = threading.Lock()
        self._nummer = 0
        self._beeld: np.ndarray | None = None
        self._tijd = float("-inf")
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._lees, daemon=True)
        self._thread.start()

    @classmethod
    def van(cls, bron: str) -> tuple["Videobron | None", Meting | None]:
        cap, meting, inst = open_bron(bron)
        if cap is None:
            return None, None

        def heropen():
            if is_ir(bron):
                nieuw = _open_ir()
            else:
                nieuw = _open_stroom(bron) if inst is None else _open_webcam(int(bron), *inst)
            if nieuw.isOpened():
                return nieuw
            nieuw.release()
            return None

        return cls(cap, heropen), meting

    def nieuwste(self) -> tuple[int, np.ndarray | None, float]:
        with self._slot:
            return self._nummer, self._beeld, self._tijd

    def vers(self) -> bool:
        return time.monotonic() - self.nieuwste()[2] <= VERS_S

    def _lees(self) -> None:
        goed_op = time.monotonic()
        while not self._stop.is_set():
            try:
                ok, f = self._cap.read() if self._cap is not None else (False, None)
            except cv2.error:
                ok, f = False, None
            nu = time.monotonic()
            if ok and f is not None:
                goed_op = nu
                with self._slot:
                    self._nummer, self._beeld, self._tijd = self._nummer + 1, f, nu
                continue
            if self._cap is not None and nu - goed_op < MAX_MISLUKT_S:
                self._stop.wait(0.02)
                continue
            if self._cap is not None:
                self._cap.release()
                self._cap = None
            self._stop.wait(OPNIEUW_NA_S)
            if not self._stop.is_set():
                self._cap = self._heropen()
                goed_op = time.monotonic()
        if self._cap is not None:
            self._cap.release()

    def sluit(self) -> None:
        self._stop.set()
        self._thread.join(timeout=6)
