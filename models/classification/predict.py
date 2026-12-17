"""CLI inference script for UrbanSense AI road-issue classifier (V2 default)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from models.classification.src.inference import DEFAULT_ARTIFACT_PATH, RoadIssueClassifier


def _format_human(result: dict, label: str | None = None) -> str:
    if not result["valid"]:
        prefix = f"[{label}] " if label else ""
        return f"{prefix}ERROR: Invalid image ({result['error']})"

    lines = []
    if label:
        lines.append(f"Image: {label}")
    lines.append(f"Model: {result.get('model_version', 'unknown')} ({result.get('architecture', '')}, T={result.get('temperature', 1.0)})")
    lines.append(f"Predicted class: {result['predicted_class']}")
    if result.get("out_of_scope"):
        lines.append(f"Raw top class: {result.get('raw_top_class')} (OUT OF SCOPE: {result.get('out_of_scope_reason')})")
    lines.append(f"Confidence: {result['confidence_pct']:.1f}% (margin: {result.get('margin', 0.0) * 100.0:.1f}%)")
    lines.append(f"Inference time: {result['inference_time_ms']:.2f} ms ({result['device']})")
    lines.append("")
    lines.append("Probabilities:")
    sorted_probs = sorted(result["probabilities"].items(), key=lambda kv: kv[1], reverse=True)
    for cls_name, prob in sorted_probs:
        lines.append(f"- {cls_name}: {prob * 100.0:.1f}%")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Classify road-issue images using UrbanSense classifier.")
    parser.add_argument("--image", type=str, default=None, help="Path to a single image")
    parser.add_argument("--images", nargs="+", default=None, help="Multiple image paths for batch prediction")
    parser.add_argument("--dir", type=str, default=None, help="Directory of images for batch prediction")
    parser.add_argument("--checkpoint", type=str, default=str(DEFAULT_ARTIFACT_PATH), help="Model checkpoint path")
    parser.add_argument("--device", type=str, default="auto", choices=["auto", "mps", "cuda", "cpu"])
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--no-oos-gating", action="store_true", help="Disable out-of-scope threshold gating")
    parser.add_argument("--json", action="store_true", help="Output raw JSON")
    args = parser.parse_args()

    targets: list[Path] = []
    if args.image:
        targets.append(Path(args.image))
    if args.images:
        targets.extend(Path(p) for p in args.images)
    if args.dir:
        d = Path(args.dir)
        if not d.exists():
            print(f"Directory not found: {d}", file=sys.stderr)
            sys.exit(1)
        targets.extend(
            sorted(p for p in d.iterdir() if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp", ".webp"})
        )

    if not targets:
        parser.error("Provide --image, --images, or --dir.")

    classifier = RoadIssueClassifier(
        checkpoint_path=args.checkpoint,
        device=args.device,
        apply_oos_gating=not args.no_oos_gating,
    )

    if len(targets) == 1 and not args.images and not args.dir:
        res = classifier.predict(targets[0])
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print(_format_human(res))
        if not res["valid"]:
            sys.exit(1)
    else:
        results = classifier.predict_batch(targets, batch_size=args.batch_size)
        if args.json:
            payload = [{"image": str(p), **r} for p, r in zip(targets, results)]
            print(json.dumps(payload, indent=2))
        else:
            for p, r in zip(targets, results):
                print(_format_human(r, label=str(p)))
                print("-" * 50)


if __name__ == "__main__":
    main()
