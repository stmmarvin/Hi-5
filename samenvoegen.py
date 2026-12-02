"""Meerdere YOLO-datasets (bijv. van Roboflow) samenvoegen tot één dataset
met één klasse: license_plate.

    python samenvoegen.py data/roboflow/License-plate-1 data/roboflow/belgisch/belgian-3 \
        --negeer-klasse LOC --uitvoer data/samengevoegd

- Elke klasse wordt klasse 0 (license_plate), behalve klassen in --negeer-klasse.
- Bestandsnamen krijgen de naam van de dataset ervoor, zodat niets overschreven wordt.
- Polygonen (segmentatie-labels) worden omgezet naar een rechthoek.
- Roboflow 'valid' wordt 'val'.
"""
from __future__ import annotations

import argparse
import re
import shutil
from collections import Counter
from pathlib import Path

import yaml

SPLITS = {"train": "train", "valid": "val", "val": "val", "test": "test"}
FOTO_EXTENSIES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def _klassenamen(dataset: Path) -> list[str]:
    data = yaml.safe_load((dataset / "data.yaml").read_text(encoding="utf-8"))
    namen = data.get("names", [])
    if isinstance(namen, dict):
        namen = [namen[k] for k in sorted(namen)]
    return [str(n) for n in namen]


def _naar_rechthoek(waarden: list[float]) -> tuple[float, float, float, float]:
    """Labelregel (zonder klasse) -> cx, cy, w, h. Ondersteunt box en polygoon."""
    if len(waarden) == 4:
        return tuple(waarden)  # type: ignore[return-value]
    xs, ys = waarden[0::2], waarden[1::2]
    x1, x2, y1, y2 = min(xs), max(xs), min(ys), max(ys)
    return (x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1


def voeg_samen(datasets: list[Path], uitvoer: Path, negeer: set[str]) -> Counter:
    if uitvoer.exists():
        shutil.rmtree(uitvoer)
    telling: Counter = Counter()

    for dataset in datasets:
        namen = _klassenamen(dataset)
        voorvoegsel = re.sub(r"[^A-Za-z0-9]+", "_", dataset.name).strip("_").lower()
        for bron_split, doel_split in SPLITS.items():
            fotomap = dataset / bron_split / "images"
            if not fotomap.is_dir():
                continue
            (uitvoer / "images" / doel_split).mkdir(parents=True, exist_ok=True)
            (uitvoer / "labels" / doel_split).mkdir(parents=True, exist_ok=True)

            for foto in fotomap.iterdir():
                if foto.suffix.lower() not in FOTO_EXTENSIES:
                    continue
                labelbestand = dataset / bron_split / "labels" / f"{foto.stem}.txt"
                regels = []
                if labelbestand.exists():
                    for regel in labelbestand.read_text(encoding="utf-8").splitlines():
                        delen = regel.split()
                        if len(delen) < 5:
                            continue
                        klasse = int(delen[0])
                        if klasse < len(namen) and namen[klasse] in negeer:
                            telling["genegeerde labels"] += 1
                            continue
                        cx, cy, w, h = _naar_rechthoek([float(v) for v in delen[1:]])
                        regels.append(f"0 {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}")

                nieuwe_naam = f"{voorvoegsel}__{foto.stem}"
                shutil.copy2(foto, uitvoer / "images" / doel_split / f"{nieuwe_naam}{foto.suffix.lower()}")
                (uitvoer / "labels" / doel_split / f"{nieuwe_naam}.txt").write_text(
                    "\n".join(regels) + ("\n" if regels else ""), encoding="utf-8"
                )
                telling[f"{doel_split} foto's"] += 1
                telling[f"{doel_split} kentekens"] += len(regels)
                telling[f"{voorvoegsel} foto's"] += 1

    (uitvoer / "data.yaml").write_text(
        yaml.safe_dump({
            "path": str(uitvoer.resolve()),
            "train": "images/train",
            "val": "images/val",
            "test": "images/test",
            "names": {0: "license_plate"},
        }, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return telling


def main() -> None:
    p = argparse.ArgumentParser(description="Voeg YOLO-datasets samen tot één klasse 'license_plate'.")
    p.add_argument("datasets", nargs="+", type=Path, help="mappen met data.yaml en train/valid/test")
    p.add_argument("--uitvoer", type=Path, default=Path("data/samengevoegd"))
    p.add_argument("--negeer-klasse", action="append", default=[], help="klassenaam die geen kenteken is")
    args = p.parse_args()

    for d in args.datasets:
        if not (d / "data.yaml").exists():
            p.error(f"Geen data.yaml gevonden in {d}")

    telling = voeg_samen(args.datasets, args.uitvoer, set(args.negeer_klasse))
    for sleutel, waarde in sorted(telling.items()):
        print(f"{sleutel:35} {waarde}")
    print(f"\nKlaar: {args.uitvoer / 'data.yaml'}")


if __name__ == "__main__":
    main()
