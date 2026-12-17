"""Training engine for UrbanSense AI 5-class road-issue classification."""

from __future__ import annotations

import copy
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score
from torch.utils.data import DataLoader
from tqdm import tqdm

from .dataset import (
    RoadIssueDataset,
    build_transforms,
    build_weighted_sampler,
    compute_class_weights,
)
from .model import build_model, get_parameter_groups
from .utils import get_file_size_mb, load_config, resolve_repo_path, save_json, select_device, set_seed


def _is_oom_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "out of memory" in msg or "mps backend out of memory" in msg or "cannot allocate memory" in msg


def _is_mps_unsupported_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "mps" in msg and ("not implemented" in msg or "unsupported" in msg or "placeholder" in msg)


def _evaluate_loader(
    model: nn.Module,
    loader: DataLoader,
    criterion: nn.Module,
    device: torch.device,
) -> dict[str, Any]:
    """Run evaluation on a DataLoader and compute aggregate + per-class metrics."""
    model.eval()
    total_loss = 0.0
    total_samples = 0
    all_preds: list[int] = []
    all_targets: list[int] = []

    with torch.no_grad():
        for images, targets in loader:
            images = images.to(device, non_blocking=False)
            targets_dev = targets.to(device, non_blocking=False)
            logits = model(images)
            loss = criterion(logits, targets_dev)
            bs = targets.size(0)
            total_loss += float(loss.detach().cpu()) * bs
            total_samples += bs
            preds = logits.argmax(dim=1).detach().cpu().tolist()
            all_preds.extend(preds)
            all_targets.extend(targets.tolist())

    avg_loss = total_loss / max(1, total_samples)
    acc = float(accuracy_score(all_targets, all_preds))
    macro_f1 = float(f1_score(all_targets, all_preds, average="macro", zero_division=0))
    weighted_f1 = float(f1_score(all_targets, all_preds, average="weighted", zero_division=0))
    macro_prec = float(precision_score(all_targets, all_preds, average="macro", zero_division=0))
    macro_rec = float(recall_score(all_targets, all_preds, average="macro", zero_division=0))
    per_class_rec = recall_score(all_targets, all_preds, average=None, zero_division=0).tolist()
    per_class_f1 = f1_score(all_targets, all_preds, average=None, zero_division=0).tolist()

    return {
        "loss": round(avg_loss, 5),
        "accuracy": round(acc, 5),
        "macro_f1": round(macro_f1, 5),
        "weighted_f1": round(weighted_f1, 5),
        "macro_precision": round(macro_prec, 5),
        "macro_recall": round(macro_rec, 5),
        "per_class_recall": [round(float(x), 4) for x in per_class_rec],
        "per_class_f1": [round(float(x), 4) for x in per_class_f1],
    }


def _benchmark_inference_ms(
    model: nn.Module,
    image_size: int,
    device: torch.device,
    runs: int = 50,
) -> float:
    """Measure single-image inference latency in milliseconds."""
    model = model.to(device)
    model.eval()
    dummy = torch.randn(1, 3, image_size, image_size, device=device)
    with torch.no_grad():
        for _ in range(10):
            _ = model(dummy)
        if device.type == "mps":
            torch.mps.synchronize()
        elif device.type == "cuda":
            torch.cuda.synchronize()

        t0 = time.perf_counter()
        for _ in range(runs):
            _ = model(dummy)
        if device.type == "mps":
            torch.mps.synchronize()
        elif device.type == "cuda":
            torch.cuda.synchronize()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0 / runs
    return round(float(elapsed_ms), 2)


