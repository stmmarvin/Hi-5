"""Local browser app for reviewing emergency-vehicle labels and model results."""
from __future__ import annotations

import argparse
import json
import math
import mimetypes
import os
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = ROOT / "data" / "emergency_vehicles"
STATIC_ROOT = Path(__file__).with_name("web_static")
TRAINED_MODEL = ROOT / "models" / "emergency_vehicle_best.pt"
BASE_MODEL = "yolo11n.pt"
SPLITS = {"train", "val", "test"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
CLASS_NAMES = ("ambulance", "politie", "brandweer", "voertuig")
COCO_VEHICLE_IDS = (2, 3, 5, 7)
MAX_BODY_SIZE = 2_000_000
_models: dict[str, object] = {}
_save_lock = threading.Lock()


def _image_path(split: str, filename: str) -> Path:
    if split not in SPLITS:
        raise ValueError("split must be train, val, or test.")
    if not isinstance(filename, str) or Path(filename).name != filename:
        raise ValueError("image name must be a file name, not a path.")
    path = DATA_ROOT / "images" / split / filename
    if path.suffix.lower() not in IMAGE_EXTENSIONS:
        raise ValueError("unsupported image type.")
    if not path.is_file():
        raise FileNotFoundError(f"Image not found: {filename}")
    return path


def _valid_box(class_id: object, x: object, y: object, width: object, height: object) -> dict:
    if isinstance(class_id, bool) or not isinstance(class_id, int):
        raise ValueError("classId must be an integer.")
    if not 0 <= class_id < len(CLASS_NAMES):
        raise ValueError("classId is outside the configured class range.")
    coordinates = (x, y, width, height)
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in coordinates):
        raise ValueError("box coordinates must be numbers.")
    x, y, width, height = (float(value) for value in coordinates)
    if not all(math.isfinite(value) for value in (x, y, width, height)):
        raise ValueError("box coordinates must be finite.")
    if not 0 <= x <= 1 or not 0 <= y <= 1 or not 0 < width <= 1 or not 0 < height <= 1:
        raise ValueError("box coordinates must be normalized between 0 and 1.")
    if x - width / 2 < 0 or y - height / 2 < 0 or x + width / 2 > 1 or y + height / 2 > 1:
        raise ValueError("box must fit inside the image.")
    return {"classId": class_id, "x": x, "y": y, "width": width, "height": height}


def _read_labels(split: str, filename: str) -> list[dict]:
    image_path = _image_path(split, filename)
    label_path = DATA_ROOT / "labels" / split / f"{image_path.stem}.txt"
    if not label_path.is_file():
        return []
    boxes = []
    for line_number, line in enumerate(label_path.read_text(encoding="utf-8").splitlines(), 1):
        values = line.split()
        if len(values) != 5:
            raise ValueError(f"{label_path.name}:{line_number} must contain five YOLO values.")
        try:
            class_id = int(values[0])
            coordinates = [float(value) for value in values[1:]]
        except ValueError as exc:
            raise ValueError(f"{label_path.name}:{line_number} contains invalid numbers.") from exc
        boxes.append(_valid_box(class_id, *coordinates))
    return boxes


def _label_path(split: str, filename: str) -> Path:
    image_path = _image_path(split, filename)
    return DATA_ROOT / "labels" / split / f"{image_path.stem}.txt"


def _draft_path(split: str, filename: str) -> Path:
    image_path = _image_path(split, filename)
    return DATA_ROOT / "labels" / ".drafts" / split / f"{image_path.stem}.json"


