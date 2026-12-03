"""Evaluate the independent emergency-vehicle model on a held-out dataset split."""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from emergency_vehicle.inference import DEFAULT_MODEL_PATH, PLATE_MODEL_PATH


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate emergency-vehicle detection.")
    parser.add_argument("--data", default="data/emergency_vehicles.yaml")
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL_PATH)
    parser.add_argument("--split", choices=("val", "test"), default="test")
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--device", default=None, help="0 for GPU or 'cpu' for CPU")
    parser.add_argument("--output", type=Path, default=Path("rapporten/emergency_vehicle"))
    args = parser.parse_args()

    if args.model.resolve() == PLATE_MODEL_PATH.resolve():
        parser.error("The trained license-plate weights cannot be evaluated as an emergency-vehicle model.")
    if not args.model.is_file():
        parser.error(
            f"Emergency-vehicle model not found: {args.model}. "
            "Train it with train_emergency_vehicle.py first."
        )

    from ultralytics import YOLO

    model = YOLO(str(args.model))
    metrics = model.val(
        data=args.data,
        split=args.split,
        imgsz=args.imgsz,
        device=args.device,
        project="runs/emergency_vehicle",
        name=f"evaluation_{args.split}",
    )

    box_metrics = metrics.box
    report = [
        f"# Emergency-vehicle evaluation ({datetime.now():%Y-%m-%d %H:%M})",
        "",
        f"- Model: `{args.model}`",
        f"- Dataset: `{args.data}` ({args.split} split)",
        f"- Precision: {box_metrics.mp:.3f}",
        f"- Recall: {box_metrics.mr:.3f}",
        f"- mAP50: {box_metrics.map50:.3f}",
        f"- mAP50-95: {box_metrics.map:.3f}",
        "",
        "## Per-class mAP50-95",
        "",
        "| Class | mAP50-95 |",
        "|---|---:|",
    ]
    for class_id, score in enumerate(box_metrics.maps):
        report.append(f"| {metrics.names[class_id]} | {float(score):.3f} |")

    args.output.mkdir(parents=True, exist_ok=True)
    report_path = args.output / f"evaluation_{datetime.now():%Y%m%d_%H%M%S}.md"
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))
    print(f"\nReport saved: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
