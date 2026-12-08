"""Local browser app for reviewing emergency-vehicle labels and model results."""
from __future__ import annotations

import argparse
import email.policy
import json
import math
import mimetypes
import os
import re
import subprocess
import sys
import tempfile
import threading
import webbrowser
from datetime import datetime
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from emergency_vehicle import dataset_manager
from emergency_vehicle.training_manager import TrainingJobManager, python_command

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = ROOT / "data" / "emergency_vehicles"
STATIC_ROOT = Path(__file__).with_name("web_static")
TRAINED_MODEL = ROOT / "models" / "emergency_vehicle_best.pt"
BASE_MODEL = "yolo11n.pt"
BASE_MODELS = ("yolo11n.pt", "yolo11s.pt")
SPLITS = {"train", "val", "test"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
CLASS_NAMES = ("ambulance", "politie", "brandweer", "voertuig")
COCO_VEHICLE_IDS = (2, 3, 5, 7)
MAX_BODY_SIZE = 2_000_000
MAX_UPLOAD_SIZE = 100 * 1024 * 1024
MAX_UPLOAD_FILE_SIZE = 20 * 1024 * 1024
_models: dict[str, object] = {}
_save_lock = threading.Lock()
_training = TrainingJobManager(ROOT)
_evaluation_lock = threading.RLock()
_evaluation_jobs: dict[str, dict] = {}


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


def _source_class(split: str, filename: str, manifest: dict | None = None) -> int:
    manifest = dataset_manager.load_manifest(DATA_ROOT) if manifest is None else manifest
    metadata = manifest["images"].get(f"{split}/{filename}", {})
    source_class = metadata.get("sourceClass") if isinstance(metadata, dict) else None
    if (
        isinstance(source_class, int)
        and not isinstance(source_class, bool)
        and source_class in range(len(CLASS_NAMES))
    ):
        return source_class
    try:
        draft = _read_draft(split, filename)
    except ValueError:
        draft = None
    if draft and draft["boxes"]:
        return draft["boxes"][0]["classId"]
    try:
        boxes = _read_labels(split, filename)
    except ValueError:
        boxes = []
    return boxes[0]["classId"] if boxes else 3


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
    scale = 1_000_000
    rows = []
    for box in validated:
        x_units = max(1, min(scale - 1, round(box["x"] * scale)))
        y_units = max(1, min(scale - 1, round(box["y"] * scale)))
        width_units = max(
            1,
            min(round(box["width"] * scale), 2 * min(x_units, scale - x_units)),
        )
        height_units = max(
            1,
            min(round(box["height"] * scale), 2 * min(y_units, scale - y_units)),
        )
        rows.append(
            f"{box['classId']} {x_units / scale:.6f} {y_units / scale:.6f} "
            f"{width_units / scale:.6f} {height_units / scale:.6f}\n"
        )
    contents = "".join(rows)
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


def _label_details(
    split: str,
    filename: str,
    approved: set[str] | None = None,
    manifest: dict | None = None,
) -> dict:
    image_path = _image_path(split, filename)
    label_path = DATA_ROOT / "labels" / split / f"{image_path.stem}.txt"
    approved = _approved_keys() if approved is None else approved
    source_class = _source_class(split, filename, manifest)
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
            "sourceClass": source_class,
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
            "sourceClass": source_class,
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
            "sourceClass": source_class,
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
        "sourceClass": source_class,
    }


def _image_names(split: str, class_id: int | None = None) -> list[str]:
    if split not in SPLITS:
        raise ValueError("split must be train, val, or test.")
    if class_id is not None:
        class_id = _class_id(class_id)
    image_dir = DATA_ROOT / "images" / split
    if not image_dir.is_dir():
        return []
    names = sorted(
        path.name for path in image_dir.iterdir()
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )
    if class_id is None:
        return names
    manifest = dataset_manager.load_manifest(DATA_ROOT)
    return [name for name in names if _source_class(split, name, manifest) == class_id]


