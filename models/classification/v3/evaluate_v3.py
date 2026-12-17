"""Comprehensive Domain-Separated V3 Evaluation & Error Analysis Pipeline."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import torch
from PIL import Image, ImageEnhance, ImageOps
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
from torch.utils.data import DataLoader, Dataset
from torchvision import transforms

from models.classification.src.dataset import IMAGENET_MEAN, IMAGENET_STD
from models.classification.src.evaluate_v2 import _compute_ece, _softmax_np
from models.classification.src.model import build_model as build_v2_model
from models.classification.src.train import _benchmark_inference_ms
from models.classification.src.utils import load_json, resolve_repo_path, save_json, select_device
from models.classification.v3.augmentations_v3 import build_v3_transforms
from models.classification.v3.dataset_v3 import V3_CLASSES, V3ClassificationDataset, load_v3_split_df
from models.classification.v3.models_v3 import build_v3_model


def _compute_brier(probs: np.ndarray, y_true: np.ndarray, num_classes: int = 4) -> float:
    oh = np.eye(num_classes)[y_true]
    return round(float(np.mean(np.sum((probs - oh) ** 2, axis=1))), 5)


class LowLightStressDataset(Dataset):
    """Wrap image paths with deterministic synthetic dusk/night darkening (gamma=1.8, bright=0.45)."""

    def __init__(self, df: pd.DataFrame, transform: transforms.Compose) -> None:
        self.paths = [resolve_repo_path(str(p)) for p in df["image_path"]]
        self.targets = [int(t) for t in df["target_id"]]
        self.transform = transform

    def __len__(self) -> int:
        return len(self.paths)

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, int]:
        with Image.open(self.paths[idx]) as im:
            rgb = ImageOps.exif_transpose(im).convert("RGB")
            dark = ImageEnhance.Brightness(rgb).enhance(0.45)
        return self.transform(dark), self.targets[idx]


def _predict_logits(model: torch.nn.Module, loader: DataLoader, device: torch.device) -> tuple[np.ndarray, np.ndarray]:
    model.eval()
    logits_all, targets_all = [], []
    with torch.no_grad():
        for imgs, targets in loader:
            logits_all.append(model(imgs.to(device)).detach().cpu().numpy())
            targets_all.extend(targets.tolist())
    return np.concatenate(logits_all, axis=0), np.array(targets_all, dtype=int)


def _kaggle_metrics(probs: np.ndarray, y_true: np.ndarray, conf_th: float, margin_th: float) -> dict[str, Any]:
    preds = probs.argmax(axis=1)
    confs = probs.max(axis=1)
    s = np.sort(probs, axis=1)
    margins = s[:, -1] - s[:, -2]
    oos_mask = (confs < conf_th) | (margins < margin_th)
    in_mask = ~oos_mask
    p_arr, r_arr, f1_arr, sup_arr = precision_recall_fscore_support(y_true, preds, labels=[0, 1, 2, 3], zero_division=0)
    ece, bins = _compute_ece(probs, y_true, n_bins=10)
    return {
        "n": int(len(y_true)),
        "accuracy": round(float(accuracy_score(y_true, preds)), 4),
        "macro_f1": round(float(f1_score(y_true, preds, average="macro", zero_division=0)), 4),
        "weighted_f1": round(float(f1_score(y_true, preds, average="weighted", zero_division=0)), 4),
        "macro_precision": round(float(precision_score(y_true, preds, average="macro", zero_division=0)), 4),
        "macro_recall": round(float(recall_score(y_true, preds, average="macro", zero_division=0)), 4),
        "ece": ece,
        "brier_score": _compute_brier(probs, y_true, num_classes=4),
        "in_scope_coverage": round(float(in_mask.mean()), 4),
        "in_scope_accuracy": round(float((preds[in_mask] == y_true[in_mask]).mean()), 4) if in_mask.any() else 0.0,
        "damaged_road_recall": round(float(r_arr[1]), 4),
        "per_class": {
            V3_CLASSES[i]: {
                "precision": round(float(p_arr[i]), 4),
                "recall": round(float(r_arr[i]), 4),
                "f1": round(float(f1_arr[i]), 4),
                "support": int(sup_arr[i]),
            }
            for i in range(4)
        },
        "confusion_matrix": confusion_matrix(y_true, preds, labels=[0, 1, 2, 3]).tolist(),
        "ece_bins": bins,
    }


def _rad_metrics(
    probs_rd: np.ndarray,
    probs_oos: np.ndarray,
    conf_th: float,
    margin_th: float,
    labels_oos: list[str] | None = None,
) -> dict[str, Any]:
    preds_rd = probs_rd.argmax(axis=1)
    confs_rd = probs_rd.max(axis=1)
    s_rd = np.sort(probs_rd, axis=1)
    margins_rd = s_rd[:, -1] - s_rd[:, -2]
    in_rd = (confs_rd >= conf_th) & (margins_rd >= margin_th)

    pavement_mask = np.isin(preds_rd, [1, 3])
    ip_mask = (preds_rd == 2)
    sign_mask = (preds_rd == 0)

    res: dict[str, Any] = {
        "n_roaddamages": int(len(preds_rd)),
        "roaddamages_pavement_recall_raw": round(float(pavement_mask.mean()), 4) if len(preds_rd) else 0.0,
        "roaddamages_pavement_recall_in_scope": round(float((pavement_mask & in_rd).sum() / max(1, len(preds_rd))), 4),
        "roaddamages_as_damaged_road_pct": round(float((preds_rd == 1).mean()), 4) if len(preds_rd) else 0.0,
        "roaddamages_as_pothole_pct": round(float((preds_rd == 3).mean()), 4) if len(preds_rd) else 0.0,
        "roaddamages_false_illegal_parking_rate": round(float(ip_mask.mean()), 4) if len(preds_rd) else 0.0,
        "roaddamages_false_broken_sign_rate": round(float(sign_mask.mean()), 4) if len(preds_rd) else 0.0,
        "roaddamages_oos_rejected_rate": round(float((~in_rd).mean()), 4) if len(preds_rd) else 0.0,
        "roaddamages_mean_confidence": round(float(confs_rd.mean()), 4) if len(preds_rd) else 0.0,
    }

    if len(probs_oos) > 0:
        preds_oos = probs_oos.argmax(axis=1)
        confs_oos = probs_oos.max(axis=1)
        s_oos = np.sort(probs_oos, axis=1)
        margins_oos = s_oos[:, -1] - s_oos[:, -2]
        in_oos = (confs_oos >= conf_th) & (margins_oos >= margin_th)
        res.update({
            "n_distractors": int(len(preds_oos)),
            "distractor_oos_rejected_rate": round(float((~in_oos).mean()), 4),
            "distractor_gated_illegal_parking_fp_rate": round(float(((preds_oos == 2) & in_oos).mean()), 4),
            "distractor_gated_pavement_fp_rate": round(float((np.isin(preds_oos, [1, 3]) & in_oos).mean()), 4),
        })
        if labels_oos is not None:
            sb_idx = [i for i, l in enumerate(labels_oos) if l == "OUT_OF_SCOPE_SPEED_BUMP"]
            if sb_idx:
                res["speedbump_n"] = len(sb_idx)
                res["speedbump_raw_pavement_fp"] = round(float(np.isin(preds_oos[sb_idx], [1, 3]).mean()), 4)
                res["speedbump_gated_pavement_fp"] = round(float((np.isin(preds_oos[sb_idx], [1, 3]) & in_oos[sb_idx]).mean()), 4)
    return res


def _tune_val_thresholds(val_probs: np.ndarray, val_true: np.ndarray) -> tuple[float, float]:
    val_preds = val_probs.argmax(axis=1)
    val_confs = val_probs.max(axis=1)
    s = np.sort(val_probs, axis=1)
    val_margins = s[:, -1] - s[:, -2]
    val_ok = (val_preds == val_true)
    best_c, best_m, best_score = 0.55, 0.15, -1.0
    for c_th in (0.45, 0.50, 0.55, 0.60, 0.65):
        for m_th in (0.10, 0.15, 0.20):
            acc_mask = (val_confs >= c_th) & (val_margins >= m_th)
            if not acc_mask.any():
                continue
            acc_sel = float(val_ok[acc_mask].mean())
            cov = float(acc_mask.mean())
            score = 2 * acc_sel * cov / max(1e-6, acc_sel + cov)
            if acc_sel >= 0.95 and score > best_score:
                best_score = score
                best_c, best_m = c_th, m_th
    return best_c, best_m


def _load_any_model(ckpt_path: Path, is_v2: bool, device: torch.device) -> tuple[torch.nn.Module, dict[str, Any]]:
    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    arch = ckpt.get("architecture") or ckpt["model_meta"]["architecture"]
    if is_v2:
        model, meta = build_v2_model(arch=arch, num_classes=4, pretrained=False, dropout=0.35)
    else:
        model, meta = build_v3_model(arch=arch, num_classes=4, pretrained=False, dropout=0.35)
    model.load_state_dict(ckpt["model_state_dict"])
    model = model.to(device).eval()
    return model, ckpt


def evaluate_all_v3_and_export() -> dict[str, Any]:
    reports_dir = resolve_repo_path("models/classification/v3/reports")
    artifacts_dir = resolve_repo_path("models/classification/v3/artifacts")
    reports_dir.mkdir(parents=True, exist_ok=True)
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    comp = load_json(reports_dir / "v3_experiment_comparison.json")
    device = select_device("auto")
    _, eval_tf = build_v3_transforms(mode="domain_robust", image_size=224)

    # Load splits
    k_val_df = load_v3_split_df("kaggle_val")
    k_test_df = load_v3_split_df("kaggle_test")
    rad_val_rd_df = load_v3_split_df("rad_val", subset_filter="pavement_only")
    rad_val_oos_df = load_v3_split_df("rad_val", subset_filter="oos_only")
    rad_fin_rd_df = load_v3_split_df("rad_final_test", subset_filter="pavement_only")
    rad_fin_oos_df = load_v3_split_df("rad_final_test", subset_filter="oos_only")

    # Identical V2 comparison legacy 174 frames
    v2_manifest = load_json(resolve_repo_path("models/classification/DATASET_V2_MANIFEST.json"))
    v2_ext_df = pd.DataFrame(v2_manifest.get("external_rad_samples", []))
    v2_ext_rd = v2_ext_df[v2_ext_df["has_road_damages"] & (~v2_ext_df["has_speed_bump"])].copy()
    v2_ext_rd["target_id"] = -1
    v2_ext_rd["domain"] = "rad_indian_dashcam_rgb"
    v2_ext_sb = v2_ext_df[v2_ext_df["has_speed_bump"] & (~v2_ext_df["has_road_damages"])].copy()
    v2_ext_sb["target_id"] = -2
    v2_ext_sb["domain"] = "rad_indian_dashcam_rgb"

    loaders = {
        "k_val": DataLoader(V3ClassificationDataset(k_val_df, transform=eval_tf), batch_size=32, shuffle=False),
        "k_test": DataLoader(V3ClassificationDataset(k_test_df, transform=eval_tf), batch_size=32, shuffle=False),
        "rad_val_rd": DataLoader(V3ClassificationDataset(rad_val_rd_df, transform=eval_tf), batch_size=32, shuffle=False),
        "rad_val_oos": DataLoader(V3ClassificationDataset(rad_val_oos_df, transform=eval_tf), batch_size=32, shuffle=False),
        "rad_fin_rd": DataLoader(V3ClassificationDataset(rad_fin_rd_df, transform=eval_tf), batch_size=32, shuffle=False),
        "rad_fin_oos": DataLoader(V3ClassificationDataset(rad_fin_oos_df, transform=eval_tf), batch_size=32, shuffle=False),
        "v2_leg_rd": DataLoader(V3ClassificationDataset(v2_ext_rd, transform=eval_tf), batch_size=32, shuffle=False),
        "v2_leg_sb": DataLoader(V3ClassificationDataset(v2_ext_sb, transform=eval_tf), batch_size=32, shuffle=False),
        "stress_k_low": DataLoader(LowLightStressDataset(k_test_df, transform=eval_tf), batch_size=32, shuffle=False),
        "stress_rad_low": DataLoader(LowLightStressDataset(rad_fin_rd_df, transform=eval_tf), batch_size=32, shuffle=False),
    }

    candidates = [
        {
            "name": "v2_frozen_baseline",
            "ckpt_path": "models/classification/artifacts/v2/road_issue_classifier_v2.pt",
            "is_v2": True,
        }
    ] + [
        {"name": e["experiment_name"], "ckpt_path": e["checkpoint_path"], "is_v2": False}
        for e in comp["experiments"]
    ]

    all_results: dict[str, Any] = {}
    selected_name = comp["selected_experiment"]
    selected_artifacts: dict[str, Any] = {}

    k_test_is_gray = k_test_df["is_grayscale"].to_numpy(dtype=bool)
    k_test_lighting = k_test_df["lighting_bucket"].tolist()

    for cand in candidates:
        name = cand["name"]
        model, ckpt = _load_any_model(resolve_repo_path(cand["ckpt_path"]), cand["is_v2"], device)
        T = float(ckpt.get("temperature", 1.0))

        kv_logits, kv_true = _predict_logits(model, loaders["k_val"], device)
        kv_probs = _softmax_np(kv_logits, T)
        conf_th, margin_th = (
            float(ckpt.get("recommended_conf_threshold", 0.55)),
            float(ckpt.get("recommended_margin_threshold", 0.15)),
        ) if cand["is_v2"] else _tune_val_thresholds(kv_probs, kv_true)

        kt_logits, kt_true = _predict_logits(model, loaders["k_test"], device)
        kt_probs = _softmax_np(kt_logits, T)

        rv_rd_p = _softmax_np(_predict_logits(model, loaders["rad_val_rd"], device)[0], T)
        rv_oos_p = _softmax_np(_predict_logits(model, loaders["rad_val_oos"], device)[0], T)
        rf_rd_p = _softmax_np(_predict_logits(model, loaders["rad_fin_rd"], device)[0], T)
        rf_oos_p = _softmax_np(_predict_logits(model, loaders["rad_fin_oos"], device)[0], T)
        vl_rd_p = _softmax_np(_predict_logits(model, loaders["v2_leg_rd"], device)[0], T)
        vl_sb_p = _softmax_np(_predict_logits(model, loaders["v2_leg_sb"], device)[0], T)

        sk_p = _softmax_np(_predict_logits(model, loaders["stress_k_low"], device)[0], T)
        sr_p = _softmax_np(_predict_logits(model, loaders["stress_rad_low"], device)[0], T)

        # Sub-domain breakdowns on Kaggle test (never merged into 1 headline)
        rgb_idx = np.where(~k_test_is_gray)[0]
        gray_idx = np.where(k_test_is_gray)[0]
        day_idx = np.where(np.array(k_test_lighting) == "daylight")[0]
        low_idx = np.where(np.array(k_test_lighting) == "low_light")[0]

        lat = {"cpu": round(_benchmark_inference_ms(model, 224, torch.device("cpu"), runs=40), 2)}
        if torch.backends.mps.is_available():
            lat["mps"] = round(_benchmark_inference_ms(model, 224, torch.device("mps"), runs=40), 2)
        model = model.to(device)
        size_mb = round(resolve_repo_path(cand["ckpt_path"]).stat().st_size / (1024 * 1024), 2)

        entry = {
            "architecture": ckpt.get("architecture") or ckpt["model_meta"]["architecture"],
            "temperature": T,
            "conf_threshold": conf_th,
            "margin_threshold": margin_th,
            "checkpoint_size_mb": size_mb,
            "latency_ms": lat,
            "kaggle_test_overall": _kaggle_metrics(kt_probs, kt_true, conf_th, margin_th),
            "kaggle_test_rgb": _kaggle_metrics(kt_probs[rgb_idx], kt_true[rgb_idx], conf_th, margin_th),
            "kaggle_test_grayscale": _kaggle_metrics(kt_probs[gray_idx], kt_true[gray_idx], conf_th, margin_th),
            "kaggle_test_daylight": _kaggle_metrics(kt_probs[day_idx], kt_true[day_idx], conf_th, margin_th),
            "kaggle_test_low_light_real": _kaggle_metrics(kt_probs[low_idx], kt_true[low_idx], conf_th, margin_th) if len(low_idx) else None,
            "rad_val": _rad_metrics(rv_rd_p, rv_oos_p, conf_th, margin_th, rad_val_oos_df["label"].tolist()),
            "rad_final_test_independent": _rad_metrics(rf_rd_p, rf_oos_p, conf_th, margin_th, rad_fin_oos_df["label"].tolist()),
            "rad_v2_legacy_174_identical": _rad_metrics(vl_rd_p, vl_sb_p, conf_th, margin_th, ["OUT_OF_SCOPE_SPEED_BUMP"] * len(vl_sb_p)),
            "synthetic_low_light_stress": {
                "kaggle_test_darkened_acc": round(float((sk_p.argmax(1) == kt_true).mean()), 4),
                "kaggle_test_darkened_macro_f1": round(float(f1_score(kt_true, sk_p.argmax(1), average="macro", zero_division=0)), 4),
                "rad_final_darkened_pavement_recall": round(float(np.isin(sr_p.argmax(1), [1, 3]).mean()), 4),
                "rad_final_darkened_ip_fp": round(float((sr_p.argmax(1) == 2).mean()), 4),
            },
        }
        all_results[name] = entry

        if name == selected_name:
            selected_artifacts = {
                "model": model,
                "ckpt": ckpt,
                "conf_th": conf_th,
                "margin_th": margin_th,
                "kt_probs": kt_probs,
                "kt_true": kt_true,
                "kt_logits": kt_logits,
                "rf_rd_p": rf_rd_p,
                "rf_oos_p": rf_oos_p,
            }

    # Generate comparison & diagnostic plots for selected V3 vs V2 & experiments
    plt.style.use("seaborn-v0_8-whitegrid")
    exp_keys = list(all_results.keys())
    k_f1s = [all_results[k]["kaggle_test_overall"]["macro_f1"] * 100 for k in exp_keys]
    dr_recs = [all_results[k]["kaggle_test_overall"]["damaged_road_recall"] * 100 for k in exp_keys]
    rad_recs = [all_results[k]["rad_final_test_independent"]["roaddamages_pavement_recall_raw"] * 100 for k in exp_keys]
    ip_fps = [all_results[k]["rad_final_test_independent"]["roaddamages_false_illegal_parking_rate"] * 100 for k in exp_keys]

    fig, axes = plt.subplots(1, 2, figsize=(14, 5.5))
    x = np.arange(len(exp_keys))
    w = 0.25
    b1 = axes[0].bar(x - w, k_f1s, width=w, label="Kaggle Macro-F1 (%)", color="#2563eb")
    b2 = axes[0].bar(x, rad_recs, width=w, label="RAD Final Pavement Recall (%)", color="#16a34a")
    b3 = axes[0].bar(x + w, dr_recs, width=w, label="Kaggle Damaged Road Recall (%)", color="#f59e0b")
    for bars in (b1, b2, b3):
        axes[0].bar_label(bars, fmt="%.1f", fontsize=7, padding=2)
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(exp_keys, rotation=24, ha="right", fontsize=8)
    axes[0].set_ylim(0, 115)
    axes[0].axhline(70, color="#16a34a", ls="--", alpha=0.5, label="RAD Recall Goal (70%)")
    axes[0].set_title("V2 vs V3 Experiments: Kaggle Macro-F1 & RAD Pavement Recall")
    axes[0].legend(fontsize=7.5)

    b4 = axes[1].bar(x, ip_fps, color=["#dc2626" if v >= 15 else "#059669" for v in ip_fps])
    axes[1].bar_label(b4, fmt="%.1f%%", fontsize=8, padding=2)
    axes[1].axhline(15, color="#dc2626", ls="--", label="IP False Positive Limit (<15%)")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(exp_keys, rotation=24, ha="right", fontsize=8)
    axes[1].set_ylim(0, 105)
    axes[1].set_ylabel("False Illegal Parking Rate (%)")
    axes[1].set_title("False Illegal Parking Rate on RAD Final RoadDamages")
    axes[1].legend(fontsize=8)
    plt.tight_layout()
    fig.savefig(reports_dir / "v3_experiment_comparison_chart.png", dpi=160)
    plt.close(fig)

    # Selected model confusion matrix, PR curves & Calibration diagram
    sel = all_results[selected_name]
    kt_probs = selected_artifacts["kt_probs"]
    kt_true = selected_artifacts["kt_true"]
    kt_logits = selected_artifacts["kt_logits"]
    short = [c.replace(" Issues", "") for c in V3_CLASSES]

    cm = np.array(sel["kaggle_test_overall"]["confusion_matrix"])
    cm_norm = cm.astype(float) / np.maximum(cm.sum(axis=1, keepdims=True), 1)
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 5))
    sns.heatmap(cm, annot=True, fmt="d", cmap="Blues", xticklabels=short, yticklabels=short, ax=axes[0])
    axes[0].set_title(f"{selected_name} Kaggle Test Confusion Matrix (n={len(kt_true)})")
    sns.heatmap(cm_norm * 100, annot=True, fmt=".1f", cmap="YlGnBu", xticklabels=short, yticklabels=short, ax=axes[1])
    axes[1].set_title(f"{selected_name} Recall (%)")
    plt.tight_layout()
    fig.savefig(reports_dir / "v3_confusion_matrix.png", dpi=150)
    plt.close(fig)

    # PR curves + ECE reliability
    y_bin = label_binarize(kt_true, classes=[0, 1, 2, 3])
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    for i, (cname, col) in enumerate(zip(V3_CLASSES, ("#2563eb", "#f59e0b", "#16a34a", "#dc2626"))):
        p, r, _ = precision_recall_curve(y_bin[:, i], kt_probs[:, i])
        ap = average_precision_score(y_bin[:, i], kt_probs[:, i])
        axes[0].plot(r, p, lw=2, color=col, label=f"{cname.replace(' Issues','')} (AP={ap:.3f})")
    axes[0].set_title(f"{selected_name}: Kaggle Test Precision-Recall Curves")
    axes[0].set_xlabel("Recall")
    axes[0].set_ylabel("Precision")
    axes[0].legend(loc="lower left", fontsize=8.5)

    uncal_probs = _softmax_np(kt_logits, 1.0)
    ece_b, bins_b = _compute_ece(uncal_probs, kt_true, 10)
    axes[1].plot([0, 1], [0, 1], "k--", label="Perfect Calibration")
    axes[1].plot([b["bin_mid"] for b in bins_b if b["count"] > 0], [b["acc"] for b in bins_b if b["count"] > 0], "o-", color="#f59e0b", label=f"Uncalibrated (ECE={ece_b:.4f})")
    bins_a = sel["kaggle_test_overall"]["ece_bins"]
    axes[1].plot([b["bin_mid"] for b in bins_a if b["count"] > 0], [b["acc"] for b in bins_a if b["count"] > 0], "s-", color="#2563eb", label=f"Calibrated T={sel['temperature']} (ECE={sel['kaggle_test_overall']['ece']:.4f})")
    axes[1].set_title("V3 Confidence Calibration Reliability (Kaggle Test)")
    axes[1].set_xlabel("Confidence")
    axes[1].set_ylabel("Accuracy")
    axes[1].legend(fontsize=8.5)
    plt.tight_layout()
    fig.savefig(reports_dir / "v3_pr_and_calibration.png", dpi=150)
    plt.close(fig)

    # Error analysis galleries (Kaggle + RAD Final Test failures + correct RAD RGB examples)
    kt_preds = kt_probs.argmax(axis=1)
    kt_confs = kt_probs.max(axis=1)
    k_test_eval = k_test_df.copy()
    k_test_eval["pred_label"] = [V3_CLASSES[i] for i in kt_preds]
    k_test_eval["confidence"] = kt_confs
    k_test_eval["correct"] = (kt_preds == kt_true)
    k_test_eval.to_csv(reports_dir / "v3_kaggle_test_predictions.csv", index=False)

    rf_rd_p = selected_artifacts["rf_rd_p"]
    rf_preds = rf_rd_p.argmax(axis=1)
    rf_confs = rf_rd_p.max(axis=1)
    rad_fin_eval = rad_fin_rd_df.copy()
    rad_fin_eval["pred_label"] = [V3_CLASSES[i] for i in rf_preds]
    rad_fin_eval["confidence"] = rf_confs
    rad_fin_eval["pavement_hit"] = np.isin(rf_preds, [1, 3])
    rad_fin_eval.to_csv(reports_dir / "v3_rad_final_roaddamages_predictions.csv", index=False)

    def _save_gallery(sub_df: pd.DataFrame, out_path: Path, title: str, is_ok: bool) -> None:
        if len(sub_df) == 0:
            return
        n_show = min(8, len(sub_df))
        cols = min(4, n_show)
        rows_cnt = max(1, (n_show + cols - 1) // cols)
        fig, axes = plt.subplots(rows_cnt, cols, figsize=(4.2 * cols, 4.0 * rows_cnt))
        ax_f = np.array(axes).reshape(-1)
        for ax in ax_f:
            ax.axis("off")
        for idx, (_, r) in enumerate(sub_df.head(n_show).iterrows()):
            with Image.open(resolve_repo_path(str(r["image_path"]))) as im:
                ax_f[idx].imshow(ImageOps.exif_transpose(im).convert("RGB"))
            col_txt = "#15803d" if is_ok else "#b91c1c"
            ax_f[idx].set_title(
                f"True: {str(r['label']).replace(' Issues','')}\nPred: {str(r['pred_label']).replace(' Issues','')} ({r['confidence']*100:.1f}%)\n{r['source_group']}",
                fontsize=8, color=col_txt, fontweight="bold",
            )
        fig.suptitle(title, fontsize=12, fontweight="bold")
        plt.tight_layout(rect=[0, 0, 1, 0.94])
        fig.savefig(out_path, dpi=140)
        plt.close(fig)

    _save_gallery(k_test_eval[~k_test_eval["correct"]], reports_dir / "v3_gallery_kaggle_errors.png", f"V3 ({selected_name}) Kaggle Test Misclassifications", False)
    _save_gallery(rad_fin_eval[~rad_fin_eval["pavement_hit"]].sort_values("confidence", ascending=False), reports_dir / "v3_gallery_rad_failures.png", f"V3 ({selected_name}) RAD Final Test Pavement Misses", False)
    _save_gallery(rad_fin_eval[rad_fin_eval["pavement_hit"]].sort_values("confidence", ascending=False), reports_dir / "v3_gallery_rad_correct.png", f"V3 ({selected_name}) RAD Final Test Pavement Hits (RGB Dashcam)", True)

    # Export experimental V3 artifact (STRICTLY separate from V2!)
    ckpt_sel = selected_artifacts["ckpt"]
    v3_prod_ckpt = artifacts_dir / "road_issue_classifier_v3_exp.pt"
    torch.save({
        "model_version": "v3.0.0-experimental",
        "experiment_name": selected_name,
        "architecture": sel["architecture"],
        "weights_pretrained": ckpt_sel["model_meta"]["weights"],
        "model_state_dict": ckpt_sel["model_state_dict"],
        "class_names": V3_CLASSES,
        "class_to_idx": {c: i for i, c in enumerate(V3_CLASSES)},
        "idx_to_class": {str(i): c for i, c in enumerate(V3_CLASSES)},
        "image_size": 224,
        "imagenet_mean": IMAGENET_MEAN,
        "imagenet_std": IMAGENET_STD,
        "temperature": sel["temperature"],
        "recommended_conf_threshold": sel["conf_threshold"],
        "recommended_margin_threshold": sel["margin_threshold"],
        "deployment_status": "EXPERIMENTAL_DO_NOT_REPLACE_V2",
        "seed": 42,
    }, v3_prod_ckpt)

    save_json({"class_names": V3_CLASSES, "class_to_idx": {c: i for i, c in enumerate(V3_CLASSES)}}, artifacts_dir / "class_mapping_v3.json")
    save_json({
        "model_version": "v3.0.0-experimental",
        "deployment_status": "EXPERIMENTAL",
        "selected_experiment": selected_name,
        "architecture": sel["architecture"],
        "temperature": sel["temperature"],
        "recommended_conf_threshold": sel["conf_threshold"],
        "recommended_margin_threshold": sel["margin_threshold"],
    }, artifacts_dir / "model_config_v3.json")

    eval_out = {
        "version": "v3.0.0-experimental",
        "selected_experiment": selected_name,
        "selected_checkpoint": str(v3_prod_ckpt.relative_to(resolve_repo_path("."))),
        "v2_baseline_preserved": True,
        "acceptance_targets": {
            "rad_pavement_recall_target": 0.70,
            "rad_illegal_parking_fp_limit": 0.15,
            "kaggle_macro_f1_min_allowed": round(all_results["v2_frozen_baseline"]["kaggle_test_overall"]["macro_f1"] - 0.03, 4),
            "damaged_road_recall_baseline": all_results["v2_frozen_baseline"]["kaggle_test_overall"]["damaged_road_recall"],
        },
        "domain_evaluations": all_results,
    }
    save_json(eval_out, resolve_repo_path("models/classification/v3/MODEL_V3_EVALUATION.json"))
    return eval_out


if __name__ == "__main__":
    out = evaluate_all_v3_and_export()
    print("\n=== V3 DOMAIN-SEPARATED EVALUATION SUMMARY ===")
    for k, v in out["domain_evaluations"].items():
        kt = v["kaggle_test_overall"]
        rf = v["rad_final_test_independent"]
        vl = v["rad_v2_legacy_174_identical"]
        print(
            f"  {k:32s} | K_Acc={kt['accuracy']*100:5.2f}% K_F1={kt['macro_f1']:.4f} DR_R={kt['damaged_road_recall']:.2f} "
            f"| RAD_Fin_R={rf['roaddamages_pavement_recall_raw']*100:5.1f}% IP_FP={rf['roaddamages_false_illegal_parking_rate']*100:4.1f}% "
            f"| Leg174_R={vl['roaddamages_pavement_recall_raw']*100:5.1f}%"
        )
