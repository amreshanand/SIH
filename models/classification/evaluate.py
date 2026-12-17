"""CLI entrypoint for evaluating the selected UrbanSense road-issue classifier."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from models.classification.src.evaluate import evaluate_and_export


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate trained UrbanSense road-issue classifier.")
    parser.add_argument("--config", type=str, default=None, help="Path to config.yaml")
    parser.add_argument("--checkpoint", type=str, default=None, help="Optional checkpoint path override")
    args = parser.parse_args()
    evaluate_and_export(config_path=args.config, checkpoint_override=args.checkpoint)


if __name__ == "__main__":
    main()