def _dataset_stats() -> dict:
    approved = _approved_keys()
    manifest = dataset_manager.load_manifest(DATA_ROOT)
    all_items = []
    for split in sorted(SPLITS):
        for filename in _image_names(split):
            item = _label_details(split, filename, approved, manifest)
            item["split"] = split
            all_items.append(item)

    classes = []
    for class_id, name in enumerate(CLASS_NAMES):
        owned = [item for item in all_items if item["sourceClass"] == class_id]
        annotated = [
            item for item in owned
            if item["reviewed"] or item["boxes"] or item["hasExistingLabels"] or item["draft"]
        ]
        reviewed = [item for item in owned if item["reviewed"]]
        total = len(owned)
        classes.append({
            "classId": class_id,
            "name": name,
            "totalImportedImages": total,
            "annotatedImages": len(annotated),
            "unannotatedImages": total - len(annotated),
            "manuallyReviewedImages": len(reviewed),
            "readyForTrainingImages": sum(
                item["split"] in {"train", "val"} for item in reviewed
            ),
            "trainingImages": sum(item["split"] == "train" for item in owned),
            "validationImages": sum(item["split"] == "val" for item in owned),
            "testingImages": sum(item["split"] == "test" for item in owned),
            "totalBoundingBoxes": sum(
                box["classId"] == class_id
                for item in all_items
                for box in item["boxes"]
            ),
            "annotationCompletionPercent": round(100 * len(reviewed) / total, 1) if total else 0.0,
        })

    overall_total = sum(item["totalImportedImages"] for item in classes)
    overall_reviewed = sum(item["manuallyReviewedImages"] for item in classes)
    overall = {
        key: sum(item[key] for item in classes)
        for key in (
            "totalImportedImages",
            "annotatedImages",
            "unannotatedImages",
            "manuallyReviewedImages",
            "readyForTrainingImages",
            "trainingImages",
            "validationImages",
            "testingImages",
            "totalBoundingBoxes",
        )
    }
    overall["annotationCompletionPercent"] = (
        round(100 * overall_reviewed / overall_total, 1) if overall_total else 0.0
    )
    return {"classes": classes, "overall": overall}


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


def _checkpoint_options() -> list[dict]:
    options = [
        {
            "id": f"base:{name}",
            "name": f"{name} · general-purpose COCO model (not emergency-trained)",
            "kind": "pretrained",
            "phase": None,
            "testValidated": False,
            "startingCheckpoint": True,
        }
        for name in BASE_MODELS
    ]
    candidates = {TRAINED_MODEL}
    version_root = ROOT / "models" / "emergency_vehicle"
    if version_root.is_dir():
        candidates.update(version_root.rglob("*.pt"))
    runs_root = ROOT / "runs" / "emergency_vehicle"
    if runs_root.is_dir():
        candidates.update(runs_root.rglob("*.pt"))
    for path in sorted(candidates):
        if not path.is_file() or path.resolve() == (ROOT / "models" / "best.pt").resolve():
            continue
        relative = path.resolve().relative_to(ROOT.resolve()).as_posix()
        metadata_path = path.with_suffix(path.suffix + ".json")
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.is_file() else {}
        except json.JSONDecodeError:
            metadata = {}
        phase = metadata.get("phase") if isinstance(metadata.get("phase"), int) else None
        validated = bool(metadata.get("testValidated", False))
        verification = "test-validated" if validated else "not test-validated"
        label = f"Phase {phase} · {verification} · " if phase else f"Unverified · {verification} · "
        if "smoke_test" in path.name.lower():
            label = "Ordinary-vehicle smoke test · not emergency-validated · "
        options.append({
            "id": f"path:{relative}",
            "name": label + str(path.relative_to(ROOT)),
            "kind": "trained",
            "phase": phase,
            "testValidated": validated,
            "startingCheckpoint": True,
            "path": str(path.resolve()),
        })
    return options


def _query_class(query: dict[str, list[str]]) -> int | None:
    value = query.get("classId", [""])[0]
    if not value:
        return None
    try:
        return _class_id(int(value))
    except (TypeError, ValueError) as exc:
        raise ValueError("classId must be an integer from 0 to 3.") from exc


def _upload_ratios(fields: dict[str, list[str]]) -> dict[str, float]:
    manifest = dataset_manager.load_manifest(DATA_ROOT)
    if "ratios" in fields:
        try:
            ratios = json.loads(fields["ratios"][-1])
        except json.JSONDecodeError as exc:
            raise ValueError("ratios must be valid JSON.") from exc
        if not isinstance(ratios, dict):
            raise ValueError("ratios must be an object.")
    else:
        ratios = manifest["splitRatios"]
    try:
        return {split: float(ratios[split]) for split in ("train", "val", "test")}
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("ratios must contain train, val, and test percentages.") from exc