def _class_id(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("classId must be an integer.")
    if not 0 <= value < len(CLASS_NAMES):
        raise ValueError("classId is outside the configured class range.")
    return value


def _validated_boxes(boxes: object) -> list[dict]:
    if not isinstance(boxes, list) or len(boxes) > 300:
        raise ValueError("boxes must be a list with no more than 300 items.")
    validated = []
    for item in boxes:
        if not isinstance(item, dict):
            raise ValueError("each box must be an object with classId and normalized coordinates.")
        box = _valid_box(
            item.get("classId"),
            item.get("x"),
            item.get("y"),
            item.get("width"),
            item.get("height"),
        )
        if "confidence" in item:
            confidence = item["confidence"]
            if (
                isinstance(confidence, bool)
                or not isinstance(confidence, (int, float))
                or not math.isfinite(confidence)
                or not 0 <= confidence <= 1
            ):
                raise ValueError("box confidence must be between 0 and 1.")
            box["confidence"] = float(confidence)
        validated.append(box)
    return validated


def _read_draft(split: str, filename: str) -> dict | None:
    draft_path = _draft_path(split, filename)
    if not draft_path.is_file():
        return None
    try:
        draft = json.loads(draft_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{draft_path.name} contains invalid draft JSON.") from exc
    if not isinstance(draft, dict):
        raise ValueError(f"{draft_path.name} must contain a JSON object.")
    boxes = _validated_boxes(draft.get("boxes"))
    default_class = _class_id(draft.get("defaultClass", 3))
    no_vehicle = draft.get("noVehicleDetected", not boxes)
    if not isinstance(no_vehicle, bool):
        raise ValueError(f"{draft_path.name} has an invalid noVehicleDetected value.")
    return {
        "boxes": boxes,
        "defaultClass": default_class,
        "noVehicleDetected": no_vehicle,
    }


def _write_draft(
    split: str,
    filename: str,
    boxes: object,
    default_class: object,
    *,
    overwrite: bool = False,
) -> tuple[dict, bool]:
    validated = _validated_boxes(boxes)
    default_class = _class_id(default_class)
    draft_path = _draft_path(split, filename)
    with _save_lock:
        if draft_path.is_file() and not overwrite:
            existing = _read_draft(split, filename)
            if existing is None:
                raise OSError(f"Draft disappeared while saving: {draft_path.name}")
            return existing, False
        draft = {
            "boxes": validated,
            "defaultClass": default_class,
            "noVehicleDetected": not validated,
        }
        draft_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=draft_path.parent,
            suffix=".tmp",
            delete=False,
        ) as temporary:
            json.dump(draft, temporary)
            temporary.write("\n")
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, draft_path)
    return draft, True


def _approved_keys() -> set[str]:
    manifest = DATA_ROOT / "labels" / ".approved.json"
    if not manifest.is_file():
        return set()
    values = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
        raise ValueError("approved-label manifest must contain a list of file names.")
    return set(values)


def _write_approved_keys(keys: set[str]) -> None:
    manifest = DATA_ROOT / "labels" / ".approved.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=manifest.parent,
        suffix=".tmp",
        delete=False,
    ) as temporary:
        json.dump(sorted(keys), temporary)
        temporary.write("\n")
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, manifest)


def _save_labels(split: str, filename: str, boxes: object) -> int:
    image_path = _image_path(split, filename)
    validated = _validated_boxes(boxes)
    label_path = DATA_ROOT / "labels" / split / f"{image_path.stem}.txt"
    label_path.parent.mkdir(parents=True, exist_ok=True)
    contents = "".join(
        f"{box['classId']} {box['x']:.6f} {box['y']:.6f} "
        f"{box['width']:.6f} {box['height']:.6f}\n"
        for box in validated
    )
    with _save_lock:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=label_path.parent,
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary.write(contents)
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, label_path)
        approved = _approved_keys()
        approved.add(f"{split}/{label_path.name}")
        _write_approved_keys(approved)
    return len(validated)


def _label_details(split: str, filename: str, approved: set[str] | None = None) -> dict:
    image_path = _image_path(split, filename)
    label_path = DATA_ROOT / "labels" / split / f"{image_path.stem}.txt"
    approved = _approved_keys() if approved is None else approved
    reviewed = f"{split}/{label_path.name}" in approved and label_path.is_file()
    try:
        draft = _read_draft(split, filename)
    except ValueError as exc:
        return {
            "filename": filename,
            "boxes": [],
            "saved": label_path.is_file(),
            "reviewed": False,
            "draft": False,
            "hasExistingLabels": label_path.is_file(),
            "noVehicleDetected": False,
            "status": "invalid",
            "annotationError": str(exc),
        }
    if draft is not None:
        return {
            "filename": filename,
            "boxes": draft["boxes"],
            "saved": label_path.is_file(),
            "reviewed": False,
            "draft": True,
            "hasExistingLabels": label_path.is_file(),
            "noVehicleDetected": draft["noVehicleDetected"],
            "status": "draft",
        }
    try:
        boxes = _read_labels(split, filename) if label_path.is_file() else []
    except ValueError as exc:
        return {
            "filename": filename,
            "boxes": [],
            "saved": True,
            "reviewed": False,
            "draft": False,
            "hasExistingLabels": True,
            "noVehicleDetected": False,
            "status": "invalid",
            "annotationError": str(exc),
        }
    is_draft = label_path.is_file() and not reviewed
    return {
        "filename": filename,
        "boxes": boxes,
        "saved": label_path.is_file(),
        "reviewed": reviewed,
        "draft": is_draft,
        "hasExistingLabels": label_path.is_file(),
        "noVehicleDetected": reviewed and not boxes,
        "status": "reviewed" if reviewed else ("draft" if is_draft else "unprocessed"),
    }


