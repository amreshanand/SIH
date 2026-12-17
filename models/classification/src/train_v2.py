"""Dataset V2 Materialization & Two-Stage Training Pipeline (4-Class Clean Baseline)."""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from PIL import Image, ImageOps
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score
from torch.utils.data import DataLoader
from torchvision import transforms
from tqdm import tqdm

from .dataset import (
    IMAGENET_MEAN,
    IMAGENET_STD,
    RoadIssueDataset,
    build_weighted_sampler,
    compute_class_weights,
)
from .model import build_model, get_parameter_groups
from .train import _benchmark_inference_ms, _evaluate_loader, _is_mps_unsupported_error, _is_oom_error
from .utils import get_file_size_mb, load_json, resolve_repo_path, save_json, select_device, set_seed


V2_CLASSES = [
    "Broken Road Sign Issues",
    "Damaged Road Issues",
    "Illegal Parking Issues",
    "Pothole Issues",
]


def build_v2_transforms(image_size: int = 224) -> tuple[transforms.Compose, transforms.Compose]:
    """Domain-invariant V2 transforms (includes RandomGrayscale + gentle RandomErasing)."""
    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(image_size, scale=(0.75, 1.0), ratio=(0.85, 1.15)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomRotation(degrees=8),
        transforms.RandomGrayscale(p=0.35),
        transforms.ColorJitter(brightness=0.20, contrast=0.20, saturation=0.20, hue=0.04),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
        transforms.RandomErasing(p=0.15, scale=(0.02, 0.08)),
    ])
    eval_tf = transforms.Compose([
        transforms.Resize(int(round(image_size * 256 / 224))),
        transforms.CenterCrop(image_size),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])
    return train_tf, eval_tf


def prepare_v2_splits(materialize: bool = True) -> dict[str, pd.DataFrame]:
    """Load DATASET_V2_MANIFEST.json and materialize clean RGB splits under data/v2/."""
    manifest = load_json(resolve_repo_path("models/classification/DATASET_V2_MANIFEST.json"))
    df = pd.DataFrame(manifest["v2_core_samples"])
    class_to_idx = {c: i for i, c in enumerate(V2_CLASSES)}
    df["class_idx"] = df["class_name"].map(class_to_idx)
    df["split"] = df["v2_split"]

    v2_dir = resolve_repo_path("models/classification/data/v2")
    splits_dir = v2_dir / "splits"
    splits_dir.mkdir(parents=True, exist_ok=True)

    if materialize:
        processed_dir = v2_dir / "processed"
        if processed_dir.exists():
            shutil.rmtree(processed_dir)
        repo_root = resolve_repo_path(".")
        proc_paths: list[str] = []
        for _, row in tqdm(df.iterrows(), total=len(df), desc="Materializing Dataset V2 RGB", leave=False):
            src = resolve_repo_path(str(row["raw_path"]))
            dst_dir = processed_dir / str(row["split"]) / str(row["class_name"])
            dst_dir.mkdir(parents=True, exist_ok=True)
            dst = dst_dir / src.name
            with Image.open(src) as im:
                ImageOps.exif_transpose(im).convert("RGB").save(dst, format="JPEG", quality=95)
            proc_paths.append(str(dst.relative_to(repo_root)))
        df["processed_path"] = proc_paths
    else:
        df["processed_path"] = df["raw_path"]

    df.to_csv(splits_dir / "all_v2_samples.csv", index=False)
    out: dict[str, pd.DataFrame] = {}
    for sp in ("train", "val", "test"):
        sub = df[df["split"] == sp].reset_index(drop=True)
        sub.to_csv(splits_dir / f"{sp}.csv", index=False)
        out[sp] = sub

    # Assert 0 overlap across V2 splits
    g_sets = {sp: set(out[sp]["leakage_group"]) for sp in ("train", "val", "test")}
    assert len(g_sets["train"] & g_sets["val"]) == 0
    assert len(g_sets["train"] & g_sets["test"]) == 0
    assert len(g_sets["val"] & g_sets["test"]) == 0
    return out


