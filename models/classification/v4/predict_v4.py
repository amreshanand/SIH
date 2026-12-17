"""CLI inference script for UrbanSense AI Classifier V4 (ROI + 5-Class)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import cv2

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from edge.inference.issue_classifier_v4 import (
    DEFAULT_V4_ARTIFACT_PATH,
    V4IssueClassifierAdapter,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run UrbanSense V4 ROI classification on an image.")
    parser.add_argument("--image", required=True, help="Path to input image")
    parser.add_argument("--checkpoint", default=str(DEFAULT_V4_ARTIFACT_PATH), help="V4 checkpoint path")
    parser.add_argument("--device", default="auto", choices=["auto", "mps", "cuda", "cpu"])
    parser.add_argument("--full-frame", action="store_true", help="Allow full-frame fallback when no ROI exists")
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    args = parser.parse_args()

    img_path = Path(args.image)
    frame_bgr = cv2.imread(str(img_path))
    if frame_bgr is None:
        print(f"ERROR: Could not read image: {img_path}", file=sys.stderr)
        sys.exit(1)

    adapter = V4IssueClassifierAdapter(
        checkpoint_path=args.checkpoint,
        device=args.device,
        allow_full_frame_fallback=args.full_frame,
    )
    res = adapter.classify_bgr_frame(frame_bgr)
    payload = res.to_classification_evidence()

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"Model: {payload['model_version']} ({payload['model_architecture']}, {payload['deployment_status']})")
        print(f"Mode: {payload['inference_mode']} | ROI: {payload['roi_bbox']}")
        print(f"Predicted class: {payload['predicted_class']} (Conf: {payload['confidence']*100:.1f}%, Margin: {(payload['margin'] or 0.0)*100:.1f}%)")
        print(f"Review status: {payload['human_review_status']} | Out-of-scope: {payload['out_of_scope']}")
        print(f"Inference time: {payload['inference_time_ms']:.2f} ms")
        print("Probabilities:")
        for p in payload["predictions"]:
            print(f"- {p['class_name']}: {p['probability']*100:.1f}%")

    if not res.valid:
        sys.exit(1)


if __name__ == "__main__":
    main()
