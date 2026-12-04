"""Run the independent emergency-vehicle detector on a webcam or IP camera.

    python -m emergency_vehicle.camera --camera 0
    python -m emergency_vehicle.camera --camera rtsp://host/stream
"""
from __future__ import annotations

import argparse
import os
import sys
import time

from kenteken import videobron

import cv2

from emergency_vehicle.inference import DEFAULT_MODEL_PATH, EmergencyVehicleDetector

BOX_COLOR = (0, 165, 255)
TEXT_COLOR = (255, 255, 255)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Emergency-vehicle camera detection.")
    parser.add_argument(
        "--camera",
        default=os.getenv("EMERGENCY_CAMERA", "0"),
        help="camera number or stream address (default: EMERGENCY_CAMERA or 0)",
    )
    parser.add_argument("--model", type=str, default=str(DEFAULT_MODEL_PATH))
    parser.add_argument("--confidence", type=float, default=0.25)
    parser.add_argument(
        "--image-size",
        type=int,
        default=640,
        help="inference image size; larger sizes may improve small-object detection at lower speed",
    )
    parser.add_argument(
        "--augment",
        action="store_true",
        help="use test-time augmentation for potentially better detection at lower speed",
    )
    args = parser.parse_args(argv)

    detector = EmergencyVehicleDetector(args.model)
    source, measurement = videobron.Videobron.van(args.camera.strip())
    if source is None:
        print(f"Camera could not be opened: {args.camera}", file=sys.stderr)
        return 2
    print(
        f"Camera: {measurement.breedte}x{measurement.hoogte}, "
        f"{measurement.fps:.0f} frames/s"
    )

    try:
        print("Emergency-vehicle detection running. Press Q or Esc to stop.")
        previous_frame_number = -1
        while True:
            frame_number, frame, _ = source.nieuwste()
            if frame is not None and frame_number != previous_frame_number:
                previous_frame_number = frame_number
                display = frame.copy()
                for detection in detector.detect(
                    frame,
                    args.confidence,
                    image_size=args.image_size,
                    augment=args.augment,
                ):
                    x1, y1, x2, y2 = detection.box
                    cv2.rectangle(display, (x1, y1), (x2, y2), BOX_COLOR, 2)
                    label = f"{detection.klasse} {detection.conf:.2f}"
                    cv2.putText(
                        display,
                        label,
                        (x1, max(20, y1 - 8)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        TEXT_COLOR,
                        2,
                        cv2.LINE_AA,
                    )
                cv2.imshow("Emergency-vehicle detection (Q = stop)", display)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), ord("Q"), 27):
                break
            time.sleep(0.005)
    except KeyboardInterrupt:
        pass
    finally:
        source.sluit()
        cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