def _image_names(split: str) -> list[str]:
    if split not in SPLITS:
        raise ValueError("split must be train, val, or test.")
    image_dir = DATA_ROOT / "images" / split
    if not image_dir.is_dir():
        return []
    return sorted(
        path.name for path in image_dir.iterdir()
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )


def _approve_images(split: str, names: object, overwrite_existing: object) -> dict:
    if split not in SPLITS:
        raise ValueError("split must be train, val, or test.")
    if not isinstance(names, list) or not names or len(names) > 500:
        raise ValueError("names must contain between 1 and 500 image names.")
    if any(not isinstance(name, str) for name in names):
        raise ValueError("each name must be an image file name.")
    if not isinstance(overwrite_existing, bool):
        raise ValueError("overwriteExisting must be a boolean.")
    names = list(dict.fromkeys(names))
    for filename in names:
        _image_path(split, filename)

    approved_names = []
    skipped_existing = []
    skipped_no_draft = []
    already_approved = []
    skipped_invalid = []
    for filename in names:
        image_path = _image_path(split, filename)
        label_path = DATA_ROOT / "labels" / split / f"{image_path.stem}.txt"
        draft_path = _draft_path(split, filename)
        approved_key = f"{split}/{label_path.name}"
        approved = _approved_keys()
        try:
            draft = _read_draft(split, filename)
        except ValueError:
            skipped_invalid.append(filename)
            continue

        if draft is None:
            if not label_path.is_file():
                skipped_no_draft.append(filename)
            else:
                try:
                    _read_labels(split, filename)
                except ValueError:
                    skipped_invalid.append(filename)
                    continue
                if approved_key in approved:
                    already_approved.append(filename)
                    continue
                with _save_lock:
                    approved = _approved_keys()
                    approved.add(approved_key)
                    _write_approved_keys(approved)
                approved_names.append(filename)
            continue

        if label_path.is_file() and not overwrite_existing:
            skipped_existing.append(filename)
            continue

        _save_labels(split, filename, draft["boxes"])
        draft_path.unlink(missing_ok=True)
        approved_names.append(filename)

    return {
        "approved": approved_names,
        "skippedExisting": skipped_existing,
        "skippedNoDraft": skipped_no_draft,
        "skippedInvalid": skipped_invalid,
        "alreadyApproved": already_approved,
    }


def _load_model(model_kind: str):
    from ultralytics import YOLO

    if model_kind == "pretrained":
        weights = ROOT / BASE_MODEL
        model_key = str(weights) if weights.is_file() else BASE_MODEL
    elif model_kind == "trained":
        if not TRAINED_MODEL.is_file():
            raise FileNotFoundError("The trained emergency-vehicle model is not available yet.")
        model_key = str(TRAINED_MODEL)
        weights = TRAINED_MODEL
    else:
        raise ValueError("model must be pretrained or trained.")

    if model_key not in _models:
        _models[model_key] = YOLO(str(weights) if model_kind == "trained" or weights.is_file() else BASE_MODEL)
    return _models[model_key]


