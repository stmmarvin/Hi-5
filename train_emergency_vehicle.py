"""Train the emergency-vehicle YOLO model independently of plate recognition.

    python train_emergency_vehicle.py --data data/emergency_vehicles.yaml --epochs 20
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path

from ultralytics import YOLO

from emergency_vehicle.dataset_manager import (
    CLASS_NAMES,
    PHASE_CLASS_IDS,
    create_reviewed_snapshot,
)

OUTPUT_MODEL = Path("models/emergency_vehicle_best.pt")
TRAINING_RUNS = Path("runs/emergency_vehicle")
BASE_MODELS = ("yolo11n.pt", "yolo11s.pt")
PLATE_MODEL = Path("models/best.pt")


def _write_progress(path: Path | None, payload: dict) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
    ) as temporary:
        json.dump(payload, temporary)
        temporary.write("\n")
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, path)


def _number(value):
    if hasattr(value, "detach"):
        value = value.detach().cpu().tolist()
    elif hasattr(value, "tolist"):
        value = value.tolist()
    if isinstance(value, (list, tuple)):
        return [float(item) for item in value]
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _metric_summary(metrics, names) -> dict:
    box = metrics.box
    precision = _number(box.p) or []
    recall = _number(box.r) or []
    ap_indices = list(getattr(box, "ap_class_index", []))
    per_class = {}
    for index, class_id in enumerate(ap_indices):
        class_id = int(class_id)
        per_class[CLASS_NAMES[class_id] if class_id < len(CLASS_NAMES) else str(class_id)] = {
            "precision": precision[index] if index < len(precision) else None,
            "recall": recall[index] if index < len(recall) else None,
            "map50": float(box.ap50[index]) if index < len(box.ap50) else None,
            "map50_95": float(box.ap[index].mean()) if index < len(box.ap) else None,
        }
    return {
        "precision": float(box.mp),
        "recall": float(box.mr),
        "map50": float(box.map50),
        "map50_95": float(box.map),
        "perClass": per_class,
        "classNames": names,
    }


def _install_progress_callbacks(model, progress_file: Path | None, stop_file: Path | None, phase: int):
    started = time.monotonic()
    latest = {"status": "running", "phase": phase, "epoch": 0}

    def update(trainer) -> None:
        metrics = getattr(trainer, "metrics", {}) or {}
        loss_items = _number(getattr(trainer, "loss_items", None))
        if isinstance(loss_items, list):
            train_loss = sum(loss_items)
        else:
            train_loss = loss_items
        metric_values = {
            str(key): _number(value)
            for key, value in metrics.items()
            if _number(value) is not None
        } if isinstance(metrics, dict) else {}
        val_losses = [
            value for key, value in metric_values.items()
            if "val" in key.lower() and "loss" in key.lower()
        ]
        epoch = int(getattr(trainer, "epoch", -1)) + 1
        epochs = int(getattr(trainer, "epochs", epoch))
        elapsed = time.monotonic() - started
        remaining = elapsed / epoch * max(0, epochs - epoch) if epoch else None
        latest.update({
            "status": "running",
            "phase": phase,
            "epoch": epoch,
            "epochs": epochs,
            "trainLoss": train_loss,
            "validationLoss": sum(val_losses) if val_losses else None,
            "precision": metric_values.get("metrics/precision(B)"),
            "recall": metric_values.get("metrics/recall(B)"),
            "map50": metric_values.get("metrics/mAP50(B)"),
            "map50_95": metric_values.get("metrics/mAP50-95(B)"),
            "elapsedSeconds": elapsed,
            "remainingSeconds": remaining,
        })
        _write_progress(progress_file, latest)

    def request_stop(trainer) -> None:
        if stop_file is not None and stop_file.exists():
            trainer.stop = True
            latest["status"] = "stopping"
            _write_progress(progress_file, latest)

    model.add_callback("on_fit_epoch_end", update)
    model.add_callback("on_train_batch_end", request_stop)
    return latest


def _reviewed_data(args, parser) -> Path:
    data_path = Path(args.data).resolve()
    marker = data_path.parent / ".reviewed-dataset.json"
    if marker.is_file():
        try:
            details = json.loads(marker.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            parser.error(f"{marker} contains invalid JSON.")
        if details.get("phase") != args.phase:
            parser.error("The reviewed dataset snapshot was prepared for a different training phase.")
        return data_path

    raw_dataset = (Path(__file__).parent / "data" / "emergency_vehicles.yaml").resolve()
    if data_path != raw_dataset:
        parser.error("Training requires a reviewed dataset snapshot; use the annotation website.")

    snapshot_root = TRAINING_RUNS / "datasets" / (
        f"manual-{datetime.now():%Y%m%d-%H%M%S}-{os.getpid()}"
    )
    try:
        summary = create_reviewed_snapshot(
            Path(__file__).parent / "data" / "emergency_vehicles",
            snapshot_root,
            phase=args.phase,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if not summary["images"]["train"]:
        parser.error("No manually reviewed training images are available for this phase.")
    if not summary["images"]["val"]:
        parser.error("No manually reviewed validation images are available for this phase.")
    for class_id in PHASE_CLASS_IDS[args.phase]:
        name = CLASS_NAMES[class_id]
        if not summary["boxes"][name]:
            parser.error(f"No reviewed training boxes exist for class '{name}' in this phase.")
    return Path(summary["data"])


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the emergency-vehicle detector.")
    parser.add_argument("--data", default="data/emergency_vehicles.yaml")
    parser.add_argument("--model", default=BASE_MODELS[0], choices=BASE_MODELS,
                        help="official YOLO base weights (never a project-trained model)")
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--device", default=None, help="0 for GPU or 'cpu' for CPU")
    parser.add_argument("--patience", type=int, default=5)
    parser.add_argument("--output", type=Path, default=OUTPUT_MODEL,
                        help="where to save the best weights after evaluation")
    parser.add_argument("--phase", type=int, choices=range(1, 5), default=1)
    parser.add_argument("--run-name", default=None)
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument("--progress-file", type=Path, default=None)
    parser.add_argument("--stop-file", type=Path, default=None)
    parser.add_argument("--resume", default=None, metavar="LAST_PT",
                         help="resume this emergency-vehicle run's last.pt")
    parser.add_argument(
        "--pretrained",
        type=Path,
        default=None,
        metavar="WEIGHTS",
        help="fine-tune from a previously trained emergency-vehicle model",
    )
    args = parser.parse_args()

    args.data = str(_reviewed_data(args, parser))
    if args.resume and args.pretrained:
        parser.error("--resume and --pretrained cannot be used together")
    if args.output.resolve() == PLATE_MODEL.resolve():
        parser.error("The emergency-vehicle output cannot overwrite the license-plate model.")
    if args.output.exists():
        parser.error(f"Output checkpoint already exists; choose a new versioned path: {args.output}")
    if args.workers is not None and args.workers < 0:
        parser.error("--workers cannot be negative")
    if args.epochs < 1 or args.batch < 1 or args.imgsz < 32 or args.patience < 0:
        parser.error("epochs, batch, image size, and patience must be positive values.")

    if args.resume:
        resume_path = Path(args.resume).resolve()
        if not resume_path.is_relative_to(TRAINING_RUNS.resolve()):
            parser.error(f"--resume must point inside {TRAINING_RUNS}")
        model = YOLO(str(resume_path))
        progress = _install_progress_callbacks(model, args.progress_file, args.stop_file, args.phase)
        model.train(resume=True)
    else:
        if args.pretrained and not args.pretrained.is_file():
            parser.error(f"Pretrained emergency-vehicle model not found: {args.pretrained}")
        if args.pretrained and args.pretrained.resolve() == PLATE_MODEL.resolve():
            parser.error("The license-plate checkpoint cannot initialize emergency-vehicle training.")
        model = YOLO(str(args.pretrained or args.model))
        progress = _install_progress_callbacks(model, args.progress_file, args.stop_file, args.phase)
        training_options = dict(
            data=args.data,
            epochs=args.epochs,
            imgsz=args.imgsz,
            batch=args.batch,
            device=args.device,
            patience=args.patience,
            hsv_h=0.005,
            hsv_s=0.15,
            hsv_v=0.15,
            project=str(TRAINING_RUNS.resolve()),
            name=args.run_name or f"phase-{args.phase}",
        )
        if args.workers is not None:
            training_options["workers"] = args.workers
        model.train(**training_options)

    best = Path(model.trainer.best)
    last = Path(model.trainer.save_dir) / "weights" / "last.pt"
    if args.stop_file is not None and args.stop_file.exists():
        progress.update({
            "status": "stopped",
            "lastCheckpoint": str(last) if last.is_file() else "",
        })
        _write_progress(args.progress_file, progress)
        return

    best_model = YOLO(str(best))
    metrics = best_model.val(data=args.data, imgsz=args.imgsz, device=args.device)
    summary = _metric_summary(metrics, metrics.names)
    print(
        f"mAP50-95: {metrics.box.map:.3f} | "
        f"mAP50: {metrics.box.map50:.3f} | recall: {metrics.box.mr:.3f}"
    )
    if args.output.exists():
        parser.error(f"Output checkpoint already exists; refusing to overwrite: {args.output}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(best, args.output)
    checkpoint_metadata = {
        "phase": args.phase,
        "classIds": list(PHASE_CLASS_IDS[args.phase]),
        "classNames": [CLASS_NAMES[class_id] for class_id in PHASE_CLASS_IDS[args.phase]],
        "testValidated": False,
        "startingCheckpoint": args.pretrained or args.model,
        "metrics": summary,
    }
    metadata_path = args.output.with_suffix(args.output.suffix + ".json")
    if metadata_path.exists():
        parser.error(f"Checkpoint metadata already exists; refusing to overwrite: {metadata_path}")
    metadata_path.write_text(json.dumps(checkpoint_metadata, indent=2) + "\n", encoding="utf-8")
    print(f"Emergency-vehicle weights saved: {best} -> {args.output}")
    _write_progress(args.progress_file, {
        **progress,
        **summary,
        "status": "completed",
        "epoch": int(getattr(model.trainer, "epoch", 0)) + 1,
        "epochs": int(getattr(model.trainer, "epochs", args.epochs)),
        "output": str(args.output.resolve()),
        "lastCheckpoint": str(last) if last.is_file() else "",
        "checkpointMetadata": str(metadata_path.resolve()),
    })


if __name__ == "__main__":
    main()