def _test_image_path(test_id: str) -> Path:
    if not isinstance(test_id, str) or not re.fullmatch(r"[a-f0-9]{24}", test_id):
        raise ValueError("Invalid test image ID.")
    directory = ROOT / "runs" / "emergency_vehicle" / "test_inputs"
    matches = [path for path in directory.glob(f"{test_id}.*") if path.is_file()]
    if len(matches) != 1:
        raise FileNotFoundError("Test image not found.")
    return matches[0]


def _evaluation_worker(job_id: str, command: list[str], output_path: Path, log_path: Path) -> None:
    state = {"jobId": job_id, "status": "running", "logs": ""}
    with _evaluation_lock:
        _evaluation_jobs[job_id] = dict(state)
    try:
        with log_path.open("ab") as log:
            process = subprocess.Popen(
                command,
                cwd=ROOT,
                stdout=log,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
            )
            return_code = process.wait()
        if return_code != 0:
            state["status"] = "failed"
            state["error"] = f"Evaluation exited with status {return_code}."
        elif output_path.is_file():
            state["status"] = "completed"
            state["result"] = json.loads(output_path.read_text(encoding="utf-8"))
        else:
            state["status"] = "failed"
            state["error"] = "Evaluation completed without a result file."
    except (OSError, json.JSONDecodeError) as exc:
        state["status"] = "failed"
        state["error"] = str(exc)
    if log_path.is_file():
        with log_path.open("r", encoding="utf-8", errors="replace") as log:
            state["logs"] = "".join(log.readlines()[-80:])
    with _evaluation_lock:
        _evaluation_jobs[job_id] = state


def _training_command(
    *,
    phase: int,
    job_id: str,
    model: str,
    checkpoint_id: str,
    epochs: int,
    batch: int,
    imgsz: int,
    device: str,
    patience: int,
    resume: str | None = None,
) -> tuple[list[str], dict]:
    if isinstance(phase, bool) or not isinstance(phase, int) or phase not in range(1, 5):
        raise ValueError("phase must be between 1 and 4.")
    if model not in BASE_MODELS:
        raise ValueError("baseModel must be YOLO11n or YOLO11s.")
    integers = (epochs, batch, imgsz, patience)
    if any(isinstance(value, bool) or not isinstance(value, int) for value in integers):
        raise ValueError("epochs, batch size, image resolution, and patience must be integers.")
    if not 1 <= epochs <= 1000 or not 1 <= batch <= 128:
        raise ValueError("epochs must be 1–1000 and batch size 1–128.")
    if not 128 <= imgsz <= 2048 or imgsz % 32 or not 0 <= patience <= 100:
        raise ValueError("image resolution must be a multiple of 32 from 128–2048 and patience 0–100.")
    if device not in {"auto", "cpu", "0"}:
        raise ValueError("device must be auto, cpu, or 0.")

    option = _checkpoint_by_id(checkpoint_id)
    if resume:
        resume_path = Path(resume).resolve()
        if not resume_path.is_file() or not resume_path.is_relative_to(
            (ROOT / "runs" / "emergency_vehicle").resolve()
        ):
            raise ValueError("Resume checkpoint must be an existing emergency-vehicle run checkpoint.")
        initial_weights = ["--resume", str(resume_path)]
        starting_checkpoint = str(resume_path)
    elif option["kind"] == "pretrained":
        initial_weights = ["--model", checkpoint_id.split(":", 1)[1]]
        starting_checkpoint = checkpoint_id
    else:
        checkpoint_path = Path(option["path"]).resolve()
        if checkpoint_path.resolve() == (ROOT / "models" / "best.pt").resolve():
            raise ValueError("License-plate weights cannot be used for emergency training.")
        initial_weights = ["--pretrained", str(checkpoint_path)]
        starting_checkpoint = str(checkpoint_path)

    output = (
        ROOT
        / "models"
        / "emergency_vehicle"
        / f"phase-{phase}-{datetime.now():%Y%m%d-%H%M%S}-{job_id}.pt"
    )
    job_dir = _training.jobs_root / job_id
    script = ROOT / "train_emergency_vehicle.py"
    command = python_command(script, [
        *initial_weights,
        "--phase", str(phase),
        "--epochs", str(epochs),
        "--batch", str(batch),
        "--imgsz", str(imgsz),
        "--patience", str(patience),
        "--output", str(output),
        "--run-name", f"phase-{phase}-{job_id}",
        "--progress-file", str(job_dir / "progress.json"),
        "--stop-file", str(job_dir / "stop"),
        *(["--device", device] if device != "auto" else []),
    ])
    return command, {
        "phase": phase,
        "output": str(output),
        "resumeFrom": starting_checkpoint if resume else None,
        "startingCheckpoint": starting_checkpoint,
    }