def _fit_temperature_scaling(
    model: nn.Module,
    val_loader: DataLoader,
    device: torch.device,
) -> tuple[float, float, float]:
    """Fit post-hoc temperature T > 0 on validation logits only (never test)."""
    model.eval()
    logits_list = []
    targets_list = []
    with torch.no_grad():
        for imgs, targets in val_loader:
            logits_list.append(model(imgs.to(device)).detach().cpu())
            targets_list.append(targets)
    logits = torch.cat(logits_list, dim=0)
    targets = torch.cat(targets_list, dim=0)

    nll_criterion = nn.CrossEntropyLoss()
    nll_before = float(nll_criterion(logits, targets))

    log_temp = torch.nn.Parameter(torch.zeros(1))
    opt = torch.optim.LBFGS([log_temp], lr=0.05, max_iter=60)

    def _closure():
        opt.zero_grad()
        temp = torch.exp(log_temp).clamp(0.1, 10.0)
        loss = nll_criterion(logits / temp, targets)
        loss.backward()
        return loss

    opt.step(_closure)
    best_temp = float(torch.exp(log_temp).clamp(0.1, 10.0).item())
    nll_after = float(nll_criterion(logits / best_temp, targets))
    return round(best_temp, 4), round(nll_before, 5), round(nll_after, 5)


