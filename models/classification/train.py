"""CLI entrypoint for UrbanSense AI road-issue classification training."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from models.classification.src.train import run_all_experiments, run_experiment


def main() -> None:
    parser = argparse.ArgumentParser(description="Train UrbanSense road-issue image classifiers.")
    parser.add_argument("--config", type=str, default=None, help="Path to config.yaml")
    parser.add_argument(
        "--experiment",
        type=str,
        default="all",
        choices=["all", "A", "B", "C"],
        help="Run all experiments (A, B, C) or a specific one.",
    )
    parser.add_argument("--epochs", type=int, default=None, help="Override max epochs")
    args = parser.parse_args()

    if args.experiment == "all":
        run_all_experiments(config_path=args.config, epochs_override=args.epochs)
    elif args.experiment == "A":
        run_experiment("exp_a_mobilenetv3_large_standard", "mobilenet_v3_large", "standard", args.config, args.epochs)
    elif args.experiment == "B":
        run_experiment("exp_b_mobilenetv3_large_balanced", "mobilenet_v3_large", "balanced", args.config, args.epochs)
    elif args.experiment == "C":
        run_experiment("exp_c_mobilenetv3_small_balanced", "mobilenet_v3_small", "balanced", args.config, args.epochs)


if __name__ == "__main__":
    main()