def run_experiment(
    experiment_name: str,
    arch: str = "mobilenet_v3_large",
    balancing_mode: str = "standard",  # "standard" | "balanced"
    config_path: str | Path | None = None,
    epochs_override: int | None = None,
) -> dict[str, Any]:
    """Train and validate a single controlled classification experiment."""
    cfg = load_config(config_path)
    seed = int(cfg["project"]["seed"])
    set_seed(seed)

    splits_dir = resolve_repo_path(cfg["data"]["splits_dir"])
    checkpoints_dir = resolve_repo_path(cfg["artifacts"]["checkpoints_dir"])
    reports_dir = resolve_repo_path(cfg["data"]["reports_dir"])
    checkpoints_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    train_df = pd.read_csv(splits_dir / "train.csv")
    val_df = pd.read_csv(splits_dir / "val.csv")
    class_names = [c["name"] for c in cfg["data"]["classes"]]
    num_classes = len(class_names)

    t_cfg = cfg["training"]
    image_size = int(t_cfg["image_size"])
    batch_size = int(t_cfg["batch_size"])
    num_workers = int(t_cfg.get("num_workers", 0))
    epochs = int(epochs_override if epochs_override is not None else t_cfg["epochs"])
    patience = int(t_cfg["early_stopping_patience"])
    lr_backbone = float(t_cfg["lr_backbone"])
    lr_head = float(t_cfg["lr_head"])
    weight_decay = float(t_cfg["weight_decay"])
    label_smoothing = float(t_cfg.get("label_smoothing", 0.05))
    grad_clip = float(t_cfg.get("grad_clip_norm", 2.0))

    train_tf, eval_tf = build_transforms(image_size)
    train_ds = RoadIssueDataset(train_df, transform=train_tf)
    val_ds = RoadIssueDataset(val_df, transform=eval_tf)

    device = select_device("auto")
    print(f"\n{'=' * 72}")
    print(f" EXPERIMENT: {experiment_name} | arch={arch} | balancing={balancing_mode} | device={device}")
    print(f"{'=' * 72}")

    # Retry loop for automatic batch-size reduction on OOM or MPS op fallback
    while True:
        set_seed(seed)
        model, model_meta = build_model(arch=arch, num_classes=num_classes, pretrained=True)
        model = model.to(device)

        if balancing_mode == "balanced":
            sampler = build_weighted_sampler(train_df, power=0.75)
            train_loader = DataLoader(
                train_ds,
                batch_size=batch_size,
                sampler=sampler,
                num_workers=num_workers,
                pin_memory=False,
            )
            cls_weights = compute_class_weights(train_df, num_classes=num_classes, power=0.25).to(device)
            train_criterion = nn.CrossEntropyLoss(weight=cls_weights, label_smoothing=label_smoothing)
        else:
            train_loader = DataLoader(
                train_ds,
                batch_size=batch_size,
                shuffle=True,
                num_workers=num_workers,
                pin_memory=False,
            )
            train_criterion = nn.CrossEntropyLoss(label_smoothing=label_smoothing)

        val_criterion = nn.CrossEntropyLoss()
        val_loader = DataLoader(
            val_ds,
            batch_size=batch_size,
            shuffle=False,
            num_workers=num_workers,
            pin_memory=False,
        )

        optimizer = torch.optim.AdamW(
            get_parameter_groups(model, lr_backbone=lr_backbone, lr_head=lr_head),
            weight_decay=weight_decay,
        )
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
            optimizer,
            T_max=max(1, epochs),
            eta_min=float(t_cfg.get("min_lr", 1e-6)),
        )

        history: list[dict[str, Any]] = []
        best_val_macro_f1 = -1.0
        best_val_metrics: dict[str, Any] = {}
        best_epoch = 0
        best_state_dict: dict[str, Any] | None = None
        no_improve_epochs = 0
        min_epochs_before_stop = min(8, epochs)
        exp_ckpt_path = checkpoints_dir / f"{experiment_name}_best.pt"
        exp_last_path = checkpoints_dir / f"{experiment_name}_last.pt"

        try:
            for epoch in range(1, epochs + 1):
                t_ep = time.perf_counter()
                model.train()
                running_loss = 0.0
                running_correct = 0
                running_total = 0

                for images, targets in tqdm(
                    train_loader, desc=f"[{experiment_name}] Epoch {epoch}/{epochs}", leave=False
                ):
                    images = images.to(device, non_blocking=False)
                    targets = targets.to(device, non_blocking=False)

                    optimizer.zero_grad(set_to_none=True)
                    logits = model(images)
                    loss = train_criterion(logits, targets)
                    loss.backward()
                    if grad_clip > 0:
                        torch.nn.utils.clip_grad_norm_(model.parameters(), grad_clip)
                    optimizer.step()

                    bs = targets.size(0)
                    running_loss += float(loss.detach().cpu()) * bs
                    preds = logits.argmax(dim=1)
                    running_correct += int((preds == targets).sum().detach().cpu())
                    running_total += bs

                scheduler.step()
                train_loss = running_loss / max(1, running_total)
                train_acc = running_correct / max(1, running_total)
                val_metrics = _evaluate_loader(model, val_loader, val_criterion, device)
                ep_dur = round(time.perf_counter() - t_ep, 2)

                lrs = [round(pg["lr"], 7) for pg in optimizer.param_groups]
                row = {
                    "epoch": epoch,
                    "train_loss": round(train_loss, 5),
                    "val_loss": val_metrics["loss"],
                    "train_acc": round(train_acc, 5),
                    "val_acc": val_metrics["accuracy"],
                    "val_macro_f1": val_metrics["macro_f1"],
                    "val_weighted_f1": val_metrics["weighted_f1"],
                    "lr_backbone": lrs[0],
                    "lr_head": lrs[-1],
                    "duration_sec": ep_dur,
                }
                history.append(row)
                print(
                    f"  Epoch {epoch:02d}/{epochs} | "
                    f"train_loss={train_loss:.4f} val_loss={val_metrics['loss']:.4f} | "
                    f"train_acc={train_acc*100:.2f}% val_acc={val_metrics['accuracy']*100:.2f}% | "
                    f"val_macro_f1={val_metrics['macro_f1']:.4f} | lr={lrs[0]:.2e} | {ep_dur:.1f}s"
                )

                # Select best model on validation macro-F1 (critical under class imbalance)
                if val_metrics["macro_f1"] > best_val_macro_f1:
                    best_val_macro_f1 = val_metrics["macro_f1"]
                    best_val_metrics = val_metrics
                    best_epoch = epoch
                    best_state_dict = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
                    no_improve_epochs = 0

                    torch.save(
                        {
                            "experiment_name": experiment_name,
                            "epoch": epoch,
                            "model_state_dict": best_state_dict,
                            "model_meta": model_meta,
                            "class_names": class_names,
                            "class_to_idx": {c: i for i, c in enumerate(class_names)},
                            "image_size": image_size,
                            "balancing_mode": balancing_mode,
                            "val_metrics": val_metrics,
                            "seed": seed,
                        },
                        exp_ckpt_path,
                    )
                else:
                    no_improve_epochs += 1

                # Save rolling last checkpoint every 5 epochs
                if epoch % 5 == 0 or epoch == epochs:
                    torch.save(
                        {
                            "experiment_name": experiment_name,
                            "epoch": epoch,
                            "model_state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
                            "model_meta": model_meta,
                            "class_names": class_names,
                            "image_size": image_size,
                        },
                        exp_last_path,
                    )

                if epoch >= min_epochs_before_stop and no_improve_epochs >= patience:
                    print(f"  [EarlyStopping] No val_macro_f1 improvement for {patience} epochs; stopping at epoch {epoch}.")
                    break

            # Success — break retry loop
            break

        except RuntimeError as exc:
            if _is_oom_error(exc) and batch_size > 8:
                batch_size = max(8, batch_size // 2)
                print(f"  [OOM Recovery] Reducing batch_size to {batch_size} and retrying...")
                if device.type == "mps":
                    torch.mps.empty_cache()
                continue
            if device.type == "mps" and _is_mps_unsupported_error(exc):
                print(f"  [MPS Fallback] Unsupported MPS op ({exc}); falling back to CPU...")
                device = torch.device("cpu")
                continue
            raise

    # Benchmark inference speed on best weights
    assert best_state_dict is not None
    model.load_state_dict(best_state_dict)
    mps_ms = _benchmark_inference_ms(model, image_size, select_device("mps")) if torch.backends.mps.is_available() else None
    cpu_ms = _benchmark_inference_ms(model, image_size, torch.device("cpu"))
    # Move back to CPU to release MPS memory cleanly between experiments
    model.to("cpu")
    if torch.backends.mps.is_available():
        torch.mps.empty_cache()

    ckpt_size_mb = get_file_size_mb(exp_ckpt_path)

    summary = {
        "experiment_name": experiment_name,
        "architecture": arch,
        "balancing_mode": balancing_mode,
        "device_trained": str(device),
        "batch_size_used": batch_size,
        "epochs_run": len(history),
        "best_epoch": best_epoch,
        "checkpoint_path": str(exp_ckpt_path.relative_to(resolve_repo_path("."))),
        "checkpoint_size_mb": ckpt_size_mb,
        "total_params": model_meta["total_params"],
        "weights_pretrained": model_meta["weights"],
        "best_val_metrics": best_val_metrics,
        "inference_latency_ms": {
            "mps": mps_ms,
            "cpu": cpu_ms,
        },
        "history": history,
    }
    save_json(summary, reports_dir / f"{experiment_name}_history.json")
    return summary


def run_all_experiments(
    config_path: str | Path | None = None,
    epochs_override: int | None = None,
) -> dict[str, Any]:
    """Run controlled Experiments A, B, and C, and select best model on validation metrics."""
    cfg = load_config(config_path)
    reports_dir = resolve_repo_path(cfg["data"]["reports_dir"])

    experiments = [
        ("exp_a_mobilenetv3_large_standard", "mobilenet_v3_large", "standard"),
        ("exp_b_mobilenetv3_large_balanced", "mobilenet_v3_large", "balanced"),
        ("exp_c_mobilenetv3_small_balanced", "mobilenet_v3_small", "balanced"),
    ]

    results: list[dict[str, Any]] = []
    for name, arch, bal in experiments:
        res = run_experiment(
            experiment_name=name,
            arch=arch,
            balancing_mode=bal,
            config_path=config_path,
            epochs_override=epochs_override,
        )
        results.append(res)

    # Select winner primarily by validation macro_f1 (tie-break: val_accuracy, cpu latency)
    winner = max(
        results,
        key=lambda r: (
            r["best_val_metrics"]["macro_f1"],
            r["best_val_metrics"]["accuracy"],
            -r["inference_latency_ms"]["cpu"],
        ),
    )

    comparison = {
        "selection_criteria": "Validation Macro-F1 (primary under class imbalance), Validation Accuracy, Class-wise Recall, Size & Latency",
        "selected_experiment": winner["experiment_name"],
        "selected_checkpoint": winner["checkpoint_path"],
        "experiments": [
            {
                "experiment_name": r["experiment_name"],
                "architecture": r["architecture"],
                "balancing_mode": r["balancing_mode"],
                "best_epoch": r["best_epoch"],
                "epochs_run": r["epochs_run"],
                "val_accuracy": r["best_val_metrics"]["accuracy"],
                "val_macro_f1": r["best_val_metrics"]["macro_f1"],
                "val_weighted_f1": r["best_val_metrics"]["weighted_f1"],
                "val_macro_recall": r["best_val_metrics"]["macro_recall"],
                "per_class_recall": r["best_val_metrics"]["per_class_recall"],
                "checkpoint_size_mb": r["checkpoint_size_mb"],
                "total_params": r["total_params"],
                "latency_mps_ms": r["inference_latency_ms"]["mps"],
                "latency_cpu_ms": r["inference_latency_ms"]["cpu"],
            }
            for r in results
        ],
    }
    save_json(comparison, reports_dir / "experiment_comparison.json")

    print("\n" + "=" * 72)
    print(" EXPERIMENT COMPARISON SUMMARY (VALIDATION SET)")
    print("=" * 72)
    for e in comparison["experiments"]:
        print(
            f"  {e['experiment_name']:34s} | val_acc={e['val_accuracy']*100:5.2f}% | "
            f"macro_f1={e['val_macro_f1']:.4f} | size={e['checkpoint_size_mb']:5.2f}MB | "
            f"mps={e['latency_mps_ms']}ms | cpu={e['latency_cpu_ms']}ms"
        )
    print(f"\n  SELECTED MODEL: {comparison['selected_experiment']}")
    return comparison


if __name__ == "__main__":
    run_all_experiments()