def train_v2_model(
    experiment_name: str,
    arch: str,
    splits: dict[str, pd.DataFrame],
    seed: int = 42,
    image_size: int = 224,
    batch_size: int = 32,
    stage1_epochs: int = 4,
    stage2_epochs: int = 26,
    patience: int = 6,
) -> dict[str, Any]:
    """Run two-stage V2 fine-tuning on clean 4-class canonical splits."""
    set_seed(seed)
    checkpoints_dir = resolve_repo_path("models/classification/checkpoints")
    reports_dir = resolve_repo_path("models/classification/reports/v2")
    checkpoints_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    train_df = splits["train"]
    val_df = splits["val"]
    num_classes = len(V2_CLASSES)
    train_tf, eval_tf = build_v2_transforms(image_size)
    train_ds = RoadIssueDataset(train_df, transform=train_tf)
    val_ds = RoadIssueDataset(val_df, transform=eval_tf)
    device = select_device("auto")

    print(f"\n{'=' * 72}")
    print(f" V2 EXPERIMENT: {experiment_name} | arch={arch} | device={device} | classes={num_classes}")
    print(f"{'=' * 72}")

    while True:
        set_seed(seed)
        model, model_meta = build_model(arch=arch, num_classes=num_classes, pretrained=True, dropout=0.35)
        model = model.to(device)

        sampler = build_weighted_sampler(train_df, power=0.50)
        train_loader = DataLoader(train_ds, batch_size=batch_size, sampler=sampler, num_workers=0)
        val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=0)

        cls_weights = compute_class_weights(train_df, num_classes=num_classes, power=0.35).to(device)
        train_criterion = nn.CrossEntropyLoss(weight=cls_weights, label_smoothing=0.08)
        val_criterion = nn.CrossEntropyLoss()

        history: list[dict[str, Any]] = []
        best_val_macro_f1 = -1.0
        best_val_metrics: dict[str, Any] = {}
        best_epoch = 0
        best_state_dict: dict[str, Any] | None = None
        exp_ckpt_path = checkpoints_dir / f"{experiment_name}_best.pt"

        try:
            # ---- Stage 1: Frozen backbone, head warmup ----
            for name, param in model.named_parameters():
                param.requires_grad = name.startswith("classifier.")
            opt_s1 = torch.optim.AdamW(
                [p for p in model.parameters() if p.requires_grad],
                lr=1e-3,
                weight_decay=1e-3,
            )

            for epoch in range(1, stage1_epochs + 1):
                t0 = time.perf_counter()
                model.train()
                run_loss, run_corr, run_tot = 0.0, 0, 0
                for imgs, targets in train_loader:
                    imgs, targets = imgs.to(device), targets.to(device)
                    opt_s1.zero_grad(set_to_none=True)
                    logits = model(imgs)
                    loss = train_criterion(logits, targets)
                    loss.backward()
                    opt_s1.step()
                    bs = targets.size(0)
                    run_loss += float(loss.detach().cpu()) * bs
                    run_corr += int((logits.argmax(dim=1) == targets).sum().detach().cpu())
                    run_tot += bs

                tr_loss = run_loss / max(1, run_tot)
                tr_acc = run_corr / max(1, run_tot)
                val_m = _evaluate_loader(model, val_loader, val_criterion, device)
                dur = round(time.perf_counter() - t0, 2)
                history.append({
                    "epoch": epoch,
                    "stage": 1,
                    "train_loss": round(tr_loss, 5),
                    "val_loss": val_m["loss"],
                    "train_acc": round(tr_acc, 5),
                    "val_acc": val_m["accuracy"],
                    "val_macro_f1": val_m["macro_f1"],
                    "val_weighted_f1": val_m["weighted_f1"],
                    "lr_backbone": 0.0,
                    "lr_head": 1e-3,
                    "duration_sec": dur,
                })
                print(
                    f"  [S1] Epoch {epoch:02d} | tr_loss={tr_loss:.4f} val_loss={val_m['loss']:.4f} | "
                    f"tr_acc={tr_acc*100:.2f}% val_acc={val_m['accuracy']*100:.2f}% | "
                    f"val_macro_f1={val_m['macro_f1']:.4f} | {dur:.1f}s"
                )
                if val_m["macro_f1"] > best_val_macro_f1:
                    best_val_macro_f1 = val_m["macro_f1"]
                    best_val_metrics = val_m
                    best_epoch = epoch
                    best_state_dict = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

            # ---- Stage 2: Unfreeze all layers, low backbone LR ----
            for param in model.parameters():
                param.requires_grad = True
            opt_s2 = torch.optim.AdamW(
                get_parameter_groups(model, lr_backbone=5e-5, lr_head=3e-4),
                weight_decay=1e-3,
            )
            sched_s2 = torch.optim.lr_scheduler.CosineAnnealingLR(
                opt_s2, T_max=max(1, stage2_epochs), eta_min=1e-6
            )

            no_improve = 0
            for s2_ep in range(1, stage2_epochs + 1):
                epoch = stage1_epochs + s2_ep
                t0 = time.perf_counter()
                model.train()
                run_loss, run_corr, run_tot = 0.0, 0, 0
                for imgs, targets in train_loader:
                    imgs, targets = imgs.to(device), targets.to(device)
                    opt_s2.zero_grad(set_to_none=True)
                    logits = model(imgs)
                    loss = train_criterion(logits, targets)
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
                    opt_s2.step()
                    bs = targets.size(0)
                    run_loss += float(loss.detach().cpu()) * bs
                    run_corr += int((logits.argmax(dim=1) == targets).sum().detach().cpu())
                    run_tot += bs

                sched_s2.step()
                tr_loss = run_loss / max(1, run_tot)
                tr_acc = run_corr / max(1, run_tot)
                val_m = _evaluate_loader(model, val_loader, val_criterion, device)
                dur = round(time.perf_counter() - t0, 2)
                lrs = [round(pg["lr"], 7) for pg in opt_s2.param_groups]

                history.append({
                    "epoch": epoch,
                    "stage": 2,
                    "train_loss": round(tr_loss, 5),
                    "val_loss": val_m["loss"],
                    "train_acc": round(tr_acc, 5),
                    "val_acc": val_m["accuracy"],
                    "val_macro_f1": val_m["macro_f1"],
                    "val_weighted_f1": val_m["weighted_f1"],
                    "lr_backbone": lrs[0],
                    "lr_head": lrs[-1],
                    "duration_sec": dur,
                })
                print(
                    f"  [S2] Epoch {epoch:02d} | tr_loss={tr_loss:.4f} val_loss={val_m['loss']:.4f} | "
                    f"tr_acc={tr_acc*100:.2f}% val_acc={val_m['accuracy']*100:.2f}% | "
                    f"val_macro_f1={val_m['macro_f1']:.4f} | lr={lrs[0]:.2e} | {dur:.1f}s"
                )

                if val_m["macro_f1"] > best_val_macro_f1:
                    best_val_macro_f1 = val_m["macro_f1"]
                    best_val_metrics = val_m
                    best_epoch = epoch
                    best_state_dict = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
                    no_improve = 0
                else:
                    no_improve += 1

                if s2_ep >= 6 and no_improve >= patience:
                    print(f"  [EarlyStopping] No val_macro_f1 improvement for {patience} Stage-2 epochs; stopping at epoch {epoch}.")
                    break

            break

        except RuntimeError as exc:
            if _is_oom_error(exc) and batch_size > 8:
                batch_size = max(8, batch_size // 2)
                print(f"  [OOM Recovery] Reducing batch_size to {batch_size}...")
                if device.type == "mps":
                    torch.mps.empty_cache()
                continue
            if device.type == "mps" and _is_mps_unsupported_error(exc):
                print("  [MPS Fallback] Switching to CPU...")
                device = torch.device("cpu")
                continue
            raise

    assert best_state_dict is not None
    model.load_state_dict(best_state_dict)
    temp, nll_before, nll_after = _fit_temperature_scaling(model, val_loader, device)
    print(f"  [Calibration] Validation temperature T={temp:.4f} (NLL {nll_before:.4f} -> {nll_after:.4f})")

    torch.save(
        {
            "version": "2.0.0",
            "experiment_name": experiment_name,
            "epoch": best_epoch,
            "model_state_dict": best_state_dict,
            "model_meta": model_meta,
            "class_names": V2_CLASSES,
            "class_to_idx": {c: i for i, c in enumerate(V2_CLASSES)},
            "idx_to_class": {str(i): c for i, c in enumerate(V2_CLASSES)},
            "image_size": image_size,
            "imagenet_mean": IMAGENET_MEAN,
            "imagenet_std": IMAGENET_STD,
            "temperature": temp,
            "val_nll_before_calib": nll_before,
            "val_nll_after_calib": nll_after,
            "val_metrics": best_val_metrics,
            "seed": seed,
        },
        exp_ckpt_path,
    )

    mps_ms = _benchmark_inference_ms(model, image_size, select_device("mps")) if torch.backends.mps.is_available() else None
    cpu_ms = _benchmark_inference_ms(model, image_size, torch.device("cpu"))
    model.to("cpu")
    if torch.backends.mps.is_available():
        torch.mps.empty_cache()

    summary = {
        "version": "2.0.0",
        "experiment_name": experiment_name,
        "architecture": arch,
        "device_trained": str(device),
        "batch_size_used": batch_size,
        "epochs_run": len(history),
        "best_epoch": best_epoch,
        "checkpoint_path": str(exp_ckpt_path.relative_to(resolve_repo_path("."))),
        "checkpoint_size_mb": get_file_size_mb(exp_ckpt_path),
        "total_params": model_meta["total_params"],
        "weights_pretrained": model_meta["weights"],
        "temperature": temp,
        "val_nll_before_calib": nll_before,
        "val_nll_after_calib": nll_after,
        "best_val_metrics": best_val_metrics,
        "inference_latency_ms": {"mps": mps_ms, "cpu": cpu_ms},
        "history": history,
    }
    save_json(summary, reports_dir / f"{experiment_name}_history.json")
    return summary


def run_v2_training() -> dict[str, Any]:
    reports_dir = resolve_repo_path("models/classification/reports/v2")
    reports_dir.mkdir(parents=True, exist_ok=True)
    splits = prepare_v2_splits(materialize=True)

    print("[V2 DATA] Canonical splits verified:")
    for sp, df in splits.items():
        counts = df["class_name"].value_counts().to_dict()
        print(f"  {sp.upper()}: {len(df)} groups | {counts}")

    res_large = train_v2_model("v2_mobilenetv3_large", "mobilenet_v3_large", splits)
    res_small = train_v2_model("v2_mobilenetv3_small", "mobilenet_v3_small", splits)

    candidates = [res_large, res_small]
    winner = max(
        candidates,
        key=lambda r: (
            r["best_val_metrics"]["macro_f1"],
            r["best_val_metrics"]["accuracy"],
            -r["inference_latency_ms"]["cpu"],
        ),
    )

    comp = {
        "version": "2.0.0",
        "taxonomy": "4-class clean baseline (Mixed Issues & speed-bump Damaged Road groups excluded)",
        "classes": V2_CLASSES,
        "selected_experiment": winner["experiment_name"],
        "selected_checkpoint": winner["checkpoint_path"],
        "experiments": [
            {
                "experiment_name": r["experiment_name"],
                "architecture": r["architecture"],
                "best_epoch": r["best_epoch"],
                "epochs_run": r["epochs_run"],
                "val_accuracy": r["best_val_metrics"]["accuracy"],
                "val_macro_f1": r["best_val_metrics"]["macro_f1"],
                "val_weighted_f1": r["best_val_metrics"]["weighted_f1"],
                "val_macro_recall": r["best_val_metrics"]["macro_recall"],
                "per_class_recall": r["best_val_metrics"]["per_class_recall"],
                "per_class_f1": r["best_val_metrics"]["per_class_f1"],
                "temperature": r["temperature"],
                "checkpoint_size_mb": r["checkpoint_size_mb"],
                "total_params": r["total_params"],
                "latency_mps_ms": r["inference_latency_ms"]["mps"],
                "latency_cpu_ms": r["inference_latency_ms"]["cpu"],
            }
            for r in candidates
        ],
    }
    save_json(comp, reports_dir / "v2_experiment_comparison.json")
    print("\n[V2 TRAINING COMPLETE] Selected:", comp["selected_experiment"])
    for e in comp["experiments"]:
        print(
            f"  {e['experiment_name']:24s} | val_acc={e['val_accuracy']*100:5.2f}% | "
            f"macro_f1={e['val_macro_f1']:.4f} | size={e['checkpoint_size_mb']:5.2f}MB | "
            f"mps={e['latency_mps_ms']}ms | cpu={e['latency_cpu_ms']}ms"
        )
    return comp


if __name__ == "__main__":
    run_v2_training()
