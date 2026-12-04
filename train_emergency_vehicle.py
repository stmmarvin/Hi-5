"""Train the emergency-vehicle YOLO model independently of plate recognition.

    python train_emergency_vehicle.py --data data/emergency_vehicles.yaml --epochs 20
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from ultralytics import YOLO

OUTPUT_MODEL = Path("models/emergency_vehicle_best.pt")
TRAINING_RUNS = Path("runs/emergency_vehicle")
BASE_MODELS = ("yolo11n.pt", "yolo11s.pt")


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

    if args.resume and args.pretrained:
        parser.error("--resume and --pretrained cannot be used together")

    if args.resume:
        resume_path = Path(args.resume).resolve()
        if not resume_path.is_relative_to(TRAINING_RUNS.resolve()):
            parser.error(f"--resume must point inside {TRAINING_RUNS}")
        model = YOLO(str(resume_path))
        model.train(resume=True)
    else:
        if args.pretrained and not args.pretrained.is_file():
            parser.error(f"Pretrained emergency-vehicle model not found: {args.pretrained}")
        model = YOLO(str(args.pretrained or args.model))
        model.train(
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
            name="train",
        )

    best = Path(model.trainer.best)
    best_model = YOLO(str(best))
    metrics = best_model.val(data=args.data, imgsz=args.imgsz, device=args.device)
    print(
        f"mAP50-95: {metrics.box.map:.3f} | "
        f"mAP50: {metrics.box.map50:.3f} | recall: {metrics.box.mr:.3f}"
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(best, args.output)
    print(f"Emergency-vehicle weights saved: {best} -> {args.output}")


if __name__ == "__main__":
    main()