def _start_evaluation(checkpoint_id: str, phase: int, split: str, device: str) -> dict:
    if split not in {"val", "test"}:
        raise ValueError("Evaluation split must be val or test.")
    if device not in {"auto", "cpu", "0"}:
        raise ValueError("device must be auto, cpu, or 0.")
    if isinstance(phase, bool) or not isinstance(phase, int) or phase not in range(1, 5):
        raise ValueError("phase must be between 1 and 4.")
    option = _checkpoint_by_id(checkpoint_id)
    if option["kind"] != "trained":
        raise ValueError("Evaluation requires a saved emergency-vehicle checkpoint.")

    job_id = uuid4().hex[:24]
    directory = ROOT / "runs" / "emergency_vehicle" / "evaluations"
    directory.mkdir(parents=True, exist_ok=True)
    output_path = directory / f"{job_id}.json"
    log_path = directory / f"{job_id}.log"
    command = python_command(ROOT / "evaluate_emergency_vehicle.py", [
        "--model", option["path"],
        "--phase", str(phase),
        "--split", split,
        "--json-output", str(output_path),
        "--run-name", f"evaluation-{split}-{job_id}",
        *(["--device", device] if device != "auto" else []),
    ])
    with _evaluation_lock:
        if any(job.get("status") in {"starting", "running"} for job in _evaluation_jobs.values()):
            raise RuntimeError("An evaluation is already running.")
        _evaluation_jobs[job_id] = {"jobId": job_id, "status": "starting", "logs": ""}
    thread = threading.Thread(
        target=_evaluation_worker,
        args=(job_id, command, output_path, log_path),
        name=f"emergency-evaluation-{job_id}",
        daemon=True,
    )
    thread.start()
    return {"jobId": job_id, "status": "starting"}


def _checkpoint_by_id(checkpoint_id: str) -> dict:
    for option in _checkpoint_options():
        if option["id"] == checkpoint_id:
            return option
    raise ValueError("Unknown model checkpoint.")


def _load_model(model_kind: str, checkpoint_id: str | None = None):
    from ultralytics import YOLO

    if checkpoint_id:
        option = _checkpoint_by_id(checkpoint_id)
        if option["kind"] == "pretrained":
            base_name = checkpoint_id.split(":", 1)[1]
            weights = ROOT / base_name
            model_path = str(weights) if weights.is_file() else base_name
            model_kind = "pretrained"
        else:
            model_path = option["path"]
            model_kind = "trained"
        model_key = str(model_path)
    elif model_kind == "pretrained":
        weights = ROOT / BASE_MODEL
        model_path = str(weights) if weights.is_file() else BASE_MODEL
        model_key = str(model_path)
    elif model_kind == "trained":
        if not TRAINED_MODEL.is_file():
            raise FileNotFoundError("The trained emergency-vehicle model is not available yet.")
        model_path = str(TRAINED_MODEL)
        model_key = model_path
    else:
        raise ValueError("model must be pretrained or trained.")

    if model_key not in _models:
        _models[model_key] = YOLO(model_path)
    return _models[model_key]


