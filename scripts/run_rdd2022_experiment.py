#!/usr/bin/env python3
"""Controlled YOLOv8n training runner for approved RDD2022 India 30-epoch experiments.

Strictly preserves existing checkpoints and never modifies models/road_damage.pt.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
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


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while buf := fh.read(1024 * 1024):
            h.update(buf)
    return h.hexdigest()


def mem_snapshot() -> dict[str, float]:
    vm = psutil.virtual_memory()
    proc = psutil.Process()
    return {
        "rss_mb": round(proc.memory_info().rss / (1024 * 1024), 1),
        "sys_used_gb": round((vm.total - vm.available) / (1024 ** 3), 2),
        "sys_avail_gb": round(vm.available / (1024 ** 3), 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run approved 30-epoch YOLOv8n RDD2022 experiment")
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--name", type=str, required=True)
    parser.add_argument("--weights", type=Path, default=Path("models/yolov8n.pt"))
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", type=str, default="mps")
    args = parser.parse_args()

    repo = Path(__file__).resolve().parents[1]
    data_yaml = args.data if args.data.is_absolute() else (repo / args.data)
    weights_path = args.weights if args.weights.is_absolute() else (repo / args.weights)
    project_dir = repo / "models" / "runs"
    run_dir = project_dir / args.name

    if run_dir.exists():
        raise FileExistsError(f"Refusing to overwrite existing run dir: {run_dir}")

    cfg = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    raw_p = Path(str(cfg.get("path", ".")))
    ds_root = raw_p.resolve() if raw_p.is_absolute() else (data_yaml.parent / raw_p).resolve()
    resolved_cfg = dict(cfg)
    resolved_cfg["path"] = str(ds_root)
    run_dir.mkdir(parents=True, exist_ok=True)
    resolved_yaml = run_dir / f"resolved_{data_yaml.name}"
    resolved_yaml.write_text(yaml.safe_dump(resolved_cfg, sort_keys=False), encoding="utf-8")

    try:
        cpu_brand = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
    except Exception:  # noqa: BLE001
        cpu_brand = platform.processor() or "unknown"

    cmd_str = f".venv/bin/python {' '.join(sys.argv)}"
    mem_before = mem_snapshot()
    print(f"[Exp] START {args.name} | epochs={args.epochs} imgsz={args.imgsz} batch={args.batch} workers={args.workers} seed={args.seed} device={args.device}", flush=True)
    print(f"[Exp] Memory before: {mem_before}", flush=True)

    t0 = time.time()
    model = YOLO(str(weights_path))
    model.train(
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
        patience=0,  # Complete all 30 epochs for apples-to-apples comparison
        save=True,
        plots=True,
        val=True,
        cache=False,
        verbose=True,
    )
    train_dur = round(time.time() - t0, 2)
    mem_after_train = mem_snapshot()

    best_pt = run_dir / "weights" / "best.pt"
    last_pt = run_dir / "weights" / "last.pt"
    best_exists = best_pt.exists()
    last_exists = last_pt.exists()

    # Parse results.csv across all epochs
    results_csv = run_dir / "results.csv"
    rows: list[dict[str, str]] = []
    if results_csv.exists():
        with results_csv.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                rows.append({k.strip(): v.strip() for k, v in row.items() if k is not None})

    completed_epochs = len(rows)
    all_losses_finite = bool(rows)
    best_val_epoch = None
    best_val_map50 = -1.0
    best_val_map50_95 = -1.0
    final_losses: dict[str, float] = {}
    for r in rows:
        for k, v in r.items():
            if "loss" in k.lower():
                try:
                    fv = float(v)
                    if not math.isfinite(fv):
                        all_losses_finite = False
                except ValueError:
                    all_losses_finite = False
        try:
            ep = int(float(r["epoch"]))
            m50 = float(r.get("metrics/mAP50(B)", 0.0))
            m95 = float(r.get("metrics/mAP50-95(B)", 0.0))
            # Ultralytics fitness is 0.1*mAP50 + 0.9*mAP50-95
            if (0.1 * m50 + 0.9 * m95) > (0.1 * best_val_map50 + 0.9 * best_val_map50_95):
                best_val_epoch = ep
                best_val_map50 = m50
                best_val_map50_95 = m95
        except (KeyError, ValueError):
            pass

    if rows:
        for k, v in rows[-1].items():
            if "loss" in k.lower():
                final_losses[k] = round(float(v), 5)

    # Validate best.pt explicitly
    val_metrics: dict = {}
    val_dur = 0.0
    if best_exists:
        tv0 = time.time()
        vm = YOLO(str(best_pt))
        v = vm.val(
            data=str(resolved_yaml),
            imgsz=args.imgsz,
            batch=args.batch,
            workers=args.workers,
            device=args.device,
            split="val",
            plots=True,
            verbose=False,
        )
        val_dur = round(time.time() - tv0, 2)
        names = v.names
        per_class = {}
        ap50_l = list(v.box.ap50)
        ap_l = list(v.box.ap)
        p_l = list(v.box.p)
        r_l = list(v.box.r)
        for idx, cid in enumerate(v.box.ap_class_index):
            cname = names[int(cid)]
            pv = float(p_l[idx])
            rv = float(r_l[idx])
            f1v = (2 * pv * rv / (pv + rv)) if (pv + rv) > 0 else 0.0
            per_class[cname] = {
                "precision": round(pv, 4),
                "recall": round(rv, 4),
                "f1": round(f1v, 4),
                "mAP50": round(float(ap50_l[idx]), 4),
                "mAP50_95": round(float(ap_l[idx]), 4),
            }
        mp = float(v.box.mp)
        mr = float(v.box.mr)
        val_metrics = {
            "precision": round(mp, 4),
            "recall": round(mr, 4),
            "f1": round((2 * mp * mr / (mp + mr)) if (mp + mr) > 0 else 0.0, 4),
            "mAP50": round(float(v.box.map50), 4),
            "mAP50_95": round(float(v.box.map), 4),
            "per_class": per_class,
            "speed_ms": {k: round(float(val), 2) for k, val in v.speed.items()},
        }

    # Verify checkpoint load integrity & SHA-256
    best_load_ok = False
    best_sha = None
    best_mb = 0.0
    last_sha = None
    last_mb = 0.0
    if best_exists:
        best_sha = sha256_file(best_pt)
        best_mb = round(best_pt.stat().st_size / (1024 * 1024), 2)
        ckpt = torch.load(str(best_pt), map_location="cpu")
        best_load_ok = isinstance(ckpt, dict) and "model" in ckpt
        del ckpt
    if last_exists:
        last_sha = sha256_file(last_pt)
        last_mb = round(last_pt.stat().st_size / (1024 * 1024), 2)

    if torch.backends.mps.is_available():
        torch.mps.empty_cache()
    mem_after_val = mem_snapshot()

    passed = bool(
        completed_epochs == args.epochs
        and all_losses_finite
        and best_exists
        and last_exists
        and best_load_ok
        and bool(val_metrics)
    )

    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "name": args.name,
        "command": cmd_str,
        "config": {
            "data_yaml": str(data_yaml),
            "base_weights": str(weights_path),
            "base_weights_sha256": sha256_file(weights_path),
            "epochs_requested": args.epochs,
            "epochs_completed": completed_epochs,
            "imgsz": args.imgsz,
            "batch": args.batch,
            "workers": args.workers,
            "seed": args.seed,
            "deterministic": True,
            "patience": 0,
            "device": args.device,
            "classes": cfg.get("names"),
        },
        "hardware": {
            "platform": platform.platform(),
            "chip": cpu_brand,
            "python": sys.version.split()[0],
            "torch": torch.__version__,
            "ultralytics": __import__("ultralytics").__version__,
            "ram_total_gb": round(psutil.virtual_memory().total / (1024 ** 3), 2),
        },
        "memory": {
            "before": mem_before,
            "after_train": mem_after_train,
            "after_val": mem_after_val,
        },
        "duration_s": {
            "train_including_inline_val": train_dur,
            "standalone_val": val_dur,
            "total": round(train_dur + val_dur, 2),
        },
        "verification": {
            "passed": passed,
            "epochs_completed_exact": completed_epochs == args.epochs,
            "all_losses_finite": all_losses_finite,
            "best_pt_exists": best_exists,
            "best_pt_load_ok": best_load_ok,
            "best_pt_size_mb": best_mb,
            "best_pt_sha256": best_sha,
            "last_pt_exists": last_exists,
            "last_pt_size_mb": last_mb,
            "last_pt_sha256": last_sha,
        },
        "best_val_epoch_fitness": {
            "epoch": best_val_epoch,
            "mAP50": round(best_val_map50, 4),
            "mAP50_95": round(best_val_map50_95, 4),
        },
        "final_losses": final_losses,
        "val_metrics_best_pt": val_metrics,
        "artifacts": {
            "run_dir": str(run_dir),
            "best_pt": str(best_pt),
            "last_pt": str(last_pt),
            "results_csv": str(results_csv),
            "resolved_yaml": str(resolved_yaml),
        },
    }
    out_json = run_dir / "experiment_report.json"
    out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"[Exp] DONE {args.name} | passed={passed} | epochs={completed_epochs}/{args.epochs} | best_ep={best_val_epoch} | report={out_json}", flush=True)
    print(json.dumps({
        "name": args.name,
        "passed": passed,
        "duration_s": report["duration_s"],
        "best_val_epoch_fitness": report["best_val_epoch_fitness"],
        "final_losses": final_losses,
        "val_metrics_best_pt": val_metrics,
        "best_pt_sha256": best_sha,
    }, indent=2), flush=True)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
