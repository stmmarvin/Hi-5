"""Dataset import, duplicate detection, and stable split assignment."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

SPLITS = ("train", "val", "test")
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
MANIFEST_NAME = ".dataset-manifest.json"
CLASS_NAMES = ("ambulance", "politie", "brandweer", "voertuig")
PHASE_CLASS_IDS = {
    1: (3,),
    2: (1, 3),
    3: (0, 1, 3),
    4: (0, 1, 2, 3),
}
_LOCK = threading.RLock()


def _manifest_path(root: Path) -> Path:
    return root / MANIFEST_NAME


def load_manifest(root: Path) -> dict:
    path = _manifest_path(root)
    if not path.is_file():
        return {
            "version": 1,
            "splitRatios": {"train": 0.7, "val": 0.2, "test": 0.1},
            "images": {},
        }
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path.name} contains invalid JSON.") from exc
    if not isinstance(manifest, dict) or not isinstance(manifest.get("images"), dict):
        raise ValueError(f"{path.name} must contain an images object.")
    ratios = manifest.get("splitRatios", {})
    if not isinstance(ratios, dict) or any(
        not isinstance(ratios.get(split), (int, float)) for split in SPLITS
    ):
        raise ValueError(f"{path.name} has invalid split ratios.")
    return manifest


def save_manifest(root: Path, manifest: dict) -> None:
    root.mkdir(parents=True, exist_ok=True)
    path = _manifest_path(root)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=root, suffix=".tmp", delete=False
    ) as temporary:
        json.dump(manifest, temporary, ensure_ascii=False, indent=2)
        temporary.write("\n")
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, path)


def _signature(data: bytes) -> tuple[str, str]:
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("OpenCV and NumPy are required to import images.") from exc

    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if image is None or image.size == 0:
        raise ValueError("File is not a readable image.")
    resized = cv2.resize(image, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    frequencies = cv2.dct(resized)[:8, :8]
    median = float(np.median(frequencies.flatten()[1:]))
    bits = frequencies.flatten() > median
    phash = f"{sum(int(bit) << index for index, bit in enumerate(bits)):016x}"
    return hashlib.sha256(data).hexdigest(), phash


def _distance(left: str, right: str) -> int:
    return (int(left, 16) ^ int(right, 16)).bit_count()


def _safe_filename(original: str, digest: str) -> str:
    normalized = original.replace("\\", "/").rsplit("/", 1)[-1]
    path = Path(normalized)
    extension = path.suffix.lower()
    if extension not in IMAGE_EXTENSIONS:
        raise ValueError(f"Unsupported image type: {extension or '(no extension)'}")
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", path.stem).strip("._-")[:72] or "image"
    return f"{stem}-{digest[:12]}{extension}"


def _existing_signatures(
    root: Path,
    manifest: dict,
    source_class: Callable[[str, str], int],
) -> list[tuple[str, str, str]]:
    known: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for key, metadata in manifest["images"].items():
        if not isinstance(metadata, dict):
            continue
        digest, phash = metadata.get("sha256"), metadata.get("phash")
        if isinstance(digest, str) and isinstance(phash, str):
            known.append((digest, phash, key))
            seen.add(key)

    for split in SPLITS:
        directory = root / "images" / split
        if not directory.is_dir():
            continue
        for path in directory.iterdir():
            key = f"{split}/{path.name}"
            if not path.is_file() or path.suffix.lower() not in IMAGE_EXTENSIONS or key in seen:
                continue
            try:
                data = path.read_bytes()
                digest, phash = _signature(data)
            except (OSError, ValueError):
                continue
            known.append((digest, phash, key))
            manifest["images"][key] = {
                "sha256": digest,
                "phash": phash,
                "sourceClass": source_class(split, path.name),
                "importedAt": None,
                "origin": "existing",
            }
    return known


def _choose_split(
    root: Path,
    manifest: dict,
    class_id: int,
    source_class: Callable[[str, str], int],
) -> str:
    ratios = manifest["splitRatios"]
    counts = {split: 0 for split in SPLITS}
    for split in SPLITS:
        directory = root / "images" / split
        if not directory.is_dir():
            continue
        for path in directory.iterdir():
            if not path.is_file() or path.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            metadata = manifest["images"].get(f"{split}/{path.name}", {})
            existing_class = metadata.get("sourceClass")
            if not isinstance(existing_class, int):
                existing_class = source_class(split, path.name)
            if existing_class == class_id:
                counts[split] += 1
    return min(SPLITS, key=lambda split: (counts[split] / ratios[split], counts[split]))


def import_images(
    root: Path,
    files: list[tuple[str, bytes]],
    class_id: int,
    ratios: dict[str, float],
    source_class: Callable[[str, str], int],
) -> list[dict]:
    """Import readable, nonduplicate images; existing files and split assignments stay put."""
    if class_id not in range(4):
        raise ValueError("classId must be between 0 and 3.")
    if set(ratios) != set(SPLITS) or any(value <= 0 for value in ratios.values()):
        raise ValueError("split ratios must be positive values for train, val, and test.")
    if abs(sum(ratios.values()) - 1.0) > 0.001:
        raise ValueError("split ratios must add up to 100%.")
    if not files or len(files) > 500:
        raise ValueError("Upload between 1 and 500 images at a time.")

    results = []
    with _LOCK:
        manifest = load_manifest(root)
        manifest["splitRatios"] = ratios
        signatures = _existing_signatures(root, manifest, source_class)
        for original_name, data in files:
            try:
                digest, phash = _signature(data)
                filename = _safe_filename(original_name, digest)
            except (ValueError, RuntimeError) as exc:
                results.append({"filename": original_name, "status": "error", "error": str(exc)})
                continue

            duplicate = next((entry for entry in signatures if entry[0] == digest), None)
            duplicate_kind = "exact"
            if duplicate is None:
                duplicate = next(
                    (entry for entry in signatures if _distance(entry[1], phash) <= 4),
                    None,
                )
                duplicate_kind = "near"
            if duplicate is not None:
                results.append({
                    "filename": original_name,
                    "status": "duplicate",
                    "duplicateType": duplicate_kind,
                    "duplicateOf": duplicate[2],
                })
                continue

            split = _choose_split(root, manifest, class_id, source_class)
            target = root / "images" / split / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                results.append({
                    "filename": original_name,
                    "status": "error",
                    "error": "A file with the generated name already exists.",
                })
                continue
            with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".tmp", delete=False) as temporary:
                temporary.write(data)
                temporary_path = Path(temporary.name)
            os.replace(temporary_path, target)
            key = f"{split}/{filename}"
            metadata = {
                "sha256": digest,
                "phash": phash,
                "sourceClass": class_id,
                "importedAt": datetime.now(timezone.utc).isoformat(),
                "origin": "upload",
            }
            manifest["images"][key] = metadata
            signatures.append((digest, phash, key))
            results.append({
                "filename": original_name,
                "status": "imported",
                "split": split,
                "storedName": filename,
                "sourceClass": class_id,
            })
        save_manifest(root, manifest)
    return results


def check_images(
    root: Path,
    files: list[tuple[str, bytes]],
    source_class: Callable[[str, str], int],
) -> list[dict]:
    """Report invalid and duplicate uploads without writing files or changing the manifest."""
    if not files or len(files) > 500:
        raise ValueError("Upload between 1 and 500 images at a time.")
    results = []
    with _LOCK:
        manifest = load_manifest(root)
        signatures = _existing_signatures(root, manifest, source_class)
        for original_name, data in files:
            try:
                digest, phash = _signature(data)
                _safe_filename(original_name, digest)
            except (ValueError, RuntimeError) as exc:
                results.append({"filename": original_name, "status": "error", "error": str(exc)})
                continue
            duplicate = next((entry for entry in signatures if entry[0] == digest), None)
            duplicate_kind = "exact"
            if duplicate is None:
                duplicate = next(
                    (entry for entry in signatures if _distance(entry[1], phash) <= 4),
                    None,
                )
                duplicate_kind = "near"
            if duplicate is not None:
                results.append({
                    "filename": original_name,
                    "status": "duplicate",
                    "duplicateType": duplicate_kind,
                    "duplicateOf": duplicate[2],
                })
                continue
            signatures.append((digest, phash, f"upload/{original_name}"))
            results.append({"filename": original_name, "status": "ready"})
    return results


def update_split_ratios(root: Path, ratios: dict[str, float]) -> dict[str, float]:
    if set(ratios) != set(SPLITS) or any(value <= 0 for value in ratios.values()):
        raise ValueError("split ratios must be positive values for train, val, and test.")
    if abs(sum(ratios.values()) - 1.0) > 0.001:
        raise ValueError("split ratios must add up to 100%.")
    normalized = {split: float(ratios[split]) for split in SPLITS}
    with _LOCK:
        manifest = load_manifest(root)
        manifest["splitRatios"] = normalized
        save_manifest(root, manifest)
    return normalized


def _approved_keys(root: Path) -> set[str]:
    path = root / "labels" / ".approved.json"
    if not path.is_file():
        return set()
    try:
        values = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path.name} contains invalid JSON.") from exc
    if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
        raise ValueError(f"{path.name} must contain a list of reviewed label files.")
    return set(values)


def _read_yolo_labels(path: Path) -> list[str]:
    if not path.is_file():
        raise ValueError(f"Reviewed label file is missing: {path.name}")
    rows = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        parts = line.split()
        if len(parts) != 5:
            raise ValueError(f"{path.name}:{line_number} must contain five YOLO values.")
        try:
            class_id = int(parts[0])
            coordinates = [float(value) for value in parts[1:]]
        except ValueError as exc:
            raise ValueError(f"{path.name}:{line_number} contains invalid values.") from exc
        x, y, width, height = coordinates
        if (
            class_id not in range(len(CLASS_NAMES))
            or not all(math.isfinite(value) for value in coordinates)
            or not 0 <= x <= 1
            or not 0 <= y <= 1
            or not 0 < width <= 1
            or not 0 < height <= 1
            or x - width / 2 < 0
            or y - height / 2 < 0
            or x + width / 2 > 1
            or y + height / 2 > 1
        ):
            raise ValueError(f"{path.name}:{line_number} contains an invalid YOLO box.")
        rows.append(line)
    return rows


def create_reviewed_snapshot(
    source_root: Path,
    snapshot_root: Path,
    *,
    phase: int,
    splits: tuple[str, ...] = SPLITS,
) -> dict:
    """Materialize only manually reviewed labels, filtering to the phase classes."""
    if phase not in PHASE_CLASS_IDS:
        raise ValueError("phase must be between 1 and 4.")
    if not splits or any(split not in SPLITS for split in splits):
        raise ValueError("snapshot splits must be train, val, or test.")
    active_ids = set(PHASE_CLASS_IDS[phase])
    approved = _approved_keys(source_root)
    manifest = load_manifest(source_root)
    summary = {
        "phase": phase,
        "classIds": sorted(active_ids),
        "images": {split: 0 for split in SPLITS},
        "boxes": {name: 0 for name in CLASS_NAMES},
    }

    for split in SPLITS:
        (snapshot_root / "images" / split).mkdir(parents=True, exist_ok=True)
        (snapshot_root / "labels" / split).mkdir(parents=True, exist_ok=True)

    for split in splits:
        image_dir = source_root / "images" / split
        if not image_dir.is_dir():
            continue
        for image_path in sorted(image_dir.iterdir()):
            if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            label_name = f"{image_path.stem}.txt"
            approved_key = f"{split}/{label_name}"
            if approved_key not in approved:
                continue
            label_path = source_root / "labels" / split / label_name
            rows = _read_yolo_labels(label_path)
            class_ids = [int(row.split()[0]) for row in rows]
            metadata = manifest["images"].get(f"{split}/{image_path.name}", {})
            source_class = metadata.get("sourceClass") if isinstance(metadata, dict) else None
            if not isinstance(source_class, int):
                source_class = class_ids[0] if class_ids else 3
            included = source_class in active_ids or any(class_id in active_ids for class_id in class_ids)
            if not included:
                continue

            target_image = snapshot_root / "images" / split / image_path.name
            target_labels = snapshot_root / "labels" / split / label_name
            try:
                os.link(image_path, target_image)
            except OSError:
                target_image.write_bytes(image_path.read_bytes())
            filtered_rows = [
                row for row, class_id in zip(rows, class_ids) if class_id in active_ids
            ]
            target_labels.write_text(
                "".join(f"{row}\n" for row in filtered_rows),
                encoding="utf-8",
            )
            summary["images"][split] += 1
            for class_id in (int(row.split()[0]) for row in filtered_rows):
                summary["boxes"][CLASS_NAMES[class_id]] += 1

    data_yaml = snapshot_root / "emergency_vehicles.yaml"
    names = "\n".join(f"  {index}: {name}" for index, name in enumerate(CLASS_NAMES))
    data_yaml.write_text(
        f"path: {json.dumps(snapshot_root.resolve().as_posix())}\n"
        "train: images/train\nval: images/val\ntest: images/test\n"
        f"names:\n{names}\n",
        encoding="utf-8",
    )
    (snapshot_root / ".reviewed-dataset.json").write_text(
        json.dumps(summary, indent=2) + "\n",
        encoding="utf-8",
    )
    summary["data"] = str(data_yaml)
    return summary
