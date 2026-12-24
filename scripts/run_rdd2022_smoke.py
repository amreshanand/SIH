#!/usr/bin/env python3
"""Run a single controlled 1-epoch YOLOv8n smoke check on Apple MPS/CPU/CUDA.

Strictly non-destructive:
- Never modifies or overwrites models/road_damage.pt or models/yolov8n.pt.
- Writes artifacts into a dedicated models/runs/<name>/ folder.
- Checks finite losses, checkpoint existence, validation execution, and records
  exact command, config, hardware, duration, memory, and metrics in smoke_report.json.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import psutil
import torch
import yaml

# PyTorch 2.6+ compatibility patch for Ultralytics YOLO checkpoint loading
if getattr(torch, "_us_load_patched", None) is None:
    _orig_torch_load = torch.load
    torch.load = lambda *args, **kwargs: _orig_torch_load(
        *args, **{k: v for k, v in kwargs.items() if k != "weights_only"}, weights_only=False
    )
    torch._us_load_patched = True

from ultralytics import YOLO


def mem_snapshot() -> dict[str, float]:
    vm = psutil.virtual_memory()
    proc = psutil.Process()
    return {
        "rss_mb": round(proc.memory_info().rss / (1024 * 1024), 1),
        "sys_used_gb": round((vm.total - vm.available) / (1024 ** 3), 2),
        "sys_avail_gb": round(vm.available / (1024 ** 3), 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 1-epoch YOLOv8n RDD2022 smoke check")
    parser.add_argument("--data", type=Path, required=True, help="Portable dataset data.yaml")
    parser.add_argument("--name", type=str, required=True, help="Unique run name under models/runs/")
    parser.add_argument("--weights", type=Path, default=Path("models/yolov8n.pt"))
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", type=str, default="mps")
    args = parser.parse_args()

    # Enforce 1-epoch safety gate inside this smoke script
    if args.epochs != 1:
        raise ValueError("Smoke-check script strictly enforces --epochs=1!")

    repo = Path(__file__).resolve().parents[1]
    data_yaml = args.data if args.data.is_absolute() else (repo / args.data)
    weights_path = args.weights if args.weights.is_absolute() else (repo / args.weights)
    project_dir = repo / "models" / "runs"
    run_dir = project_dir / args.name

    # Never overwrite an existing experiment directory
    if run_dir.exists():
        raise FileExistsError(f"Refusing to overwrite existing run dir: {run_dir}")

    # Resolve portable path into run_dir
    cfg = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    raw_p = Path(str(cfg.get("path", ".")))
    ds_root = raw_p.resolve() if raw_p.is_absolute() else (data_yaml.parent / raw_p).resolve()
    resolved_cfg = dict(cfg)
    resolved_cfg["path"] = str(ds_root)
    run_dir.mkdir(parents=True, exist_ok=True)
    resolved_yaml = run_dir / f"resolved_{data_yaml.name}"
    resolved_yaml.write_text(yaml.safe_dump(resolved_cfg, sort_keys=False), encoding="utf-8")

    # Hardware snapshot
    try:
        cpu_brand = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
    except Exception:  # noqa: BLE001
        cpu_brand = platform.processor() or "unknown"

    mem_before = mem_snapshot()
    cmd_str = " ".join(sys.argv)
    print(f"[Smoke] Starting {args.name} | device={args.device} imgsz={args.imgsz} batch={args.batch} workers={args.workers} epochs={args.epochs}", flush=True)
    print(f"[Smoke] Resolved YAML: {resolved_yaml}", flush=True)
    print(f"[Smoke] Memory before: {mem_before}", flush=True)

    t0 = time.time()
    model = YOLO(str(weights_path))
    train_results = model.train(
        data=str(resolved_yaml),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        workers=args.workers,
        device=args.device,
        project=str(project_dir),
        name=args.name,
        exist_ok=True,
        seed=args.seed,
        deterministic=True,
        patience=0,
        save=True,
        plots=True,
        val=True,
        cache=False,
        verbose=True,
    )
    train_dur = round(time.time() - t0, 2)
    mem_after_train = mem_snapshot()

    # Check weights
    best_pt = run_dir / "weights" / "best.pt"
    last_pt = run_dir / "weights" / "last.pt"
    best_exists = best_pt.exists()
    last_exists = last_pt.exists()
    best_mb = round(best_pt.stat().st_size / (1024 * 1024), 2) if best_exists else 0.0

    # Parse results.csv and verify finite losses
    results_csv = run_dir / "results.csv"
    csv_rows: list[dict[str, str]] = []
    losses_finite = False
    loss_values: dict[str, float] = {}
    if results_csv.exists():
        with results_csv.open(encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                csv_rows.append({k.strip(): v.strip() for k, v in row.items() if k is not None})
        if csv_rows:
            last_row = csv_rows[-1]
            losses_finite = True
            for k, v in last_row.items():
                if "loss" in k.lower():
                    fv = float(v)
                    loss_values[k] = round(fv, 5)
                    if not math.isfinite(fv):
                        losses_finite = False

    # Run explicit val() on best.pt to capture per-class metrics + inference speed
    val_metrics: dict = {}
    val_dur = 0.0
    if best_exists:
        tv0 = time.time()
        val_model = YOLO(str(best_pt))
        v = val_model.val(
            data=str(resolved_yaml),
            imgsz=args.imgsz,
            batch=args.batch,
            workers=args.workers,
            device=args.device,
            split="val",
            plots=False,
            verbose=False,
        )
        val_dur = round(time.time() - tv0, 2)
        names = v.names
        per_class = {}
        ap50_list = list(v.box.ap50) if hasattr(v.box, "ap50") else []
        ap_list = list(v.box.ap) if hasattr(v.box, "ap") else []
        cls_p = list(v.box.p) if hasattr(v.box, "p") else []
        cls_r = list(v.box.r) if hasattr(v.box, "r") else []
        for idx, cid in enumerate(getattr(v.box, "ap_class_index", [])):
            cname = names[int(cid)]
            p_v = float(cls_p[idx]) if idx < len(cls_p) else 0.0
            r_v = float(cls_r[idx]) if idx < len(cls_r) else 0.0
            per_class[cname] = {
                "precision": round(p_v, 4),
                "recall": round(r_v, 4),
                "mAP50": round(float(ap50_list[idx]) if idx < len(ap50_list) else 0.0, 4),
                "mAP50_95": round(float(ap_list[idx]) if idx < len(ap_list) else 0.0, 4),
            }
        mp = float(v.box.mp)
        mr = float(v.box.mr)
        f1 = (2 * mp * mr / (mp + mr)) if (mp + mr) > 0 else 0.0
        val_metrics = {
            "precision": round(mp, 4),
            "recall": round(mr, 4),
            "f1": round(f1, 4),
            "mAP50": round(float(v.box.map50), 4),
            "mAP50_95": round(float(v.box.map), 4),
            "per_class": per_class,
            "speed_ms": {k: round(float(val), 2) for k, val in v.speed.items()},
        }

    mem_after_val = mem_snapshot()
    if torch.backends.mps.is_available():
        torch.mps.empty_cache()

    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "name": args.name,
        "command": f".venv/bin/python {cmd_str}",
        "config": {
            "data_yaml": str(data_yaml),
            "base_weights": str(weights_path),
            "epochs": args.epochs,
            "imgsz": args.imgsz,
            "batch": args.batch,
            "workers": args.workers,
            "seed": args.seed,
            "deterministic": True,
            "device": args.device,
            "classes": cfg.get("names"),
        },
        "hardware": {
            "platform": platform.platform(),
            "chip": cpu_brand,
            "python": sys.version.split()[0],
            "torch": torch.__version__,
            "ram_total_gb": round(psutil.virtual_memory().total / (1024 ** 3), 2),
        },
        "memory_mb": {
            "before": mem_before,
            "after_train": mem_after_train,
            "after_val": mem_after_val,
        },
        "duration_s": {
            "train_including_inline_val": train_dur,
            "standalone_val": val_dur,
            "total": round(train_dur + val_dur, 2),
        },
        "checks": {
            "best_pt_exists": best_exists,
            "best_pt_size_mb": best_mb,
            "last_pt_exists": last_exists,
            "results_csv_exists": results_csv.exists(),
            "losses_finite": losses_finite,
            "passed": bool(best_exists and last_exists and results_csv.exists() and losses_finite and bool(val_metrics)),
        },
        "loss_values_epoch_1": loss_values,
        "val_metrics": val_metrics,
        "artifacts": {
            "run_dir": str(run_dir),
            "best_pt": str(best_pt),
            "last_pt": str(last_pt),
            "results_csv": str(results_csv),
            "resolved_yaml": str(resolved_yaml),
        },
    }
    report_path = run_dir / "smoke_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"[Smoke] COMPLETE — passed={report['checks']['passed']} | report={report_path}", flush=True)
    print(json.dumps({
        "name": args.name,
        "duration_s": report["duration_s"],
        "losses_finite": losses_finite,
        "loss_values": loss_values,
        "val_metrics": val_metrics,
        "best_pt_size_mb": best_mb,
    }, indent=2), flush=True)
    return 0 if report["checks"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
