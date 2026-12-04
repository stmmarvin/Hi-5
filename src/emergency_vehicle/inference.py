"""YOLO inference for the independent emergency-vehicle detector."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np

DEFAULT_MODEL_PATH = Path(
    os.getenv("EMERGENCY_VEHICLE_MODEL", "models/emergency_vehicle_best.pt")
)
PLATE_MODEL_PATH = Path("models/best.pt")


@dataclass(frozen=True)
class Detection:
    klasse: str
    conf: float
    box: tuple[int, int, int, int]


class EmergencyVehicleDetector:
    def __init__(self, model_path: str | Path = DEFAULT_MODEL_PATH):
        self.model_path = Path(model_path)
        if self.model_path.resolve() == PLATE_MODEL_PATH.resolve():
            raise ValueError("The license-plate weights cannot be used for emergency-vehicle detection.")
        if not self.model_path.is_file():
            raise FileNotFoundError(
                f"Emergency-vehicle model not found: {self.model_path}. "
                "Train it with train_emergency_vehicle.py first."
            )
        from ultralytics import YOLO

        self._model = YOLO(str(self.model_path))

    def detect(
        self,
        image: np.ndarray,
        confidence: float = 0.25,
        *,
        image_size: int = 640,
        augment: bool = False,
    ) -> list[Detection]:
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1.")
        if image_size <= 0:
            raise ValueError("image_size must be greater than 0.")

        result = self._model(
            image,
            conf=confidence,
            imgsz=image_size,
            augment=augment,
            verbose=False,
        )[0]
        if result.boxes is None:
            return []
        names = result.names
        return [
            Detection(
                str(names[int(class_id)]).lower(),
                float(conf),
                tuple(int(value) for value in box),
            )
            for box, conf, class_id in zip(
                result.boxes.xyxy.tolist(),
                result.boxes.conf.tolist(),
                result.boxes.cls.tolist(),
            )
        ]
