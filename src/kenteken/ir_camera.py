"""Infraroodcamera van de laptop (Windows Hello, bijv. 'HP IR Camera').

OpenCV kan deze camera niet openen; Windows zelf wel (Windows Media Capture).
Het IR-lampje gaat om het andere beeld aan. Alleen de beelden mét lampje worden
doorgegeven: daarop licht een kenteken in het donker op.

Gebruik:  python -m kenteken.camera --camera ir

Werkt alleen op Windows, met de winrt-pakketten uit requirements.txt. Let op: een
laptop-IR-camera is bedoeld voor gezichten op ± 1 meter. Voor een echte slagboom
is een IP-camera met IR-nachtzicht nodig (--camera rtsp://...).
"""
from __future__ import annotations

import asyncio
import threading
import time

import cv2
import numpy as np

WACHT_OP_BEELD_S = 1.0


def beschikbaar() -> bool:
    try:
        import winrt.windows.media.capture.frames  # noqa: F401
    except ImportError:
        return False
    return True


async def _zoek_ir():
    from winrt.windows.media.capture.frames import MediaFrameSourceGroup, MediaFrameSourceKind
    groepen = await MediaFrameSourceGroup.find_all_async()
    beste = None
    for g in groepen:
        for info in g.source_infos:
            if info.source_kind == MediaFrameSourceKind.INFRARED:
                alleen_ir = all(i.source_kind == MediaFrameSourceKind.INFRARED for i in g.source_infos)
                if beste is None or alleen_ir:
                    beste = (g, info)
    return beste


def _naar_grijs(bitmap) -> np.ndarray:
    from winrt.windows.graphics.imaging import BitmapBufferAccessMode, BitmapPixelFormat, SoftwareBitmap
    if bitmap.bitmap_pixel_format != BitmapPixelFormat.GRAY8:
        bitmap = SoftwareBitmap.convert(bitmap, BitmapPixelFormat.GRAY8)
    buf = bitmap.lock_buffer(BitmapBufferAccessMode.READ)
    ref = buf.create_reference()
    try:
        plan = buf.get_plane_description(0)
        with memoryview(ref) as mv:
            a = np.frombuffer(mv, dtype=np.uint8)
            img = a[plan.start_index: plan.start_index + plan.stride * plan.height]
            img = img.reshape(plan.height, plan.stride)[:, : plan.width].copy()
            del a
    finally:
        ref.close()
        buf.close()
    return img


class IrCamera:
    """Gedraagt zich als cv2.VideoCapture (isOpened, read, release), zodat
    videobron.Videobron er gewoon mee werkt."""

    def __init__(self, open_timeout_s: float = 10.0):
        self._slot = threading.Condition()
        self._beeld: np.ndarray | None = None
        self._nummer = 0
        self._gelezen = 0
        self._stop = threading.Event()
        self._klaar = threading.Event()
        self._open = False
        self.naam = ""
        self.fout = ""
        self._thread = threading.Thread(target=lambda: asyncio.run(self._draai()), daemon=True)
        self._thread.start()
        self._klaar.wait(open_timeout_s)

    async def _draai(self) -> None:
        try:
            from winrt.windows.media.capture import (
                MediaCapture, MediaCaptureInitializationSettings, MediaCaptureMemoryPreference,
                MediaCaptureSharingMode, StreamingCaptureMode,
            )
            gevonden = await _zoek_ir()
            if gevonden is None:
                self.fout = "geen infraroodcamera gevonden"
                return
            groep, info = gevonden
            self.naam = groep.display_name
            mc = MediaCapture()
            s = MediaCaptureInitializationSettings()
            s.source_group = groep
            s.sharing_mode = MediaCaptureSharingMode.EXCLUSIVE_CONTROL
            s.memory_preference = MediaCaptureMemoryPreference.CPU
            s.streaming_capture_mode = StreamingCaptureMode.VIDEO
            await mc.initialize_async(s)
            lezer = await mc.create_frame_reader_async(mc.frame_sources[info.id])
            await lezer.start_async()
        except Exception as e:  # noqa: BLE001 - bijv. camera bezet of geen toestemming
            self.fout = str(e) or type(e).__name__
            return
        finally:
            self._klaar.set()

        self._open = True
        vorige = None
        try:
            while not self._stop.is_set():
                frame = lezer.try_acquire_latest_frame()
                video = frame.video_media_frame if frame else None
                if video is None or video.software_bitmap is None or frame.system_relative_time == vorige:
                    await asyncio.sleep(0.005)
                    continue
                vorige = frame.system_relative_time
                ir = video.infrared_media_frame
                if ir is not None and not ir.is_illuminated:
                    continue  # beeld zonder IR-lampje: overslaan
                beeld = cv2.cvtColor(_naar_grijs(video.software_bitmap), cv2.COLOR_GRAY2BGR)
                with self._slot:
                    self._beeld, self._nummer = beeld, self._nummer + 1
                    self._slot.notify_all()
        finally:
            self._open = False
            try:
                await lezer.stop_async()
            finally:
                mc.close()
            with self._slot:
                self._slot.notify_all()

    def isOpened(self) -> bool:  # noqa: N802 - zelfde naam als cv2.VideoCapture
        return self._open

    def read(self) -> tuple[bool, np.ndarray | None]:
        """Wacht op een nieuw beeld (net als een echte camera)."""
        tot = time.monotonic() + WACHT_OP_BEELD_S
        with self._slot:
            while self._nummer == self._gelezen and self._open:
                over = tot - time.monotonic()
                if over <= 0:
                    return False, None
                self._slot.wait(over)
            if self._nummer == self._gelezen:
                return False, None
            self._gelezen = self._nummer
            return True, self._beeld

    def release(self) -> None:
        self._stop.set()
        self._thread.join(timeout=3)
