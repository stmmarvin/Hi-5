import sys
from types import SimpleNamespace

import numpy as np
import pytest

from emergency_vehicle.inference import EmergencyVehicleDetector


def test_detector_loads_its_own_weights_and_returns_named_detections(tmp_path, monkeypatch):
    weights = tmp_path / "emergency_vehicle_best.pt"
    weights.touch()
    loaded_paths = []

    class FakeModel:
        def __init__(self, path):
            loaded_paths.append(path)

        def __call__(self, image, **kwargs):
            assert kwargs == {"conf": 0.4, "verbose": False}
            boxes = SimpleNamespace(
                xyxy=SimpleNamespace(tolist=lambda: [[1.9, 2.1, 30.8, 40.2]]),
                conf=SimpleNamespace(tolist=lambda: [0.91]),
                cls=SimpleNamespace(tolist=lambda: [2]),
            )
            return [SimpleNamespace(names={2: "Brandweer"}, boxes=boxes)]

    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(YOLO=FakeModel))
    detector = EmergencyVehicleDetector(weights)

    detections = detector.detect(np.zeros((10, 10, 3)), confidence=0.4)

    assert loaded_paths == [str(weights)]
    assert [(d.klasse, d.conf, d.box) for d in detections] == [
        ("brandweer", 0.91, (1, 2, 30, 40))
    ]


def test_detector_reports_missing_emergency_weights_without_fallback(tmp_path):
    with pytest.raises(FileNotFoundError, match="emergency_vehicle_best.pt"):
        EmergencyVehicleDetector(tmp_path / "emergency_vehicle_best.pt")


def test_detector_rejects_license_plate_weights(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    plate_weights = tmp_path / "models" / "best.pt"
    plate_weights.parent.mkdir()
    plate_weights.touch()

    with pytest.raises(ValueError, match="license-plate weights"):
        EmergencyVehicleDetector(plate_weights)
