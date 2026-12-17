"""CLI entrypoint for UrbanSense AI 4-class V2 classifier training."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from models.classification.src.train_v2 import run_v2_training


if __name__ == "__main__":
    run_v2_training()
