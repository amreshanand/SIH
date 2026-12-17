"""CLI entrypoint for V2 4-class model evaluation and artifact export."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from models.classification.src.evaluate_v2 import evaluate_v2_and_export


if __name__ == "__main__":
    evaluate_v2_and_export()
