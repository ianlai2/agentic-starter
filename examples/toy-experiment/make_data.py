"""Make data/patients.csv: several visits per patient, a patient-level outcome.

Each patient has an outcome ``y`` (0 or 1) and 4 visits. The signal features
``x1`` to ``x3`` shift with ``y`` and share a per-patient offset, so visits of the
same patient look alike: a split that puts one patient's visits on both sides
leaks. ``n1`` to ``n3`` are pure noise.

    python make_data.py data/patients.csv
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np

PATIENTS = 80
VISITS = 4
SHIFT = 1.0


def rows(seed: int = 20261209) -> list[list[str]]:
    rng = np.random.default_rng(seed)
    out = []
    for patient in range(PATIENTS):
        y = int(rng.integers(0, 2))
        offset = rng.normal(0.0, 0.8, size=3)
        for visit in range(VISITS):
            signal = SHIFT * y + offset + rng.normal(0.0, 0.6, size=3)
            noise = rng.normal(0.0, 1.0, size=3)
            values = [f"{v:.4f}" for v in [*signal, *noise]]
            out.append([f"p{patient:03d}", str(visit), *values, str(y)])
    return out


def main(path: str) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["patient", "visit", "x1", "x2", "x3", "n1", "n2", "n3", "y"])
        writer.writerows(rows())


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/patients.csv")
