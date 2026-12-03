"""De AI in een eigen proces, zodat het camerabeeld nooit op de AI hoeft te wachten.

(PaddleOCR houdt tijdens het lezen heel Python bezet; een thread is dan niet genoeg.)
"""
from __future__ import annotations

import multiprocessing as mp
import signal


def _werker(pijp) -> None:
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl + C regelt het hoofdprogramma
    try:
        from kenteken.pipeline import laad_modellen, lees_kenteken
        laad_modellen()
    except Exception as e:  # noqa: BLE001
        pijp.send(("fout", str(e)))
        return
    pijp.send(("klaar", None))
    while True:
        try:
            beeld = pijp.recv()
        except (EOFError, OSError):
            return  # hoofdprogramma is gestopt
        try:
            antwoord = ("ok", lees_kenteken(beeld))
        except Exception as e:  # noqa: BLE001
            antwoord = ("fout", str(e))
        try:
            pijp.send(antwoord)
        except OSError:
            return


class AiProces:
    def __init__(self, werker=_werker):
        self._werker = werker
        self._start()

    def _start(self) -> None:
        ctx = mp.get_context("spawn")  # werkt op Windows, Mac en Linux hetzelfde
        self._pijp, kant = ctx.Pipe()
        self._proces = ctx.Process(target=self._werker, args=(kant,), daemon=True)
        self._proces.start()
        kant.close()
        self._klaar = False

    def wacht_tot_klaar(self) -> None:
        """Wacht tot de modellen geladen zijn; RuntimeError als dat mislukt."""
        if self._klaar:
            return
        try:
            soort, inhoud = self._pijp.recv()
        except (EOFError, OSError) as e:
            raise RuntimeError("AI-proces is gestopt") from e
        if soort != "klaar":
            raise RuntimeError(inhoud)
        self._klaar = True

    def lees(self, beeld):
        """Als lees_kenteken(), maar in het andere proces. Start dat opnieuw als het gestopt is."""
        if not self._proces.is_alive():
            self._pijp.close()
            self._start()
        self.wacht_tot_klaar()
        try:
            self._pijp.send(beeld)
            soort, inhoud = self._pijp.recv()
        except (EOFError, OSError) as e:
            raise RuntimeError("AI-proces is gestopt") from e
        if soort != "ok":
            raise RuntimeError(inhoud)
        return inhoud

    def sluit(self) -> None:
        self._proces.terminate()
        self._proces.join(timeout=3)
        self._pijp.close()
