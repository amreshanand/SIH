"""Comprehensive V2 Evaluation, Calibration, PR Curves, External RAD Validation & Artifact Export."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import torch
from PIL import Image, ImageOps
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_recall_fscore_support,
    precision_score,
    recall_score,
)
from sklearn.preprocessing import label_binarize
from torch.utils.data import DataLoader

from .dataset import IMAGENET_MEAN, IMAGENET_STD, RoadIssueDataset
from .model import build_model
from .train_v2 import V2_CLASSES, build_v2_transforms
from .utils import get_file_size_mb, load_json, resolve_repo_path, save_json, select_device


def _compute_ece(probs: np.ndarray, y_true: np.ndarray, n_bins: int = 10) -> tuple[float, list[dict[str, float]]]:
    """Compute Expected Calibration Error (ECE) and per-bin stats."""
    confs = probs.max(axis=1)
    preds = probs.argmax(axis=1)
    accs = (preds == y_true).astype(np.float64)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    bins_info = []
    n = len(y_true)
    for lo, hi in zip(edges[:-1], edges[1:]):
        mask = (confs > lo) & (confs <= hi) if lo > 0 else (confs >= lo) & (confs <= hi)
        cnt = int(mask.sum())
        if cnt == 0:
            bins_info.append({"bin_mid": round((lo + hi) / 2, 2), "count": 0, "acc": 0.0, "conf": 0.0})
            continue
        b_acc = float(accs[mask].mean())
        b_conf = float(confs[mask].mean())
        ece += (cnt / max(1, n)) * abs(b_acc - b_conf)
        bins_info.append({"bin_mid": round((lo + hi) / 2, 2), "count": cnt, "acc": round(b_acc, 4), "conf": round(b_conf, 4)})
    return round(float(ece), 5), bins_info


def _predict_logits(model: torch.nn.Module, loader: DataLoader, device: torch.device) -> tuple[np.ndarray, np.ndarray]:
    model.eval()
    logits_all, targets_all = [], []
    with torch.no_grad():
        for imgs, targets in loader:
            logits_all.append(model(imgs.to(device)).detach().cpu().numpy())
            targets_all.extend(targets.tolist())
    return np.concatenate(logits_all, axis=0), np.array(targets_all, dtype=int)


def _softmax_np(logits: np.ndarray, temp: float = 1.0) -> np.ndarray:
    scaled = logits / max(1e-6, temp)
    scaled = scaled - scaled.max(axis=1, keepdims=True)
    exp = np.exp(scaled)
    return exp / exp.sum(axis=1, keepdims=True)


def evaluate_v2_and_export() -> dict[str, Any]:
    reports_dir = resolve_repo_path("models/classification/reports/v2")
    reports_dir.mkdir(parents=True, exist_ok=True)
    artifacts_v2_dir = resolve_repo_path("models/classification/artifacts/v2")
    artifacts_v2_dir.mkdir(parents=True, exist_ok=True)

    comp = load_json(reports_dir / "v2_experiment_comparison.json")
    selected_exp = comp["selected_experiment"]
    ckpt_path = resolve_repo_path(comp["selected_checkpoint"])
    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)

    arch = ckpt["model_meta"]["architecture"]
    class_names: list[str] = ckpt["class_names"]
    num_classes = len(class_names)
    image_size = int(ckpt["image_size"])
    temperature = float(ckpt.get("temperature", 1.0))

    model, model_meta = build_model(arch=arch, num_classes=num_classes, pretrained=False, dropout=0.35)
    model.load_state_dict(ckpt["model_state_dict"])
    device = select_device("auto")
    model = model.to(device).eval()

    splits_dir = resolve_repo_path("models/classification/data/v2/splits")
    val_df = pd.read_csv(splits_dir / "val.csv")
    test_df = pd.read_csv(splits_dir / "test.csv")
    _, eval_tf = build_v2_transforms(image_size)

    val_loader = DataLoader(RoadIssueDataset(val_df, transform=eval_tf), batch_size=32, shuffle=False)
    test_loader = DataLoader(RoadIssueDataset(test_df, transform=eval_tf), batch_size=32, shuffle=False)

    val_logits, val_true = _predict_logits(model, val_loader, device)
    test_logits, test_true = _predict_logits(model, test_loader, device)

    probs_uncal = _softmax_np(test_logits, temp=1.0)
    probs_cal = _softmax_np(test_logits, temp=temperature)
    val_probs_cal = _softmax_np(val_logits, temp=temperature)

    y_pred = probs_cal.argmax(axis=1)
    acc = float(accuracy_score(test_true, y_pred))
    macro_p = float(precision_score(test_true, y_pred, average="macro", zero_division=0))
    macro_r = float(recall_score(test_true, y_pred, average="macro", zero_division=0))
    macro_f1 = float(f1_score(test_true, y_pred, average="macro", zero_division=0))
    weighted_f1 = float(f1_score(test_true, y_pred, average="weighted", zero_division=0))

    p_arr, r_arr, f1_arr, sup_arr = precision_recall_fscore_support(
        test_true, y_pred, labels=list(range(num_classes)), zero_division=0
    )
    cm = confusion_matrix(test_true, y_pred, labels=list(range(num_classes)))

    # Per-class PR curves & Average Precision
    y_bin = label_binarize(test_true, classes=list(range(num_classes)))
    pr_aps: dict[str, float] = {}
    pr_curves: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for i, cname in enumerate(class_names):
        pr_p, pr_r, _ = precision_recall_curve(y_bin[:, i], probs_cal[:, i])
        ap = float(average_precision_score(y_bin[:, i], probs_cal[:, i]))
        pr_aps[cname] = round(ap, 4)
        pr_curves[cname] = (pr_r, pr_p)

    ece_before, bins_before = _compute_ece(probs_uncal, test_true)
    ece_after, bins_after = _compute_ece(probs_cal, test_true)

    # Determine calibrated out-of-scope / human-review threshold purely from VALIDATION set
    val_confs = val_probs_cal.max(axis=1)
    val_sorted = np.sort(val_probs_cal, axis=1)
    val_margins = val_sorted[:, -1] - val_sorted[:, -2]
    val_ok = (val_probs_cal.argmax(axis=1) == val_true)
    # Threshold grid search on VAL only for high-precision gating
    recommended_conf_thresh = 0.65
    recommended_margin_thresh = 0.20
    best_cov_f1 = -1.0
    for c_th in (0.55, 0.60, 0.65, 0.70, 0.75):
        for m_th in (0.15, 0.20, 0.25):
            accepted = (val_confs >= c_th) & (val_margins >= m_th)
            if accepted.sum() == 0:
                continue
            acc_sel = float(val_ok[accepted].mean())
            cov = float(accepted.mean())
            score = 2 * acc_sel * cov / max(1e-6, acc_sel + cov)
            if acc_sel >= 0.96 and score > best_cov_f1:
                best_cov_f1 = score
                recommended_conf_thresh = c_th
                recommended_margin_thresh = m_th

    # Check out-of-scope / confidence stats on test set using VAL-derived thresholds
    test_confs = probs_cal.max(axis=1)
    test_sorted = np.sort(probs_cal, axis=1)
    test_margins = test_sorted[:, -1] - test_sorted[:, -2]
    accepted_mask = (test_confs >= recommended_conf_thresh) & (test_margins >= recommended_margin_thresh)

    # ---- Separate External Untouched Validation (data/rad_dataset valid + test) ----
    manifest = load_json(resolve_repo_path("models/classification/DATASET_V2_MANIFEST.json"))
    ext_records = manifest.get("external_rad_samples", [])
    ext_df = pd.DataFrame(ext_records)
    ext_eval: dict[str, Any] = {"total_frames": len(ext_df)}
    if len(ext_df) > 0:
        ext_df["class_idx"] = 0
        ext_df["processed_path"] = ext_df["image_path"]
        ext_df["raw_path"] = ext_df["image_path"]
        ext_loader = DataLoader(RoadIssueDataset(ext_df, transform=eval_tf), batch_size=32, shuffle=False)
        ext_logits, _ = _predict_logits(model, ext_loader, device)
        ext_probs = _softmax_np(ext_logits, temp=temperature)
        ext_preds = ext_probs.argmax(axis=1)
        ext_confs = ext_probs.max(axis=1)
        ext_sorted = np.sort(ext_probs, axis=1)
        ext_margins = ext_sorted[:, -1] - ext_sorted[:, -2]
        ext_df["pred_class"] = [class_names[i] for i in ext_preds]
        ext_df["confidence"] = ext_confs
        ext_df["margin"] = ext_margins
        ext_df["in_scope"] = (ext_confs >= recommended_conf_thresh) & (ext_margins >= recommended_margin_thresh)

        # Evaluate ONLY genuinely compatible groups:
        # 1) RoadDamages-only (no SpeedBump): compatible iff predicted Pothole Issues or Damaged Road Issues
        rd_only = ext_df[ext_df["has_road_damages"] & (~ext_df["has_speed_bump"])]
        sb_only = ext_df[ext_df["has_speed_bump"] & (~ext_df["has_road_damages"])]
        both = ext_df[ext_df["has_road_damages"] & ext_df["has_speed_bump"]]

        rd_pred_counts = rd_only["pred_class"].value_counts().to_dict()
        rd_pavement_hits = int(rd_only["pred_class"].isin(["Pothole Issues", "Damaged Road Issues"]).sum())
        rd_in_scope = rd_only[rd_only["in_scope"]]
        rd_in_scope_hits = int(rd_in_scope["pred_class"].isin(["Pothole Issues", "Damaged Road Issues"]).sum())

        sb_pred_counts = sb_only["pred_class"].value_counts().to_dict()
        sb_in_scope_pavement_fp = int(
            sb_only[sb_only["in_scope"]]["pred_class"].isin(["Pothole Issues", "Damaged Road Issues"]).sum()
        )
        sb_raw_pavement_fp = int(sb_only["pred_class"].isin(["Pothole Issues", "Damaged Road Issues"]).sum())

        ext_eval = {
            "source": "data/rad_dataset (valid + test splits — zero-shot Indian color dashcam frames)",
            "total_frames": int(len(ext_df)),
            "road_damages_only_frames": int(len(rd_only)),
            "road_damages_compatible_pavement_recall_raw": round(rd_pavement_hits / max(1, len(rd_only)), 4),
            "road_damages_pred_distribution": rd_pred_counts,
            "road_damages_in_scope_count": int(len(rd_in_scope)),
            "road_damages_in_scope_pavement_precision": round(rd_in_scope_hits / max(1, len(rd_in_scope)), 4) if len(rd_in_scope) else 0.0,
            "speed_bump_only_frames": int(len(sb_only)),
            "speed_bump_pred_distribution": sb_pred_counts,
            "speed_bump_raw_pavement_fp_rate": round(sb_raw_pavement_fp / max(1, len(sb_only)), 4),
            "speed_bump_gated_pavement_fp_rate": round(sb_in_scope_pavement_fp / max(1, len(sb_only)), 4),
            "both_road_damage_and_speed_bump_frames": int(len(both)),
            "mean_confidence_rad": round(float(ext_confs.mean()), 4),
            "out_of_scope_rejected_pct": round(float((~ext_df["in_scope"]).mean() * 100), 2),
        }
        ext_df.to_csv(reports_dir / "external_rad_predictions.csv", index=False)

    # ---- Visualizations ----
    plt.style.use("seaborn-v0_8-whitegrid")
    short = [c.replace(" Issues", "") for c in class_names]

    # 1. Training curves (both Large and Small)
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    for exp_item, col in zip(comp["experiments"], ("#2563eb", "#16a34a")):
        h_data = load_json(reports_dir / f"{exp_item['experiment_name']}_history.json")
        h = h_data["history"]
        ep = [r["epoch"] for r in h]
        axes[0].plot(ep, [r["train_loss"] for r in h], ls="--", color=col, alpha=0.6, label=f"{exp_item['architecture']} (train)")
        axes[0].plot(ep, [r["val_loss"] for r in h], lw=2.2, color=col, label=f"{exp_item['architecture']} (val)")
        axes[1].plot(ep, [r["val_macro_f1"] * 100 for r in h], lw=2.2, color=col, label=f"{exp_item['architecture']} (val Macro-F1)")
        axes[1].plot(ep, [r["val_acc"] * 100 for r in h], ls=":", color=col, label=f"{exp_item['architecture']} (val Acc)")
    axes[0].axvline(4.5, color="#64748b", ls=":", label="Stage 1 -> Stage 2 Unfreeze")
    axes[1].axvline(4.5, color="#64748b", ls=":", label="Stage 1 -> Stage 2 Unfreeze")
    axes[0].set_title("V2 Two-Stage Training vs. Validation Loss")
    axes[0].set_xlabel("Epoch")
    axes[0].set_ylabel("Loss")
    axes[0].legend(fontsize=8)
    axes[1].set_title("V2 Validation Accuracy & Macro-F1")
    axes[1].set_xlabel("Epoch")
    axes[1].set_ylabel("Score (%)")
    axes[1].legend(fontsize=8)
    plt.tight_layout()
    fig.savefig(reports_dir / "v2_training_curves.png", dpi=160)
    plt.close(fig)

    # 2. Confusion matrix
    cm_norm = cm.astype(np.float64) / np.maximum(cm.sum(axis=1, keepdims=True), 1)
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    sns.heatmap(cm, annot=True, fmt="d", cmap="Blues", xticklabels=short, yticklabels=short, ax=axes[0])
    axes[0].set_title(f"V2 Held-Out Test Confusion Matrix (n={len(test_true)})")
    axes[0].set_xlabel("Predicted")
    axes[0].set_ylabel("True")
    sns.heatmap(cm_norm * 100, annot=True, fmt=".1f", cmap="YlGnBu", xticklabels=short, yticklabels=short, ax=axes[1])
    axes[1].set_title("V2 Held-Out Test Confusion Matrix (Recall %)")
    axes[1].set_xlabel("Predicted")
    axes[1].set_ylabel("True")
    plt.tight_layout()
    fig.savefig(reports_dir / "v2_confusion_matrix.png", dpi=160)
    plt.close(fig)

    # 3. PR curves
    fig, ax = plt.subplots(figsize=(8.5, 6))
    for cname, col in zip(class_names, ("#2563eb", "#f59e0b", "#16a34a", "#dc2626")):
        pr_r, pr_p = pr_curves[cname]
        ax.plot(pr_r, pr_p, lw=2.2, color=col, label=f"{cname.replace(' Issues','')} (AP={pr_aps[cname]:.3f})")
    ax.set_xlabel("Recall")
    ax.set_ylabel("Precision")
    ax.set_title("V2 Precision-Recall Curves on Frozen Held-Out Test Set")
    ax.set_xlim(0, 1.02)
    ax.set_ylim(0, 1.05)
    ax.legend(loc="lower left")
    plt.tight_layout()
    fig.savefig(reports_dir / "v2_pr_curves.png", dpi=160)
    plt.close(fig)

    # 4. Calibration reliability diagram
    fig, ax = plt.subplots(figsize=(7.5, 6))
    mids_b = [b["bin_mid"] for b in bins_before if b["count"] > 0]
    accs_b = [b["acc"] for b in bins_before if b["count"] > 0]
    mids_a = [b["bin_mid"] for b in bins_after if b["count"] > 0]
    accs_a = [b["acc"] for b in bins_after if b["count"] > 0]
    ax.plot([0, 1], [0, 1], "k--", label="Perfect Calibration")
    ax.plot(mids_b, accs_b, "o-", color="#f59e0b", lw=2, label=f"Uncalibrated (T=1.0, ECE={ece_before:.4f})")
    ax.plot(mids_a, accs_a, "s-", color="#2563eb", lw=2.2, label=f"Temp-Scaled (T={temperature:.2f}, ECE={ece_after:.4f})")
    ax.set_xlabel("Predicted Confidence")
    ax.set_ylabel("Empirical Accuracy")
    ax.set_title("V2 Confidence Calibration Reliability Diagram (Test Set)")
    ax.legend()
    plt.tight_layout()
    fig.savefig(reports_dir / "v2_calibration_reliability.png", dpi=160)
    plt.close(fig)

    # 5. Per-class performance bar chart
    x = np.arange(num_classes)
    w = 0.25
    fig, ax = plt.subplots(figsize=(10, 5))
    b1 = ax.bar(x - w, p_arr * 100, width=w, label="Precision", color="#2563eb")
    b2 = ax.bar(x, r_arr * 100, width=w, label="Recall", color="#16a34a")
    b3 = ax.bar(x + w, f1_arr * 100, width=w, label="F1-Score", color="#f59e0b")
    for bars in (b1, b2, b3):
        ax.bar_label(bars, fmt="%.1f", padding=2, fontsize=8.5)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{s}\n(n={int(sup)})" for s, sup in zip(short, sup_arr)])
    ax.set_ylim(0, 114)
    ax.set_ylabel("Score (%)")
    ax.set_title("V2 Held-Out Test Per-Class Performance (4 Clean Classes)")
    ax.legend()
    plt.tight_layout()
    fig.savefig(reports_dir / "v2_per_class_performance.png", dpi=160)
    plt.close(fig)

    # 6. Error & Correct Galleries on V2 Test Set
    test_eval_df = test_df.copy()
    test_eval_df["true_label"] = [class_names[i] for i in test_true]
    test_eval_df["pred_label"] = [class_names[i] for i in y_pred]
    test_eval_df["confidence"] = test_confs
    test_eval_df["margin"] = test_margins
    test_eval_df["correct"] = (test_true == y_pred)
    test_eval_df.to_csv(reports_dir / "v2_test_predictions.csv", index=False)

    err_df = test_eval_df[~test_eval_df["correct"]].copy()
    if len(err_df) > 0:
        cols = min(4, len(err_df))
        rows_cnt = max(1, (min(12, len(err_df)) + cols - 1) // cols)
        fig, axes = plt.subplots(rows_cnt, cols, figsize=(4.2 * cols, 4.3 * rows_cnt))
        ax_f = np.array(axes).reshape(-1)
        for ax in ax_f:
            ax.axis("off")
        for idx, (_, r) in enumerate(err_df.head(12).iterrows()):
            ax = ax_f[idx]
            with Image.open(resolve_repo_path(str(r["processed_path"]))) as im:
                ax.imshow(ImageOps.exif_transpose(im).convert("RGB"))
            ax.set_title(
                f"True: {r['true_label'].replace(' Issues','')}\nPred: {r['pred_label'].replace(' Issues','')} ({r['confidence']*100:.1f}%)\n{r['leakage_group']} | margin={r['margin']*100:.1f}%",
                fontsize=8.5,
                color="#b91c1c",
                fontweight="bold",
            )
        fig.suptitle(f"V2 Held-Out Test Misclassifications (Total Errors: {len(err_df)} / {len(test_eval_df)})", fontsize=13, fontweight="bold")
        plt.tight_layout(rect=[0, 0, 1, 0.95], h_pad=1.6)
        fig.savefig(reports_dir / "v2_error_gallery.png", dpi=150)
        plt.close(fig)

    # 7. External RAD validation chart
    if len(ext_df) > 0:
        fig, axes = plt.subplots(1, 2, figsize=(13, 5))
        rd_counts = [ext_eval["road_damages_pred_distribution"].get(c, 0) for c in class_names]
        sb_counts = [ext_eval["speed_bump_pred_distribution"].get(c, 0) for c in class_names]
        axes[0].bar(short, rd_counts, color=["#64748b", "#16a34a", "#64748b", "#2563eb"])
        axes[0].set_title(f"External RAD Color Dashcam: RoadDamages (n={ext_eval['road_damages_only_frames']})")
        axes[0].set_ylabel("Frame Count")
        axes[0].tick_params(axis="x", rotation=15)

        axes[1].bar(short, sb_counts, color="#f59e0b")
        axes[1].set_title(f"External RAD Color Dashcam: SpeedBump-Only (n={ext_eval['speed_bump_only_frames']})")
        axes[1].set_ylabel("Frame Count")
        axes[1].tick_params(axis="x", rotation=15)
        plt.tight_layout()
        fig.savefig(reports_dir / "v2_external_rad_validation.png", dpi=160)
        plt.close(fig)

    per_class = {
        class_names[i]: {
            "precision": round(float(p_arr[i]), 4),
            "recall": round(float(r_arr[i]), 4),
            "f1_score": round(float(f1_arr[i]), 4),
            "average_precision": pr_aps[class_names[i]],
            "support": int(sup_arr[i]),
            "tp": int(cm[i, i]),
            "fp": int(cm[:, i].sum() - cm[i, i]),
            "fn": int(cm[i, :].sum() - cm[i, i]),
        }
        for i in range(num_classes)
    }

    selected_hist = load_json(reports_dir / f"{selected_exp}_history.json")
    eval_payload = {
        "model_version": "v2.0.0",
        "taxonomy": "4-class clean baseline (Broken Road Sign, Damaged Road, Illegal Parking, Pothole)",
        "selected_experiment": selected_exp,
        "architecture": arch,
        "best_epoch": int(ckpt["epoch"]),
        "test_samples": int(len(test_true)),
        "test_metrics": {
            "top1_accuracy": round(acc, 5),
            "macro_precision": round(macro_p, 5),
            "macro_recall": round(macro_r, 5),
            "macro_f1": round(macro_f1, 5),
            "weighted_f1": round(weighted_f1, 5),
        },
        "calibration": {
            "temperature": temperature,
            "val_nll_before": ckpt.get("val_nll_before_calib"),
            "val_nll_after": ckpt.get("val_nll_after_calib"),
            "test_ece_before": ece_before,
            "test_ece_after": ece_after,
            "recommended_conf_threshold": recommended_conf_thresh,
            "recommended_margin_threshold": recommended_margin_thresh,
            "test_in_scope_coverage": round(float(accepted_mask.mean()), 4),
            "test_in_scope_accuracy": round(float((y_pred[accepted_mask] == test_true[accepted_mask]).mean()), 4) if accepted_mask.any() else 0.0,
        },
        "per_class_metrics": per_class,
        "confusion_matrix": cm.tolist(),
        "classification_report_text": classification_report(test_true, y_pred, target_names=class_names, digits=4, zero_division=0),
        "model_footprint": {
            "total_params": model_meta["total_params"],
            "checkpoint_size_mb": selected_hist["checkpoint_size_mb"],
            "inference_latency_ms": selected_hist["inference_latency_ms"],
        },
        "external_rad_validation": ext_eval,
        "v1_vs_v2_comparison_note": (
            "V1 evaluated 929 images across 5 classes (including Mixed Issues and speed-bump-contaminated Damaged Road). "
            "V2 evaluates 199 canonical source groups across 4 clean classes. Overall accuracy numbers are NOT directly "
            "equivalent because the label space and duplicate inflation differ."
        ),
    }

    # Save MODEL_V2_EVALUATION.json in classification root, reports/v2/, and artifacts/v2/
    save_json(eval_payload, resolve_repo_path("models/classification/MODEL_V2_EVALUATION.json"))
    save_json(eval_payload, reports_dir / "MODEL_V2_EVALUATION.json")
    save_json(eval_payload, artifacts_v2_dir / "MODEL_V2_EVALUATION.json")

    # Export V2 production artifacts
    prod_v2_ckpt = artifacts_v2_dir / "road_issue_classifier_v2.pt"
    weights_v2_only = artifacts_v2_dir / "model_weights_state_dict_v2.pt"
    torch.save(
        {
            "model_version": "v2.0.0",
            "experiment_name": selected_exp,
            "architecture": arch,
            "weights_pretrained": ckpt["model_meta"]["weights"],
            "model_state_dict": ckpt["model_state_dict"],
            "class_names": class_names,
            "class_to_idx": ckpt["class_to_idx"],
            "idx_to_class": ckpt["idx_to_class"],
            "image_size": image_size,
            "imagenet_mean": IMAGENET_MEAN,
            "imagenet_std": IMAGENET_STD,
            "temperature": temperature,
            "recommended_conf_threshold": recommended_conf_thresh,
            "recommended_margin_threshold": recommended_margin_thresh,
            "best_epoch": int(ckpt["epoch"]),
            "val_metrics": ckpt.get("val_metrics", {}),
            "test_metrics": eval_payload["test_metrics"],
            "seed": ckpt.get("seed", 42),
        },
        prod_v2_ckpt,
    )
    torch.save(ckpt["model_state_dict"], weights_v2_only)
    save_json(
        {"model_version": "v2.0.0", "classes": class_names, "class_to_idx": ckpt["class_to_idx"], "idx_to_class": ckpt["idx_to_class"]},
        artifacts_v2_dir / "class_mapping_v2.json",
    )
    save_json(
        {
            "model_version": "v2.0.0",
            "architecture": arch,
            "num_classes": num_classes,
            "image_size": image_size,
            "temperature": temperature,
            "recommended_conf_threshold": recommended_conf_thresh,
            "recommended_margin_threshold": recommended_margin_thresh,
            "total_params": model_meta["total_params"],
            "checkpoint_size_mb": get_file_size_mb(prod_v2_ckpt),
            "weights_only_size_mb": get_file_size_mb(weights_v2_only),
        },
        artifacts_v2_dir / "model_config_v2.json",
    )

    print("\n" + "=" * 72)
    print(" V2 HELD-OUT TEST + EXTERNAL VALIDATION COMPLETE")
    print("=" * 72)
    print(f"  Selected Model : {selected_exp} ({arch}, epoch {ckpt['epoch']}, T={temperature:.3f})")
    print(f"  Test Accuracy  : {acc*100:.2f}% | Macro-F1: {macro_f1:.4f} | Weighted-F1: {weighted_f1:.4f}")
    print(f"  ECE            : {ece_before:.4f} -> {ece_after:.4f} | Gated Coverage: {accepted_mask.mean()*100:.1f}% (Acc={eval_payload['calibration']['test_in_scope_accuracy']*100:.2f}%)")
    print(f"  External RAD   : {ext_eval}")
    print("\n" + eval_payload["classification_report_text"])
    return eval_payload


if __name__ == "__main__":
    evaluate_v2_and_export()
