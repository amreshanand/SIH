"""Train UrbanSense AI V3 Experiments A through E cleanly without modifying V2."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import torch.nn.functional as F
from sklearn.metrics import accuracy_score, f1_score, recall_score
from torch.utils.data import DataLoader

from models.classification.src.dataset import build_weighted_sampler, compute_class_weights
from models.classification.src.train import _benchmark_inference_ms
from models.classification.src.utils import get_file_size_mb, resolve_repo_path, save_json, select_device, set_seed
from models.classification.v3.augmentations_v3 import build_v3_transforms
from models.classification.v3.dataset_v3 import (
    TARGET_RAD_OUT_OF_SCOPE,
    TARGET_RAD_PAVEMENT_SUPERCLASS,
    V3_CLASSES,
    MixedDomainBatchSampler,
    V3ClassificationDataset,
    build_domain_balanced_kaggle_sampler,
    load_v3_split_df,
)
from models.classification.v3.models_v3 import build_v3_model, get_v3_parameter_groups

logger = logging.getLogger("urbansense.v3.train")


def _select_device_logged() -> tuple[torch.device, str]:
    dev = select_device("auto")
    note = f"Selected acceleration device: {dev}"
    if dev.type == "cpu":
        logger.warning("Apple MPS/CUDA unavailable — falling back to CPU explicitly.")
        note = "CPU fallback activated explicitly (MPS/CUDA unavailable)."
    return dev, note


def _eval_kaggle(model: nn.Module, loader: DataLoader, device: torch.device) -> tuple[dict[str, Any], torch.Tensor, torch.Tensor]:
    model.eval()
    logits_all, targets_all = [], []
    with torch.no_grad():
        for imgs, targets in loader:
            logits_all.append(model(imgs.to(device)).detach().cpu())
            targets_all.append(targets)
    logits = torch.cat(logits_all, dim=0)
    targets = torch.cat(targets_all, dim=0)
    probs = torch.softmax(logits, dim=1).numpy()
    preds = probs.argmax(axis=1)
    y_true = targets.numpy()
    per_r = recall_score(y_true, preds, average=None, labels=[0, 1, 2, 3], zero_division=0)
    per_f1 = f1_score(y_true, preds, average=None, labels=[0, 1, 2, 3], zero_division=0)
    metrics = {
        "accuracy": round(float(accuracy_score(y_true, preds)), 5),
        "macro_f1": round(float(f1_score(y_true, preds, average="macro", zero_division=0)), 5),
        "weighted_f1": round(float(f1_score(y_true, preds, average="weighted", zero_division=0)), 5),
        "macro_recall": round(float(recall_score(y_true, preds, average="macro", zero_division=0)), 5),
        "damaged_road_recall": round(float(per_r[1]), 4),
        "per_class_recall": [round(float(x), 4) for x in per_r],
        "per_class_f1": [round(float(x), 4) for x in per_f1],
    }
    return metrics, logits, targets


def _eval_rad_val(model: nn.Module, rad_rd_loader: DataLoader, rad_sb_loader: DataLoader, device: torch.device) -> dict[str, float]:
    model.eval()
    rd_preds, sb_preds = [], []
    with torch.no_grad():
        for imgs, _ in rad_rd_loader:
            probs = torch.softmax(model(imgs.to(device)).detach().cpu(), dim=1)
            rd_preds.extend(probs.argmax(dim=1).tolist())
        for imgs, _ in rad_sb_loader:
            probs = torch.softmax(model(imgs.to(device)).detach().cpu(), dim=1)
            sb_preds.extend(probs.argmax(dim=1).tolist())

    rd_arr = np.array(rd_preds, dtype=int)
    pavement_recall = float(np.isin(rd_arr, [1, 3]).mean()) if len(rd_arr) else 0.0
    illegal_parking_fp = float((rd_arr == 2).mean()) if len(rd_arr) else 0.0
    sb_arr = np.array(sb_preds, dtype=int)
    sb_pavement_fp = float(np.isin(sb_arr, [1, 3]).mean()) if len(sb_arr) else 0.0
    return {
        "rad_val_pavement_recall": round(pavement_recall, 4),
        "rad_val_illegal_parking_fp": round(illegal_parking_fp, 4),
        "rad_val_speedbump_pavement_fp": round(sb_pavement_fp, 4),
    }


def _fit_temperature(logits: torch.Tensor, targets: torch.Tensor) -> tuple[float, float, float]:
    nll_crit = nn.CrossEntropyLoss()
    before_nll = float(nll_crit(logits, targets).item())
    log_temp = torch.nn.Parameter(torch.zeros(1))
    opt = torch.optim.LBFGS([log_temp], lr=0.05, max_iter=60)

    def _closure():
        opt.zero_grad()
        temp = torch.exp(log_temp).clamp(0.1, 10.0)
        loss = nll_crit(logits / temp, targets)
        loss.backward()
        return loss

    opt.step(_closure)
    T = float(torch.exp(log_temp).clamp(0.1, 10.0).item())
    with torch.no_grad():
        after_nll = float(nll_crit(logits / T, targets).item())
    return round(T, 4), round(before_nll, 5), round(after_nll, 5)


def run_single_v3_experiment(
    exp_name: str,
    arch: str,
    aug_mode: str,
    sampling_mode: str,
    use_mixed_rad: bool,
    seed: int = 42,
    stage1_epochs: int = 4,
    max_epochs: int = 24,
    patience: int = 6,
    batch_size: int = 32,
) -> dict[str, Any]:
    set_seed(seed)
    device, device_note = _select_device_logged()

    train_tf, eval_tf = build_v3_transforms(mode=aug_mode, image_size=224)

    kaggle_train_df = load_v3_split_df("kaggle_train")
    kaggle_val_df = load_v3_split_df("kaggle_val")
    rad_val_rd_df = load_v3_split_df("rad_val", subset_filter="pavement_only")
    rad_val_oos_df = load_v3_split_df("rad_val", subset_filter="oos_only")

    kaggle_val_loader = DataLoader(V3ClassificationDataset(kaggle_val_df, transform=eval_tf), batch_size=32, shuffle=False)
    rad_val_rd_loader = DataLoader(V3ClassificationDataset(rad_val_rd_df, transform=eval_tf), batch_size=32, shuffle=False)
    rad_val_oos_loader = DataLoader(V3ClassificationDataset(rad_val_oos_df, transform=eval_tf), batch_size=32, shuffle=False)

    if use_mixed_rad:
        rad_train_rd = load_v3_split_df("rad_train", subset_filter="pavement_only")
        rad_train_oos = load_v3_split_df("rad_train", subset_filter="oos_only")
        combined_df = pd.concat([kaggle_train_df, rad_train_rd, rad_train_oos], ignore_index=True)
        n_k = len(kaggle_train_df)
        n_rd = len(rad_train_rd)
        rd_indices = list(range(n_k, n_k + n_rd))
        oos_indices = list(range(n_k + n_rd, len(combined_df)))
        train_ds = V3ClassificationDataset(combined_df, transform=train_tf, crop_rad_bbox_prob=0.45)
        batch_sampler = MixedDomainBatchSampler(
            kaggle_train_df,
            rad_rd_indices=rd_indices,
            rad_oos_indices=oos_indices,
            batch_size=batch_size,
            n_rad_rd_per_batch=8,
            n_rad_oos_per_batch=3,
            seed=seed,
        )
        train_loader = DataLoader(train_ds, batch_sampler=batch_sampler)
    else:
        train_ds = V3ClassificationDataset(kaggle_train_df, transform=train_tf)
        if sampling_mode == "domain_balanced":
            sampler = build_domain_balanced_kaggle_sampler(kaggle_train_df, seed=seed)
        else:
            # V2 reproduction: balanced class inverse-sqrt sampler
            temp_df = kaggle_train_df.assign(class_idx=kaggle_train_df["target_id"])
            sampler = build_weighted_sampler(temp_df, power=0.5)
        train_loader = DataLoader(train_ds, batch_size=batch_size, sampler=sampler)

    model, model_meta = build_v3_model(arch=arch, num_classes=4, pretrained=True, dropout=0.35)
    try:
        model = model.to(device)
    except RuntimeError as exc:
        logger.warning(f"Device transfer to {device} failed ({exc}); falling back explicitly to CPU.")
        device = torch.device("cpu")
        device_note = f"CPU fallback after error: {exc}"
        model = model.to(device)

    # Mild class weight for Kaggle CE so Damaged Road minority class isn't drowned out
    k_weights = compute_class_weights(kaggle_train_df.assign(class_idx=kaggle_train_df["target_id"]), num_classes=4, power=0.5).to(device)
    ce_crit = nn.CrossEntropyLoss(weight=k_weights, label_smoothing=0.04)

    ckpt_dir = resolve_repo_path("models/classification/v3/checkpoints")
    reports_dir = resolve_repo_path("models/classification/v3/reports")
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)
    best_ckpt_path = ckpt_dir / f"{exp_name}_best.pt"

    # Stage 1: Freeze backbone, train head
    for name, p in model.named_parameters():
        p.requires_grad = name.startswith("classifier.")
    optimizer = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=1e-3, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max_epochs)

    best_score = -1.0
    best_epoch = 0
    best_val_k: dict[str, Any] = {}
    best_val_r: dict[str, float] = {}
    no_improve = 0
    history = []

    print(f"\n>>> Starting V3 {exp_name} ({arch}, mixed_rad={use_mixed_rad}, aug={aug_mode}) on {device} <<<")
    for epoch in range(1, max_epochs + 1):
        t0 = time.perf_counter()
        if epoch == stage1_epochs + 1:
            for p in model.parameters():
                p.requires_grad = True
            groups = get_v3_parameter_groups(model, lr_backbone=1.2e-4, lr_head=5e-4)
            optimizer = torch.optim.AdamW(groups, weight_decay=1.5e-4)
            scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max_epochs - stage1_epochs)

        model.train()
        total_loss = 0.0
        n_items = 0

        for imgs, targets in train_loader:
            imgs = imgs.to(device)
            targets = targets.to(device)
            optimizer.zero_grad()

            try:
                logits = model(imgs)
            except RuntimeError as exc:
                if device.type == "mps":
                    logger.warning(f"MPS forward error ({exc}); moving model cleanly to CPU.")
                    device = torch.device("cpu")
                    device_note = f"CPU fallback during training: {exc}"
                    model = model.to(device)
                    imgs, targets = imgs.to(device), targets.to(device)
                    k_weights = k_weights.to(device)
                    ce_crit = nn.CrossEntropyLoss(weight=k_weights, label_smoothing=0.04)
                    logits = model(imgs)
                else:
                    raise

            loss = torch.tensor(0.0, device=device)
            k_mask = targets >= 0
            rd_mask = targets == TARGET_RAD_PAVEMENT_SUPERCLASS
            oos_mask = targets == TARGET_RAD_OUT_OF_SCOPE

            if k_mask.any():
                loss = loss + ce_crit(logits[k_mask], targets[k_mask])

            if rd_mask.any():
                probs_rd = torch.softmax(logits[rd_mask], dim=1)
                # Verified pavement-family marginal loss: RoadDamages in {Damaged Road (1), Pothole (3)}
                p_pavement = (probs_rd[:, 1] + probs_rd[:, 3]).clamp(min=1e-6, max=1.0)
                loss_rd = (-torch.log(p_pavement)).mean()
                # Suppress false Illegal Parking (2) on RAD road-damage frames
                loss_ip_suppress = probs_rd[:, 2].mean()
                loss = loss + 0.85 * loss_rd + 0.25 * loss_ip_suppress

            if oos_mask.any():
                probs_oos = torch.softmax(logits[oos_mask], dim=1)
                log_probs_oos = torch.log_softmax(logits[oos_mask], dim=1)
                # Encourage high uncertainty (avoid overconfident Illegal Parking / Pothole FP on clean traffic/speedbumps)
                kl_uniform = -0.25 * log_probs_oos.sum(dim=1).mean()
                park_fp_pen = F.relu(probs_oos[:, 2] - 0.30).mean()
                pave_fp_pen = F.relu((probs_oos[:, 1] + probs_oos[:, 3]) - 0.45).mean()
                loss = loss + 0.35 * kl_uniform + 0.35 * park_fp_pen + 0.25 * pave_fp_pen

            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=3.0)
            optimizer.step()
            total_loss += float(loss.item()) * imgs.size(0)
            n_items += imgs.size(0)

        scheduler.step()

        k_metrics, _, _ = _eval_kaggle(model, kaggle_val_loader, device)
        r_metrics = _eval_rad_val(model, rad_val_rd_loader, rad_val_oos_loader, device)

        if use_mixed_rad:
            # Joint domain-aware validation score (never touches test splits!)
            sel_score = 0.50 * k_metrics["macro_f1"] + 0.50 * r_metrics["rad_val_pavement_recall"] - 0.20 * r_metrics["rad_val_illegal_parking_fp"]
        else:
            sel_score = k_metrics["macro_f1"]

        dur = round(time.perf_counter() - t0, 2)
        row_hist = {
            "epoch": epoch,
            "stage": 1 if epoch <= stage1_epochs else 2,
            "train_loss": round(total_loss / max(1, n_items), 5),
            "kaggle_val_acc": k_metrics["accuracy"],
            "kaggle_val_macro_f1": k_metrics["macro_f1"],
            "kaggle_val_damaged_recall": k_metrics["damaged_road_recall"],
            "rad_val_pavement_recall": r_metrics["rad_val_pavement_recall"],
            "rad_val_illegal_parking_fp": r_metrics["rad_val_illegal_parking_fp"],
            "rad_val_speedbump_fp": r_metrics["rad_val_speedbump_pavement_fp"],
            "selection_score": round(sel_score, 5),
            "duration_sec": dur,
        }
        history.append(row_hist)
        print(
            f"  Ep {epoch:02d}/{max_epochs} | loss={row_hist['train_loss']:.4f} | "
            f"K_F1={k_metrics['macro_f1']:.4f} (DR_R={k_metrics['damaged_road_recall']:.2f}) | "
            f"RAD_R={r_metrics['rad_val_pavement_recall']:.3f} IP_FP={r_metrics['rad_val_illegal_parking_fp']:.3f} | {dur:.1f}s"
        )

        if sel_score > best_score:
            best_score = sel_score
            best_epoch = epoch
            best_val_k = k_metrics
            best_val_r = r_metrics
            no_improve = 0
            torch.save({
                "experiment_name": exp_name,
                "architecture": arch,
                "model_meta": model_meta,
                "class_names": V3_CLASSES,
                "image_size": 224,
                "epoch": epoch,
                "model_state_dict": model.state_dict(),
                "kaggle_val_metrics": k_metrics,
                "rad_val_metrics": r_metrics,
                "selection_score": round(sel_score, 5),
                "use_mixed_rad": use_mixed_rad,
                "aug_mode": aug_mode,
                "seed": seed,
            }, best_ckpt_path)
        else:
            no_improve += 1
            if epoch > stage1_epochs + 3 and no_improve >= patience:
                print(f"  Early stopping at epoch {epoch} (best={best_epoch})")
                break

    # Load best checkpoint & calibrate temperature ONLY on kaggle_val logits
    ckpt = torch.load(best_ckpt_path, map_location="cpu", weights_only=False)
    model.load_state_dict(ckpt["model_state_dict"])
    model = model.to(device).eval()
    _, val_logits, val_targets = _eval_kaggle(model, kaggle_val_loader, device)
    T, nll_before, nll_after = _fit_temperature(val_logits, val_targets)
    ckpt["temperature"] = T
    ckpt["val_nll_before_calib"] = nll_before
    ckpt["val_nll_after_calib"] = nll_after
    torch.save(ckpt, best_ckpt_path)

    lat = {"cpu": round(_benchmark_inference_ms(model, 224, torch.device("cpu"), runs=40), 2)}
    if torch.backends.mps.is_available():
        lat["mps"] = round(_benchmark_inference_ms(model, 224, torch.device("mps"), runs=40), 2)
    model = model.to(device)
    summary = {
        "experiment_name": exp_name,
        "architecture": arch,
        "aug_mode": aug_mode,
        "sampling_mode": sampling_mode,
        "use_mixed_rad": use_mixed_rad,
        "device_used": str(device),
        "device_note": device_note,
        "best_epoch": best_epoch,
        "epochs_run": len(history),
        "checkpoint_path": str(best_ckpt_path.relative_to(resolve_repo_path("."))),
        "checkpoint_size_mb": get_file_size_mb(best_ckpt_path),
        "total_params": model_meta["total_params"],
        "weights_pretrained": model_meta["weights"],
        "temperature": T,
        "val_nll_before": nll_before,
        "val_nll_after": nll_after,
        "best_kaggle_val": best_val_k,
        "best_rad_val": best_val_r,
        "inference_latency_ms": lat,
        "history": history,
    }
    save_json(summary, reports_dir / f"{exp_name}_history.json")
    return summary


def run_all_v3_experiments() -> dict[str, Any]:
    configs = [
        ("exp_a_v2_repro", "mobilenet_v3_large", "v2_repro", "v2_balanced", False),
        ("exp_b_color_aug", "mobilenet_v3_large", "color_aug", "v2_balanced", False),
        ("exp_c_domain_robust", "mobilenet_v3_large", "domain_robust", "domain_balanced", False),
        ("exp_d_mixed_domain_large", "mobilenet_v3_large", "domain_robust", "mixed_domain", True),
        ("exp_e1_mixed_domain_small", "mobilenet_v3_small", "domain_robust", "mixed_domain", True),
        ("exp_e2_mixed_domain_effnet_b0", "efficientnet_b0", "domain_robust", "mixed_domain", True),
    ]
    results = []
    for exp_name, arch, aug_mode, samp_mode, mixed in configs:
        res = run_single_v3_experiment(
            exp_name=exp_name,
            arch=arch,
            aug_mode=aug_mode,
            sampling_mode=samp_mode,
            use_mixed_rad=mixed,
            seed=42,
            stage1_epochs=4,
            max_epochs=22,
            patience=5,
            batch_size=32,
        )
        results.append({k: v for k, v in res.items() if k != "history"})

    # Select best V3 experiment balancing RAD val pavement recall, Kaggle val macro-F1, and IP FP suppression
    best_exp = max(
        results,
        key=lambda r: 0.50 * r["best_kaggle_val"]["macro_f1"] + 0.50 * r["best_rad_val"]["rad_val_pavement_recall"] - 0.20 * r["best_rad_val"]["rad_val_illegal_parking_fp"],
    )
    comp = {
        "version": "v3.0.0-experimental",
        "selected_experiment": best_exp["experiment_name"],
        "selected_checkpoint": best_exp["checkpoint_path"],
        "experiments": results,
    }
    save_json(comp, resolve_repo_path("models/classification/v3/reports/v3_experiment_comparison.json"))
    print(f"\n=== ALL V3 EXPERIMENTS COMPLETE | SELECTED: {best_exp['experiment_name']} ===")
    return comp


if __name__ == "__main__":
    run_all_v3_experiments()