def _predict(
    image: Path | str | object,
    model_kind: str,
    confidence: float = 0.25,
    checkpoint_id: str | None = None,
) -> list[dict]:
    if (
        isinstance(confidence, bool)
        or not isinstance(confidence, (int, float))
        or not math.isfinite(confidence)
        or not 0 <= confidence <= 1
    ):
        raise ValueError("confidence must be between 0 and 1.")
    if checkpoint_id:
        model_kind = _checkpoint_by_id(checkpoint_id)["kind"]
    model = _load_model(model_kind, checkpoint_id)
    classes = list(COCO_VEHICLE_IDS) if model_kind == "pretrained" else None
    result = model.predict(
        str(image) if isinstance(image, Path) else image,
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


def _multipart(self) -> tuple[dict[str, list[str]], list[tuple[str, bytes]]]:
    try:
        length = int(self.headers.get("Content-Length", "0"))
    except ValueError as exc:
        raise ValueError("invalid Content-Length.") from exc
    if length <= 0 or length > MAX_UPLOAD_SIZE:
        raise ValueError("Upload is empty or exceeds the 100 MiB request limit.")
    content_type = self.headers.get("Content-Type", "")
    if not content_type.lower().startswith("multipart/form-data"):
        raise ValueError("Expected a multipart/form-data upload.")
    body = self.rfile.read(length)
    message = BytesParser(policy=email.policy.default).parsebytes(
        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("ascii") + body
    )
    if not message.is_multipart():
        raise ValueError("Malformed multipart upload.")
    fields: dict[str, list[str]] = {}
    files = []
    for part in message.iter_parts():
        field_name = part.get_param("name", header="content-disposition")
        if not isinstance(field_name, str):
            continue
        payload = part.get_payload(decode=True) or b""
        filename = part.get_filename()
        if filename is not None:
            if field_name == "files" or field_name == "image":
                if len(payload) > MAX_UPLOAD_FILE_SIZE:
                    raise ValueError(f"{filename} exceeds the 20 MiB per-image limit.")
                files.append((filename, payload))
        else:
            charset = part.get_content_charset() or "utf-8"
            fields.setdefault(field_name, []).append(payload.decode(charset, errors="strict"))
    return fields, files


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
                    "trainedModelAvailable": any(
                        item["kind"] == "trained" for item in _checkpoint_options()
                    ),
                    "baseModel": BASE_MODEL,
                    "baseModels": list(BASE_MODELS),
                    "classTabs": [
                        {"classId": 3, "name": "Auto"},
                        {"classId": 1, "name": "Politie"},
                        {"classId": 0, "name": "Ambulance"},
                        {"classId": 2, "name": "Brandweer"},
                    ],
                })
                return
            if request.path == "/api/stats":
                self._json(200, _dataset_stats())
                return
            if request.path == "/api/splits":
                manifest = dataset_manager.load_manifest(DATA_ROOT)
                self._json(200, {
                    "ratios": manifest["splitRatios"],
                    "counts": {
                        split: len(_image_names(split))
                        for split in sorted(SPLITS)
                    },
                })
                return
            if request.path == "/api/checkpoints":
                self._json(200, {"checkpoints": _checkpoint_options()})
                return
            if request.path == "/api/training":
                self._json(200, _training.latest())
                return
            if request.path == "/api/training/jobs":
                self._json(200, {"jobs": _training.list_jobs()})
                return
            if request.path == "/api/evaluation":
                job_id = query.get("jobId", [""])[0]
                with _evaluation_lock:
                    current_job = _evaluation_jobs.get(job_id) if job_id else None
                    job = dict(current_job) if current_job else None
                self._json(200, job or {"status": "idle", "logs": ""})
                return
            if request.path == "/api/test-image":
                image_path = _test_image_path(query.get("testId", [""])[0])
                content_type = mimetypes.guess_type(image_path.name)[0] or "application/octet-stream"
                self._send(200, image_path.read_bytes(), content_type)
                return
            if request.path == "/api/evaluation-image":
                relative = query.get("path", [""])[0]
                if not relative or Path(relative).is_absolute():
                    raise ValueError("Invalid evaluation image path.")
                image_path = (ROOT / relative).resolve()
                if not image_path.is_relative_to((ROOT / "runs" / "emergency_vehicle").resolve()):
                    raise ValueError("Evaluation image path is outside the emergency-vehicle run directory.")
                if not image_path.is_file() or image_path.suffix.lower() != ".png":
                    raise FileNotFoundError("Evaluation image not found.")
                self._send(200, image_path.read_bytes(), "image/png")
                return
            if request.path == "/api/candidates":
                candidates_root = DATA_ROOT / "candidates"
                candidates = []
                if candidates_root.is_dir():
                    for metadata_path in sorted(candidates_root.glob("*.json")):
                        try:
                            item = json.loads(metadata_path.read_text(encoding="utf-8"))
                        except json.JSONDecodeError:
                            continue
                        candidates.append(item)
                self._json(200, {"candidates": candidates})
                return
            if request.path == "/api/images":
                split = query.get("split", [""])[0]
                class_id = _query_class(query)
                self._json(200, {"split": split, "classId": class_id, "images": _image_names(split, class_id)})
                return
            if request.path in {"/api/gallery", "/api/progress"}:
                split = query.get("split", [""])[0]
                class_id = _query_class(query) if request.path == "/api/gallery" else None
                names = _image_names(split, class_id)
                approved = _approved_keys()
                manifest = dataset_manager.load_manifest(DATA_ROOT)
                items = [_label_details(split, name, approved, manifest) for name in names]
                if request.path == "/api/gallery":
                    self._json(200, {"split": split, "classId": class_id, "images": items})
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
            if request.path in {"/api/import", "/api/import/check", "/api/test-upload", "/api/candidate"}:
                fields, files = _multipart(self)
                if request.path == "/api/import/check":
                    result = dataset_manager.check_images(
                        DATA_ROOT,
                        files,
                        lambda split, name: _source_class(split, name),
                    )
                    self._json(200, {"results": result})
                    return
                if request.path == "/api/import":
                    if not files:
                        raise ValueError("Select one or more images to import.")
                    try:
                        class_id = _class_id(int(fields.get("classId", [""])[-1]))
                    except (TypeError, ValueError) as exc:
                        raise ValueError("classId must be an integer from 0 to 3.") from exc
                    ratios = _upload_ratios(fields)
                    result = dataset_manager.import_images(
                        DATA_ROOT,
                        files,
                        class_id,
                        ratios,
                        lambda split, name: _source_class(split, name),
                    )
                    self._json(200, {"results": result})
                    return

                if request.path == "/api/test-upload":
                    if len(files) != 1:
                        raise ValueError("Upload exactly one image for model testing.")
                    original_name, content = files[0]
                    digest, _ = dataset_manager._signature(content)
                    extension = Path(original_name.replace("\\", "/")).suffix.lower()
                    if extension not in IMAGE_EXTENSIONS:
                        raise ValueError("Unsupported image type.")
                    test_id = uuid4().hex[:24]
                    test_root = ROOT / "runs" / "emergency_vehicle" / "test_inputs"
                    test_root.mkdir(parents=True, exist_ok=True)
                    image_path = test_root / f"{test_id}{extension}"
                    temporary = test_root / f".{test_id}.tmp"
                    temporary.write_bytes(content)
                    os.replace(temporary, image_path)
                    self._json(200, {
                        "testId": test_id,
                        "filename": Path(original_name.replace("\\", "/")).name,
                        "sha256": digest,
                        "imageUrl": f"/api/test-image?testId={test_id}",
                    })
                    return

                if len(files) != 0:
                    raise ValueError("Candidate correction uses the previously uploaded test image.")
                test_id = fields.get("testId", [""])[-1]
                source_image = _test_image_path(test_id)
                try:
                    boxes = json.loads(fields.get("boxes", ["[]"])[-1])
                    class_id = _class_id(int(fields.get("classId", ["3"])[-1]))
                except (json.JSONDecodeError, TypeError, ValueError) as exc:
                    raise ValueError("Candidate boxes or class are invalid.") from exc
                validated = _validated_boxes(boxes)
                candidate_id = uuid4().hex[:24]
                candidates_root = DATA_ROOT / "candidates"
                candidates_root.mkdir(parents=True, exist_ok=True)
                candidate_image = candidates_root / f"{candidate_id}{source_image.suffix.lower()}"
                candidate_label = candidates_root / f"{candidate_id}.txt"
                candidate_metadata = candidates_root / f"{candidate_id}.json"
                candidate_image.write_bytes(source_image.read_bytes())
                candidate_label.write_text(
                    "".join(
                        f"{box['classId']} {box['x']:.6f} {box['y']:.6f} "
                        f"{box['width']:.6f} {box['height']:.6f}\n"
                        for box in validated
                    ),
                    encoding="utf-8",
                )
                metadata = {
                    "candidateId": candidate_id,
                    "classId": class_id,
                    "image": candidate_image.name,
                    "labels": candidate_label.name,
                    "boxCount": len(validated),
                    "createdAt": datetime.now().isoformat(timespec="seconds"),
                    "status": "candidate-not-in-dataset",
                }
                candidate_metadata.write_text(
                    json.dumps(metadata, indent=2) + "\n",
                    encoding="utf-8",
                )
                self._json(200, {"saved": True, **metadata})
                return

            payload = self._read_json()
            if request.path == "/api/splits":
                ratios = payload.get("ratios")
                if not isinstance(ratios, dict):
                    raise ValueError("ratios must be an object.")
                normalized = {
                    split: float(ratios[split])
                    for split in ("train", "val", "test")
                }
                updated = dataset_manager.update_split_ratios(DATA_ROOT, normalized)
                self._json(200, {"ratios": updated})
                return
            if request.path == "/api/training/start":
                job_id = uuid4().hex[:12]
                phase = payload.get("phase", 1)
                model = payload.get("baseModel", BASE_MODELS[0])
                checkpoint_id = payload.get("startingCheckpoint", f"base:{model}")
                command, metadata = _training_command(
                    phase=phase,
                    job_id=job_id,
                    model=model,
                    checkpoint_id=checkpoint_id,
                    epochs=payload.get("epochs", 20),
                    batch=payload.get("batchSize", 16),
                    imgsz=payload.get("imageSize", 640),
                    device=payload.get("device", "auto"),
                    patience=payload.get("patience", 5),
                )
                result = _training.start(job_id, command, metadata)
                self._json(202, result)
                return
            if request.path == "/api/training/stop":
                self._json(200, _training.stop(payload.get("jobId")))
                return
            if request.path == "/api/training/resume":
                old_job_id = payload.get("jobId")
                if not isinstance(old_job_id, str):
                    raise ValueError("jobId is required.")
                old_job = _training.job(old_job_id)
                resume_path = old_job.get("lastCheckpoint")
                if not resume_path:
                    raise ValueError("That job has no resumable last checkpoint.")
                job_id = uuid4().hex[:12]
                phase = old_job.get("phase")
                model = payload.get("baseModel", BASE_MODELS[0])
                checkpoint_id = payload.get("startingCheckpoint", f"base:{model}")
                command, metadata = _training_command(
                    phase=phase,
                    job_id=job_id,
                    model=model,
                    checkpoint_id=checkpoint_id,
                    epochs=payload.get("epochs", 20),
                    batch=payload.get("batchSize", 16),
                    imgsz=payload.get("imageSize", 640),
                    device=payload.get("device", "auto"),
                    patience=payload.get("patience", 5),
                    resume=resume_path,
                )
                result = _training.start(job_id, command, metadata)
                self._json(202, result)
                return
            if request.path == "/api/evaluate":
                result = _start_evaluation(
                    payload.get("checkpointId", ""),
                    payload.get("phase", 1),
                    payload.get("split", "test"),
                    payload.get("device", "auto"),
                )
                self._json(202, result)
                return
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
                test_id = payload.get("testId")
                if test_id:
                    image_path = _test_image_path(test_id)
                else:
                    split = payload.get("split")
                    filename = payload.get("name")
                    image_path = _image_path(split, filename)
                model_kind = payload.get("model", "pretrained")
                if model_kind not in {"pretrained", "trained"}:
                    raise ValueError("model must be pretrained or trained.")
                confidence = payload.get("confidence", 0.25)
                checkpoint_id = payload.get("checkpointId")
                detections = _predict(image_path, model_kind, confidence, checkpoint_id)
                self._json(200, {"detections": detections, "checkpointId": checkpoint_id})
                return
            if request.path == "/api/test-compare":
                test_id = payload.get("testId")
                if test_id:
                    image_path = _test_image_path(test_id)
                else:
                    image_path = _image_path(payload.get("split"), payload.get("name"))
                checkpoint_ids = payload.get("checkpointIds")
                if not isinstance(checkpoint_ids, list) or not checkpoint_ids or len(checkpoint_ids) > 4:
                    raise ValueError("Select between one and four checkpoints to compare.")
                confidence = payload.get("confidence", 0.25)
                results = []
                for checkpoint_id in checkpoint_ids:
                    option = _checkpoint_by_id(checkpoint_id)
                    results.append({
                        "checkpointId": checkpoint_id,
                        "name": option["name"],
                        "detections": _predict(
                            image_path,
                            option["kind"],
                            confidence,
                            checkpoint_id,
                        ),
                    })
                self._json(200, {"results": results})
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
