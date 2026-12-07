"""Evaluate the independent emergency-vehicle model on a held-out dataset split."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).parent / "src"))

from emergency_vehicle.dataset_manager import CLASS_NAMES, create_reviewed_snapshot
from emergency_vehicle.inference import DEFAULT_MODEL_PATH, PLATE_MODEL_PATH


def _float(value):
    if hasattr(value, "tolist"):
        value = value.tolist()
    return float(value) if isinstance(value, (int, float)) else None


def _phase_for_model(model_path: Path) -> int:
    metadata_path = model_path.with_suffix(model_path.suffix + ".json")
    if metadata_path.is_file():
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{metadata_path.name} contains invalid JSON.") from exc
        phase = metadata.get("phase")
        if isinstance(phase, int) and phase in range(1, 5):
            return phase
    return 4


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate emergency-vehicle detection.")
    parser.add_argument("--data", default="data/emergency_vehicles.yaml")
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL_PATH)
    parser.add_argument("--split", choices=("val", "test"), default="test")
    parser.add_argument("--phase", type=int, choices=range(1, 5), default=None)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--device", default=None, help="0 for GPU or 'cpu' for CPU")
    parser.add_argument("--output", type=Path, default=Path("rapporten/emergency_vehicle"))
    parser.add_argument("--json-output", type=Path, default=None)
    parser.add_argument("--run-name", default=None)
    args = parser.parse_args()

    if args.model.resolve() == PLATE_MODEL_PATH.resolve():
        parser.error("The trained license-plate weights cannot be evaluated as an emergency-vehicle model.")
    if not args.model.is_file():
        parser.error(
            f"Emergency-vehicle model not found: {args.model}. "
            "Train it with train_emergency_vehicle.py first."
        )

    try:
        phase = args.phase or _phase_for_model(args.model)
    except ValueError as exc:
        parser.error(str(exc))

    data_path = args.data.resolve()
    marker = data_path.parent / ".reviewed-dataset.json"
    if marker.is_file():
        try:
            snapshot_info = json.loads(marker.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            parser.error(f"{marker} contains invalid JSON.")
        if snapshot_info.get("phase") != phase:
            parser.error("The reviewed dataset snapshot was prepared for a different model phase.")
    else:
        raw_data = (Path(__file__).parent / "data" / "emergency_vehicles.yaml").resolve()
        if data_path != raw_data:
            parser.error("Evaluation requires a manually reviewed dataset snapshot.")
        snapshot_root = (
            Path(__file__).parent
            / "runs"
            / "emergency_vehicle"
            / "datasets"
            / f"evaluation-{uuid4().hex[:12]}"
        )
        try:
            summary = create_reviewed_snapshot(
                Path(__file__).parent / "data" / "emergency_vehicles",
                snapshot_root,
                phase=phase,
                splits=(args.split,),
            )
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        if not summary["images"][args.split]:
            parser.error(f"No manually reviewed images are available in the {args.split} split.")
        data_path = Path(summary["data"])

    from ultralytics import YOLO

    model = YOLO(str(args.model))
    run_name = args.run_name or f"evaluation-{args.split}-{uuid4().hex[:10]}"
    evaluation_root = Path("runs/emergency_vehicle")
    metrics = model.val(
        data=str(data_path),
        split=args.split,
        imgsz=args.imgsz,
        device=args.device,
        project=str(evaluation_root.resolve()),
        name=run_name,
        plots=True,
    )

    box_metrics = metrics.box
    precision = getattr(box_metrics, "p", [])
    recall = getattr(box_metrics, "r", [])
    ap_indices = list(getattr(box_metrics, "ap_class_index", []))
    per_class = {}
    ap50 = getattr(box_metrics, "ap50", [])
    ap = getattr(box_metrics, "ap", [])
    for metric_index, class_id in enumerate(ap_indices):
        class_id = int(class_id)
        name = metrics.names.get(class_id, str(class_id)) if isinstance(metrics.names, dict) else str(class_id)
        per_class[name] = {
            "precision": _float(precision[metric_index]) if metric_index < len(precision) else None,
            "recall": _float(recall[metric_index]) if metric_index < len(recall) else None,
            "map50": _float(ap50[metric_index]) if metric_index < len(ap50) else None,
            "map50_95": _float(ap[metric_index].mean()) if metric_index < len(ap) else None,
        }
    for class_name in CLASS_NAMES:
        per_class.setdefault(class_name, {
            "precision": None,
            "recall": None,
            "map50": None,
            "map50_95": None,
        })

    confusion_path = evaluation_root / run_name / "confusion_matrix.png"
    confusion_relative = (
        confusion_path.resolve().relative_to(Path(__file__).parent.resolve()).as_posix()
        if confusion_path.is_file()
        else None
    )
    result = {
        "model": str(args.model.resolve()),
        "phase": phase,
        "split": args.split,
        "precision": float(box_metrics.mp),
        "recall": float(box_metrics.mr),
        "map50": float(box_metrics.map50),
        "map50_95": float(box_metrics.map),
        "perClass": per_class,
        "confusionMatrix": confusion_relative,
        "evaluationRun": run_name,
    }
    report = [
        f"# Emergency-vehicle evaluation ({datetime.now():%Y-%m-%d %H:%M})",
        "",
        f"- Model: `{args.model}`",
        f"- Dataset: `{data_path}` ({args.split} reviewed split)",
        f"- Training phase: {phase}",
        f"- Precision: {box_metrics.mp:.3f}",
        f"- Recall: {box_metrics.mr:.3f}",
        f"- mAP50: {box_metrics.map50:.3f}",
        f"- mAP50-95: {box_metrics.map:.3f}",
        "",
        "## Per-class results",
        "",
        "| Class | Precision | Recall | mAP50 | mAP50-95 |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, scores in per_class.items():
        cells = [
            f"{scores[key]:.3f}" if scores[key] is not None else "n/a"
            for key in ("precision", "recall", "map50", "map50_95")
        ]
        report.append(f"| {name} | " + " | ".join(cells) + " |")
    if confusion_relative:
        report.extend(["", f"Confusion matrix: `{confusion_relative}`"])

    args.output.mkdir(parents=True, exist_ok=True)
    report_path = args.output / f"evaluation_{run_name}.md"
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))
    print(f"\nReport saved: {report_path}")
    if args.json_output:
        args.json_output.parent.mkdir(parents=True, exist_ok=True)
        args.json_output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