def _predict(path: Path, model_kind: str, confidence: float = 0.25) -> list[dict]:
    if not 0 <= confidence <= 1:
        raise ValueError("confidence must be between 0 and 1.")
    model = _load_model(model_kind)
    classes = list(COCO_VEHICLE_IDS) if model_kind == "pretrained" else None
    result = model.predict(
        str(path),
        conf=confidence,
        imgsz=640,
        classes=classes,
        verbose=False,
    )[0]
    if result.boxes is None:
        return []

    detections = []
    for box, score, raw_class_id in zip(
        result.boxes.xywhn.tolist(),
        result.boxes.conf.tolist(),
        result.boxes.cls.tolist(),
    ):
        model_class_id = int(raw_class_id)
        if model_kind == "pretrained":
            class_name = str(model.names[model_class_id])
            class_id = 3
        else:
            class_id = model_class_id
            class_name = str(model.names[model_class_id])
        detections.append({
            **_valid_box(class_id, *(float(value) for value in box)),
            "name": class_name,
            "confidence": float(score),
        })
    return detections


def _json_bytes(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


class _Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, data: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status: int, payload: dict) -> None:
        self._send(status, _json_bytes(payload), "application/json; charset=utf-8")

    def _error(self, error: Exception) -> None:
        if isinstance(error, FileNotFoundError):
            self._json(404, {"error": str(error)})
        elif isinstance(error, (ValueError, TypeError, KeyError)):
            self._json(400, {"error": str(error)})
        else:
            print(f"Emergency-vehicle web error: {error}", file=sys.stderr)
            self._json(500, {"error": f"Request failed: {error}"})

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("invalid Content-Length.") from exc
        if length <= 0 or length > MAX_BODY_SIZE:
            raise ValueError("request body is empty or too large.")
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("request body must be valid JSON.") from exc
        if not isinstance(payload, dict):
            raise ValueError("request body must be a JSON object.")
        return payload

    def do_GET(self) -> None:  # noqa: N802
        request = urlparse(self.path)
        query = parse_qs(request.query)
        try:
            if request.path == "/":
                self._send(200, (STATIC_ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
                return
            if request.path in {"/app.js", "/style.css"}:
                asset = STATIC_ROOT / request.path.lstrip("/")
                content_type = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
                if content_type.startswith("text/") or content_type == "application/javascript":
                    content_type += "; charset=utf-8"
                self._send(200, asset.read_bytes(), content_type)
                return
            if request.path == "/api/status":
                self._json(200, {
                    "classes": list(CLASS_NAMES),
                    "trainedModelAvailable": TRAINED_MODEL.is_file(),
                    "baseModel": BASE_MODEL,
                })
                return
            if request.path == "/api/images":
                split = query.get("split", [""])[0]
                self._json(200, {"split": split, "images": _image_names(split)})
                return
            if request.path in {"/api/gallery", "/api/progress"}:
                split = query.get("split", [""])[0]
                names = _image_names(split)
                approved = _approved_keys()
                items = [_label_details(split, name, approved) for name in names]
                if request.path == "/api/gallery":
                    self._json(200, {"split": split, "images": items})
                    return

                class_progress = [
                    {
                        "classId": class_id,
                        "name": class_name,
                        "approvedBoxes": 0,
                        "draftBoxes": 0,
                        "approvedImages": 0,
                        "draftImages": 0,
                    }
                    for class_id, class_name in enumerate(CLASS_NAMES)
                ]
                approved_images = draft_images = invalid_images = no_vehicle_images = 0
                for item in items:
                    if item["reviewed"]:
                        approved_images += 1
                    elif item["draft"]:
                        draft_images += 1
                    elif item["status"] == "invalid":
                        invalid_images += 1
                    if item["noVehicleDetected"]:
                        no_vehicle_images += 1
                    for progress in class_progress:
                        class_boxes = [
                            box for box in item["boxes"]
                            if box["classId"] == progress["classId"]
                        ]
                        if item["reviewed"]:
                            progress["approvedBoxes"] += len(class_boxes)
                            progress["approvedImages"] += bool(class_boxes)
                        elif item["draft"]:
                            progress["draftBoxes"] += len(class_boxes)
                            progress["draftImages"] += bool(class_boxes)
                self._json(200, {
                    "split": split,
                    "totalImages": len(items),
                    "approvedImages": approved_images,
                    "draftImages": draft_images,
                    "invalidImages": invalid_images,
                    "unprocessedImages": len(items) - approved_images - draft_images - invalid_images,
                    "noVehicleDetectedImages": no_vehicle_images,
                    "classes": class_progress,
                })
                return
            if request.path in {"/api/image", "/api/labels"}:
                split = query.get("split", [""])[0]
                filename = query.get("name", [""])[0]
                image_path = _image_path(split, filename)
                if request.path == "/api/image":
                    content_type = mimetypes.guess_type(image_path.name)[0] or "application/octet-stream"
                    self._send(200, image_path.read_bytes(), content_type)
                else:
                    self._json(200, _label_details(split, filename))
                return
            self._json(404, {"error": "Not found."})
        except (ValueError, TypeError, KeyError, FileNotFoundError) as exc:
            self._error(exc)
        except OSError as exc:
            self._error(exc)

    def do_POST(self) -> None:  # noqa: N802
        request = urlparse(self.path)
        try:
            payload = self._read_json()
            if request.path == "/api/auto-label":
                split = payload.get("split")
                filename = payload.get("name")
                image_path = _image_path(split, filename)
                default_class = _class_id(payload.get("classId", 3))
                replace_draft = payload.get("replaceDrafts", False)
                if not isinstance(replace_draft, bool):
                    raise ValueError("replaceDrafts must be a boolean.")
                existing_draft = _read_draft(split, filename)
                if existing_draft is not None and not replace_draft:
                    self._json(200, {
                        **existing_draft,
                        "draft": True,
                        "saved": True,
                        "skipped": True,
                        "hasExistingLabels": _label_path(split, filename).is_file(),
                    })
                    return

                detections = _predict(image_path, "pretrained")
                boxes = []
                for detection in detections:
                    box = _valid_box(
                        default_class,
                        detection["x"],
                        detection["y"],
                        detection["width"],
                        detection["height"],
                    )
                    if "confidence" in detection:
                        box["confidence"] = detection["confidence"]
                    boxes.append(box)
                draft, saved = _write_draft(
                    split,
                    filename,
                    boxes,
                    default_class,
                    overwrite=replace_draft,
                )
                self._json(200, {
                    **draft,
                    "draft": True,
                    "saved": saved,
                    "skipped": not saved,
                    "hasExistingLabels": _label_path(split, filename).is_file(),
                })
                return
            if request.path == "/api/test":
                split = payload.get("split")
                filename = payload.get("name")
                image_path = _image_path(split, filename)
                model_kind = payload.get("model", "pretrained")
                if model_kind not in {"pretrained", "trained"}:
                    raise ValueError("model must be pretrained or trained.")
                self._json(200, {"detections": _predict(image_path, model_kind)})
                return
            if request.path == "/api/save-draft":
                split = payload.get("split")
                filename = payload.get("name")
                _image_path(split, filename)
                default_class = _class_id(payload.get("defaultClass", 3))
                draft, _ = _write_draft(
                    split,
                    filename,
                    payload.get("boxes"),
                    default_class,
                    overwrite=True,
                )
                self._json(200, {"saved": True, **draft})
                return
            if request.path == "/api/save":
                split = payload.get("split")
                filename = payload.get("name")
                _image_path(split, filename)
                overwrite_existing = payload.get("overwriteExisting", False)
                if not isinstance(overwrite_existing, bool):
                    raise ValueError("overwriteExisting must be a boolean.")
                if _label_path(split, filename).is_file() and not overwrite_existing:
                    self._json(409, {
                        "error": "Existing labels are preserved. Set overwriteExisting to true to replace them."
                    })
                    return
                count = _save_labels(split, filename, payload.get("boxes"))
                _draft_path(split, filename).unlink(missing_ok=True)
                self._json(200, {"saved": True, "count": count})
                return
            if request.path == "/api/approve":
                result = _approve_images(
                    payload.get("split"),
                    payload.get("names"),
                    payload.get("overwriteExisting", False),
                )
                self._json(200, result)
                return
            self._json(404, {"error": "Not found."})
        except (ValueError, TypeError, KeyError, FileNotFoundError) as exc:
            self._error(exc)
        except Exception as exc:
            self._error(exc)

    def log_message(self, format: str, *args) -> None:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Review emergency-vehicle labels in a local browser.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535.")

    server = ThreadingHTTPServer(("127.0.0.1", args.port), _Handler)
    address = f"http://127.0.0.1:{args.port}"
    print(f"Emergency-vehicle annotation and test app: {address} (Ctrl+C to stop)", flush=True)
    if not args.no_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
