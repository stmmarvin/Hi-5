"""YOLO: kenteken (en optioneel EU-strook) vinden in de foto."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from kenteken import config


@dataclass(frozen=True)
class Detectie:
    klasse: str
    conf: float
    box: tuple[int, int, int, int]  # x1, y1, x2, y2


@lru_cache(maxsize=1)
def _model(pad: str):
    if not Path(pad).exists():
        raise FileNotFoundError(
            f"YOLO-model niet gevonden: {pad}. Train eerst een model (train.py) "
            "en zet best.pt in de map models/."
        )
    from ultralytics import YOLO
    return YOLO(pad)


def laad_model() -> None:
    _model(config.MODEL_PAD)


def detecteer(img: np.ndarray) -> list[Detectie]:
    res = _model(config.MODEL_PAD)(img, conf=config.MIN_DETECTIE_CONF, verbose=False)[0]
    namen = res.names
    return [
        Detectie(str(namen[int(k)]).lower(), float(c), tuple(int(v) for v in box))
        for box, c, k in zip(res.boxes.xyxy.tolist(), res.boxes.conf.tolist(), res.boxes.cls.tolist())
    ]


def is_kenteken(d: Detectie) -> bool:
    return "plate" in d.klasse or d.klasse == "kenteken"


def is_eu_band(d: Detectie) -> bool:
    return "band" in d.klasse


def ligt_binnen(binnen: tuple[int, int, int, int], buiten: tuple[int, int, int, int]) -> bool:
    cx, cy = (binnen[0] + binnen[2]) / 2, (binnen[1] + binnen[3]) / 2
    return buiten[0] <= cx <= buiten[2] and buiten[1] <= cy <= buiten[3]
