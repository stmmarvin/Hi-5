"""YOLO-kentekendetector trainen.

Het snelst op een NVIDIA-GPU of in Google Colab (gratis GPU):
    pip install ultralytics
    python train.py --data data/data.yaml --epochs 150

Het beste model wordt gekopieerd naar models/best.pt.
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from ultralytics import YOLO


def main() -> None:
    p = argparse.ArgumentParser(description="Train de YOLO-kentekendetector.")
    p.add_argument("--data", default="data/data.yaml")
    p.add_argument("--model", default="yolo11n.pt", help="startmodel: yolo11n.pt (snel) of yolo11s.pt (nauwkeuriger)")
    p.add_argument("--epochs", type=int, default=150)
    p.add_argument("--imgsz", type=int, default=640)
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--device", default=None, help="0 voor GPU, 'cpu' voor CPU")
    p.add_argument("--hervat", default=None, metavar="LAST_PT",
                   help="onderbroken training hervatten, bijv. runs/detect/runs/kenteken-4/weights/last.pt")
    args = p.parse_args()

    if args.hervat:
        # Gaat verder waar de training stopte, met dezelfde instellingen als toen.
        model = YOLO(args.hervat)
        model.train(resume=True)
    else:
        model = YOLO(args.model)
        model.train(
            data=args.data, epochs=args.epochs, imgsz=args.imgsz, batch=args.batch,
            device=args.device, patience=15, project="runs", name="kenteken",
        )
    metrics = model.val()
    print(f"mAP50-95: {metrics.box.map:.3f} | mAP50: {metrics.box.map50:.3f} | recall: {metrics.box.mr:.3f}")

    best = Path(model.trainer.best)
    Path("models").mkdir(exist_ok=True)
    shutil.copy(best, "models/best.pt")
    print(f"Beste model gekopieerd: {best} -> models/best.pt")


if __name__ == "__main__":
    main()
