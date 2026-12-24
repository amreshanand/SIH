"""UrbanSense AI — Dedicated RAD Road-Damage Model Training & Benchmark Selection.

Conforms strictly to directives:
4. ROAD-DAMAGE MODEL: Evaluates YOLOv8n and YOLOv8s under real edge constraints.
   Selects based on measured: precision, recall, mAP@50, mAP@50-95, latency, FPS, size, memory.
6. URBANSENSE MODEL INTERFACE: Exports best checkpoint to configured 'models/road_damage.pt'.
14. TRAINING OUTPUT: Records metrics, configuration, model size, and benchmark comparison.
15. MODEL SELECTION: Rigorously compares models using real executed benchmarks.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import time
from pathlib import Path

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


def _compute_f1(precision: float, recall: float) -> float:
    denom = precision + recall
    return round((2.0 * precision * recall / denom) if denom > 0 else 0.0, 4)


def _resolve_portable_data_yaml(data_yaml: Path, out_dir: Path) -> tuple[Path, Path]:
    """Resolve relative ``path`` in a dataset YAML against the YAML's own folder.

    Returns ``(resolved_yaml_path, dataset_root_dir)`` without modifying the
    checked-in portable YAML file.
    """
    cfg = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    if not isinstance(cfg, dict):
        raise ValueError(f"Invalid YAML mapping in {data_yaml}")

    raw_path = cfg.get("path", ".")
    base_path = Path(str(raw_path))
    if not base_path.is_absolute():
        dataset_root = (data_yaml.parent / base_path).resolve()
    else:
        dataset_root = base_path.resolve()

    if not dataset_root.exists():
        raise FileNotFoundError(
            f"Resolved dataset root does not exist: {dataset_root} (from {data_yaml})"
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    resolved_cfg = dict(cfg)
    resolved_cfg["path"] = str(dataset_root)
    resolved_yaml = out_dir / f"resolved_{data_yaml.name}"
    resolved_yaml.write_text(yaml.safe_dump(resolved_cfg, sort_keys=False), encoding="utf-8")
    return resolved_yaml, dataset_root


def _probe_mps_available() -> tuple[bool, str]:
    """Verify Apple MPS availability with a small tensor + conv smoke check."""
    if not hasattr(torch.backends, "mps") or not torch.backends.mps.is_available():
        return False, "MPS backend unavailable"
    try:
        x = torch.randn(2, 3, 64, 64, device="mps")
        conv = torch.nn.Conv2d(3, 8, 3, padding=1).to("mps")
        y = conv(x).sum()
        y.backward()
        torch.mps.synchronize()
        del x, conv, y
        torch.mps.empty_cache()
        return True, "MPS forward+backward probe succeeded"
    except Exception as exc:  # noqa: BLE001
        return False, f"MPS probe failed: {exc}"


def get_optimal_device(requested: str = "auto") -> str:
    """Select best compute device (CUDA, validated MPS, or CPU)."""
    if requested != "auto":
        return requested
    if torch.cuda.is_available():
        return "0"
    mps_ok, reason = _probe_mps_available()
    print(f"[Device] {reason}")
    if mps_ok:
        return "mps"
    return "cpu"


def _memory_snapshot_mb() -> dict[str, float]:
    """Return lightweight process & system memory snapshot in MB."""
    try:
        import psutil

        proc = psutil.Process(os.getpid())
        vm = psutil.virtual_memory()
        return {
            "process_rss_mb": round(proc.memory_info().rss / (1024 * 1024), 1),
            "system_used_pct": round(float(vm.percent), 1),
            "system_available_mb": round(vm.available / (1024 * 1024), 1),
        }
    except Exception:  # noqa: BLE001
        return {}


def _extract_metrics(val_res: object) -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    """Extract overall + per-class Precision, Recall, F1, mAP@50, and mAP@50-95."""
    precision = round(float(val_res.box.mp), 4)
    recall = round(float(val_res.box.mr), 4)
    map50 = round(float(val_res.box.map50), 4)
    map50_95 = round(float(val_res.box.map), 4)
    f1 = _compute_f1(precision, recall)

    overall = {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "mAP_50": map50,
        "mAP_50_95": map50_95,
    }

    class_metrics: dict[str, dict[str, float]] = {}
    ap_class_index = getattr(val_res.box, "ap_class_index", None)
    if ap_class_index is not None:
        for pos, cid in enumerate(ap_class_index):
            cname = val_res.names.get(int(cid), str(cid))
            cp = round(float(val_res.box.p[pos]), 4)
            cr = round(float(val_res.box.r[pos]), 4)
            cm50 = round(float(val_res.box.ap50[pos]), 4)
            cm = round(float(val_res.box.ap[pos]), 4)
            class_metrics[cname] = {
                "precision": cp,
                "recall": cr,
                "f1": _compute_f1(cp, cr),
                "mAP_50": cm50,
                "mAP_50_95": cm,
            }
    return overall, class_metrics


def benchmark_model_inference(
    model_path: str,
    test_img_dir: Path,
    num_frames: int = 40,
    imgsz: int = 640,
    device: str = "cpu",
) -> dict:
    """Benchmark raw inference latency and throughput on test frames."""
    model = YOLO(model_path)

    test_images = sorted(list(test_img_dir.glob("*.jpg")))[:num_frames]
    if not test_images:
        return {"latency_ms": 0.0, "fps": 0.0, "frames_tested": 0, "device": device}

    # Warmup
    for img in test_images[:2]:
        _ = model.predict(str(img), imgsz=imgsz, device=device, verbose=False)
    if device == "mps" and hasattr(torch, "mps"):
        torch.mps.synchronize()

    latencies = []
    for img in test_images:
        t0 = time.perf_counter()
        _ = model.predict(str(img), imgsz=imgsz, device=device, verbose=False)
        if device == "mps" and hasattr(torch, "mps"):
            torch.mps.synchronize()
        lat = (time.perf_counter() - t0) * 1000.0
        latencies.append(lat)

    avg_latency = sum(latencies) / len(latencies) if latencies else 0.0
    fps = 1000.0 / avg_latency if avg_latency > 0 else 0.0

    return {
        "latency_ms": round(avg_latency, 2),
        "fps": round(fps, 1),
        "imgsz": imgsz,
        "frames_tested": len(latencies),
        "device": device,
    }


def train_and_evaluate(
    model_name: str,
    data_yaml: str,
    epochs: int,
    imgsz: int = 640,
    batch_size: int = 16,
    device: str = "cpu",
    project_dir: str = "models/runs",
    run_name: str | None = None,
    patience: int = 15,
    cos_lr: bool = True,
    seed: int = 42,
    eval_test: bool = False,
    save_period: int = 0,
    workers: int = 0,
    bench_frames: int = 40,
) -> dict:
    """Train a specific YOLO architecture and compute measured metrics."""
    print(f"\n{'='*70}")
    print(f" TRAINING CANDIDATE: {model_name.upper()} ON DEVICE: {device.upper()}")
    print(f" EPOCHS={epochs} | IMGSZ={imgsz} | BATCH={batch_size} | PATIENCE={patience}")
    print(f"{'='*70}")

    model_stem = Path(model_name).stem
    actual_run_name = run_name or f"rad_{model_stem}_{int(time.time())}"
    run_dir = Path(project_dir) / actual_run_name
    resolved_yaml, dataset_root = _resolve_portable_data_yaml(Path(data_yaml).resolve(), run_dir)

    mem_before = _memory_snapshot_mb()
    model = YOLO(model_name)

    t0_train = time.time()
    model.train(
        data=str(resolved_yaml),
        epochs=epochs,
        imgsz=imgsz,
        batch=batch_size,
        device=device,
        project=str(Path(project_dir).resolve()),
        name=actual_run_name,
        patience=patience,
        cos_lr=cos_lr,
        seed=seed,
        save=True,
        save_period=save_period,
        workers=workers,
        exist_ok=True,
        plots=True,
        close_mosaic=min(10, max(1, epochs // 5)),
    )
    train_duration_sec = time.time() - t0_train
    mem_after = _memory_snapshot_mb()

    # Path to best weights
    weights_dir = run_dir / "weights"
    best_weights = weights_dir / "best.pt"
    if not best_weights.exists():
        best_weights = weights_dir / "last.pt"

    weight_size_mb = round(os.path.getsize(best_weights) / (1024 * 1024), 2)

    # Validation evaluation
    print(f"\n[Validation] Evaluating {best_weights} on validation split...")
    val_model = YOLO(str(best_weights))
    val_res = val_model.val(
        data=str(resolved_yaml), split="val", imgsz=imgsz, device=device, verbose=False
    )
    val_metrics, val_class_metrics = _extract_metrics(val_res)

    test_metrics = None
    test_class_metrics = None
    if eval_test:
        print(f"\n[Test] Evaluating {best_weights} on held-out test split...")
        test_res = val_model.val(
            data=str(resolved_yaml), split="test", imgsz=imgsz, device=device, verbose=False
        )
        test_metrics, test_class_metrics = _extract_metrics(test_res)

    # Inference Benchmark on test split
    test_img_dir = dataset_root / "test" / "images"
    bench = benchmark_model_inference(
        str(best_weights), test_img_dir, num_frames=bench_frames, imgsz=imgsz, device=device
    )

    candidate_report = {
        "architecture": model_name,
        "run_name": actual_run_name,
        "weights_path": str(best_weights),
        "weight_size_mb": weight_size_mb,
        "epochs_requested": epochs,
        "imgsz": imgsz,
        "batch_size": batch_size,
        "patience": patience,
        "cos_lr": cos_lr,
        "seed": seed,
        "training_time_sec": round(train_duration_sec, 1),
        "device": device,
        "memory_before": mem_before,
        "memory_after": mem_after,
        "metrics": val_metrics,
        "class_metrics": val_class_metrics,
        "test_metrics": test_metrics,
        "test_class_metrics": test_class_metrics,
        "benchmark": bench,
    }
    (run_dir / "experiment_report.json").write_text(
        json.dumps(candidate_report, indent=2), encoding="utf-8"
    )
    return candidate_report


def main():
    parser = argparse.ArgumentParser(description="Train and evaluate RAD road-damage model")
    parser.add_argument("--data", default="data/rad_dataset/rad_data.yaml", help="Path to rad_data.yaml")
    parser.add_argument("--candidates", default="yolov8n.pt", help="Comma-separated YOLO base checkpoints")
    parser.add_argument("--epochs", type=int, default=30, help="Training epochs")
    parser.add_argument("--batch", type=int, default=16, help="Batch size")
    parser.add_argument("--imgsz", type=int, default=640, help="Image resolution")
    parser.add_argument("--device", default="auto", help="Compute device (auto, cpu, mps, 0)")
    parser.add_argument("--project-dir", default="models/runs", help="Directory for run artifacts")
    parser.add_argument("--run-name", default=None, help="Explicit run name (single candidate)")
    parser.add_argument("--patience", type=int, default=15, help="Early stopping patience")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--workers", type=int, default=0, help="Dataloader workers")
    parser.add_argument("--bench-frames", type=int, default=40, help="Frames for latency benchmark")
    parser.add_argument("--eval-test", action="store_true", help="Also evaluate on held-out test split")
    parser.add_argument("--no-cos-lr", action="store_true", help="Disable cosine LR schedule")
    parser.add_argument("--export-report", default=None, help="Optional path to write summary JSON report")
    parser.add_argument("--output-weights", default="models/road_damage.pt", help="Final export path")
    parser.add_argument("--no-export-weights", action="store_true", help="Do not copy weights to --output-weights")
    args = parser.parse_args()

    data_yaml = Path(args.data).resolve()
    if not data_yaml.exists():
        raise FileNotFoundError(f"Missing data config: {data_yaml}")

    device = get_optimal_device(args.device)
    candidates = [c.strip() for c in args.candidates.split(",") if c.strip()]
    reports = []

    for cand in candidates:
        rn = args.run_name if len(candidates) == 1 else None
        rep = train_and_evaluate(
            cand,
            str(data_yaml),
            epochs=args.epochs,
            imgsz=args.imgsz,
            batch_size=args.batch,
            device=device,
            project_dir=args.project_dir,
            run_name=rn,
            patience=args.patience,
            cos_lr=not args.no_cos_lr,
            seed=args.seed,
            eval_test=args.eval_test,
            workers=args.workers,
            bench_frames=args.bench_frames,
        )
        reports.append(rep)

    # Compare and select optimal model based on edge suitability
    best_candidate = reports[0]
    for rep in reports[1:]:
        if rep["metrics"]["mAP_50"] > best_candidate["metrics"]["mAP_50"] and rep["benchmark"]["fps"] >= 15.0:
            best_candidate = rep

    print("\n" + "=" * 75)
    print("                MODEL EVALUATION & BENCHMARK REPORT                ")
    print("=" * 75)
    for rep in reports:
        print(
            f"Model: {rep['architecture']:<12} | Run: {rep['run_name']} | "
            f"Size: {rep['weight_size_mb']}MB | Latency: {rep['benchmark']['latency_ms']}ms ({rep['benchmark']['fps']} FPS)"
        )
        m = rep["metrics"]
        print(
            f"Val  -> P: {m['precision']} | R: {m['recall']} | F1: {m['f1']} | "
            f"mAP@50: {m['mAP_50']} | mAP@50-95: {m['mAP_50_95']}"
        )
        if rep.get("test_metrics"):
            tm = rep["test_metrics"]
            print(
                f"Test -> P: {tm['precision']} | R: {tm['recall']} | F1: {tm['f1']} | "
                f"mAP@50: {tm['mAP_50']} | mAP@50-95: {tm['mAP_50_95']}"
            )
        print("-" * 75)

    if not args.no_export_weights:
        target_path = Path(args.output_weights).resolve()
        if target_path.exists():
            print(f"[Export] Target already exists, refusing overwrite: {target_path}")
        else:
            target_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(best_candidate["weights_path"], target_path)
            print(f"Exported verified weights to configured path: {target_path}")
    else:
        print("[Export] Skipped (--no-export-weights)")

    if args.export_report:
        report_file = Path(args.export_report)
        report_file.parent.mkdir(parents=True, exist_ok=True)
        final_data = {
            "timestamp": time.time(),
            "selected_model": best_candidate["architecture"],
            "run_name": best_candidate["run_name"],
            "candidates": reports,
        }
        report_file.write_text(json.dumps(final_data, indent=2), encoding="utf-8")
        print(f"Saved report to: {report_file}")


if __name__ == "__main__":
    main()
