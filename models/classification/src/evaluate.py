"""Final model evaluation, visualization, and production artifact export."""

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
    classification_report,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
    precision_score,
    recall_score,
)
from torch.utils.data import DataLoader

from .dataset import IMAGENET_MEAN, IMAGENET_STD, RoadIssueDataset, build_transforms
from .model import build_model
from .utils import get_file_size_mb, load_config, load_json, resolve_repo_path, save_json, select_device


def _plot_training_curves(
    histories: dict[str, dict[str, Any]],
    selected_name: str,
    reports_dir: Path,
) -> None:
    """Plot training vs validation loss and accuracy curves."""
    plt.style.use("seaborn-v0_8-whitegrid")

    # 1. Training vs Validation Loss (winner highlighted + all experiments)
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    sel_hist = histories[selected_name]["history"]
    ep_sel = [r["epoch"] for r in sel_hist]
    axes[0].plot(ep_sel, [r["train_loss"] for r in sel_hist], label="Train Loss", color="#2563eb", lw=2)
    axes[0].plot(ep_sel, [r["val_loss"] for r in sel_hist], label="Val Loss", color="#dc2626", lw=2)
    axes[0].axvline(histories[selected_name]["best_epoch"], color="#16a34a", ls="--", label=f"Best Epoch ({histories[selected_name]['best_epoch']})")
    axes[0].set_title(f"Selected Model Loss ({selected_name})")
    axes[0].set_xlabel("Epoch")
    axes[0].set_ylabel("Cross-Entropy Loss")
    axes[0].legend()

    colors = ["#2563eb", "#16a34a", "#f59e0b"]
    for (name, data), col in zip(histories.items(), colors):
        h = data["history"]
        ep = [r["epoch"] for r in h]
        axes[1].plot(ep, [r["val_loss"] for r in h], label=f"{name} (val)", color=col, lw=2)
    axes[1].set_title("Validation Loss Comparison Across Experiments")
    axes[1].set_xlabel("Epoch")
    axes[1].set_ylabel("Validation Loss")
    axes[1].legend(fontsize=8)
    plt.tight_layout()
    fig.savefig(reports_dir / "training_loss_curves.png", dpi=160)
    plt.close(fig)

    # 2. Training vs Validation Accuracy & Macro-F1
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    axes[0].plot(ep_sel, [r["train_acc"] * 100 for r in sel_hist], label="Train Acc (%)", color="#2563eb", lw=2)
    axes[0].plot(ep_sel, [r["val_acc"] * 100 for r in sel_hist], label="Val Acc (%)", color="#16a34a", lw=2)
    axes[0].plot(ep_sel, [r["val_macro_f1"] * 100 for r in sel_hist], label="Val Macro-F1 (%)", color="#9333ea", lw=2, ls="--")
    axes[0].axvline(histories[selected_name]["best_epoch"], color="#64748b", ls=":", label=f"Best Epoch ({histories[selected_name]['best_epoch']})")
    axes[0].set_title(f"Selected Model Accuracy & Macro-F1 ({selected_name})")
    axes[0].set_xlabel("Epoch")
    axes[0].set_ylabel("Score (%)")
    axes[0].legend()

    for (name, data), col in zip(histories.items(), colors):
        h = data["history"]
        ep = [r["epoch"] for r in h]
        axes[1].plot(ep, [r["val_macro_f1"] * 100 for r in h], label=name, color=col, lw=2)
    axes[1].set_title("Validation Macro-F1 Comparison Across Experiments")
    axes[1].set_xlabel("Epoch")
    axes[1].set_ylabel("Validation Macro-F1 (%)")
    axes[1].legend(fontsize=8)
    plt.tight_layout()
    fig.savefig(reports_dir / "training_accuracy_curves.png", dpi=160)
    plt.close(fig)


def _plot_confusion_matrix(
    y_true: list[int],
    y_pred: list[int],
    class_names: list[str],
    reports_dir: Path,
) -> np.ndarray:
    """Plot raw count and row-normalized confusion matrices on held-out test set."""
    cm = confusion_matrix(y_true, y_pred, labels=list(range(len(class_names))))
    cm_norm = cm.astype(np.float64) / np.maximum(cm.sum(axis=1, keepdims=True), 1)

    short_names = [c.replace(" Issues", "") for c in class_names]
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.5))
    sns.heatmap(cm, annot=True, fmt="d", cmap="Blues", xticklabels=short_names, yticklabels=short_names, ax=axes[0])
    axes[0].set_title("Held-Out Test Confusion Matrix (Counts)")
    axes[0].set_xlabel("Predicted")
    axes[0].set_ylabel("True")

    sns.heatmap(cm_norm * 100.0, annot=True, fmt=".1f", cmap="YlGnBu", xticklabels=short_names, yticklabels=short_names, ax=axes[1])
    axes[1].set_title("Held-Out Test Confusion Matrix (Recall %)")
    axes[1].set_xlabel("Predicted")
    axes[1].set_ylabel("True")

    plt.tight_layout()
    fig.savefig(reports_dir / "confusion_matrix.png", dpi=160)
    plt.close(fig)
    return cm


def _plot_per_class_performance(
    per_class: dict[str, dict[str, Any]],
    class_names: list[str],
    reports_dir: Path,
) -> None:
    """Plot per-class Precision, Recall, and F1-score bar chart."""
    short_names = [c.replace(" Issues", "") for c in class_names]
    prec = [per_class[c]["precision"] * 100 for c in class_names]
    rec = [per_class[c]["recall"] * 100 for c in class_names]
    f1 = [per_class[c]["f1_score"] * 100 for c in class_names]

    x = np.arange(len(class_names))
    w = 0.25
    fig, ax = plt.subplots(figsize=(11, 5.5))
    b1 = ax.bar(x - w, prec, width=w, label="Precision", color="#2563eb")
    b2 = ax.bar(x, rec, width=w, label="Recall", color="#16a34a")
    b3 = ax.bar(x + w, f1, width=w, label="F1-Score", color="#f59e0b")
    for bars in (b1, b2, b3):
        ax.bar_label(bars, fmt="%.1f", padding=2, fontsize=8)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{s}\n(n={per_class[c]['support']})" for s, c in zip(short_names, class_names)])
    ax.set_ylim(0, 112)
    ax.set_ylabel("Score (%)")
    ax.set_title("Per-Class Test Performance (Precision / Recall / F1-Score)")
    ax.legend()
    plt.tight_layout()
    fig.savefig(reports_dir / "per_class_performance.png", dpi=160)
    plt.close(fig)


def _plot_experiment_comparison(comparison: dict[str, Any], reports_dir: Path) -> None:
    """Visualize Experiment A, B, C comparison on validation metrics."""
    exps = comparison["experiments"]
    names = [e["experiment_name"].replace("exp_", "").replace("_", "\n") for e in exps]
    accs = [e["val_accuracy"] * 100 for e in exps]
    f1s = [e["val_macro_f1"] * 100 for e in exps]
    recs = [e["val_macro_recall"] * 100 for e in exps]

    x = np.arange(len(exps))
    w = 0.25
    fig, ax = plt.subplots(figsize=(10, 5))
    b1 = ax.bar(x - w, accs, width=w, label="Val Accuracy (%)", color="#2563eb")
    b2 = ax.bar(x, f1s, width=w, label="Val Macro-F1 (%)", color="#9333ea")
    b3 = ax.bar(x + w, recs, width=w, label="Val Macro-Recall (%)", color="#16a34a")
    for bars in (b1, b2, b3):
        ax.bar_label(bars, fmt="%.1f", padding=2, fontsize=8.5)
    ax.set_xticks(x)
    ax.set_xticklabels(names)
    ax.set_ylim(0, 112)
    ax.set_ylabel("Validation Score (%)")
    ax.set_title("Controlled Experiments Comparison (Validation Set)")
    ax.legend()
    plt.tight_layout()
    fig.savefig(reports_dir / "experiment_comparison.png", dpi=160)
    plt.close(fig)


def _plot_sample_predictions(
    test_df: pd.DataFrame,
    y_true: list[int],
    y_pred: list[int],
    probs: np.ndarray,
    class_names: list[str],
    reports_dir: Path,
) -> None:
    """Save grid of representative sample predictions (2 per class)."""
    df = test_df.copy()
    df["y_true"] = y_true
    df["y_pred"] = y_pred
    df["conf"] = probs.max(axis=1)

    selected_rows = []
    for idx in range(len(class_names)):
        sub = df[df["y_true"] == idx].drop_duplicates("leakage_group")
        correct = sub[sub["y_true"] == sub["y_pred"]].head(2)
        wrong = sub[sub["y_true"] != sub["y_pred"]].head(1)
        picked = pd.concat([correct.head(1), wrong]).head(2) if len(wrong) > 0 else correct.head(2)
        if len(picked) < 2:
            picked = sub.head(2)
        for _, r in picked.iterrows():
            selected_rows.append(r)

    n_items = len(selected_rows)
    cols = 5
    rows = max(1, (n_items + cols - 1) // cols)
    fig, axes = plt.subplots(rows, cols, figsize=(15, 3.3 * rows))
    axes_flat = np.array(axes).reshape(-1)
    for ax in axes_flat:
        ax.axis("off")

    for i, r in enumerate(selected_rows[: len(axes_flat)]):
        ax = axes_flat[i]
        p = resolve_repo_path(str(r["processed_path"]))
        with Image.open(p) as im:
            ax.imshow(ImageOps.exif_transpose(im).convert("RGB"))
        t_name = class_names[int(r["y_true"])].replace(" Issues", "")
        p_name = class_names[int(r["y_pred"])].replace(" Issues", "")
        ok = int(r["y_true"]) == int(r["y_pred"])
        color = "#15803d" if ok else "#b91c1c"
        ax.set_title(
            f"True: {t_name}\nPred: {p_name} ({r['conf']*100:.1f}%)",
            fontsize=8.5,
            color=color,
            fontweight="bold",
        )
    fig.suptitle("Sample Held-Out Test Predictions (Green=Correct, Red=Misclassified)", fontsize=12, fontweight="bold")
    plt.tight_layout()
    fig.savefig(reports_dir / "sample_predictions.png", dpi=150)
    plt.close(fig)


def evaluate_and_export(
    config_path: str | Path | None = None,
    checkpoint_override: str | Path | None = None,
) -> dict[str, Any]:
    """Evaluate the selected model on the held-out test set and export artifacts."""
    cfg = load_config(config_path)
    splits_dir = resolve_repo_path(cfg["data"]["splits_dir"])
    reports_dir = resolve_repo_path(cfg["data"]["reports_dir"])
    artifacts_dir = resolve_repo_path(cfg["artifacts"]["artifacts_dir"])
    reports_dir.mkdir(parents=True, exist_ok=True)
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    comparison = load_json(reports_dir / "experiment_comparison.json")
    selected_exp = comparison["selected_experiment"]
    ckpt_path = resolve_repo_path(checkpoint_override or comparison["selected_checkpoint"])

    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    arch = ckpt["model_meta"]["architecture"]
    class_names: list[str] = ckpt["class_names"]
    image_size = int(ckpt["image_size"])
    num_classes = len(class_names)

    model, model_meta = build_model(arch=arch, num_classes=num_classes, pretrained=False)
    model.load_state_dict(ckpt["model_state_dict"])
    device = select_device("auto")
    model = model.to(device)
    model.eval()

    test_df = pd.read_csv(splits_dir / "test.csv")
    _, eval_tf = build_transforms(image_size)
    test_ds = RoadIssueDataset(test_df, transform=eval_tf)
    test_loader = DataLoader(test_ds, batch_size=32, shuffle=False, num_workers=0)

    all_probs: list[np.ndarray] = []
    all_preds: list[int] = []
    all_targets: list[int] = []

    with torch.no_grad():
        for images, targets in test_loader:
            images = images.to(device)
            logits = model(images)
            probs = torch.softmax(logits, dim=1).detach().cpu().numpy()
            all_probs.append(probs)
            all_preds.extend(probs.argmax(axis=1).tolist())
            all_targets.extend(targets.tolist())

    probs_mat = np.concatenate(all_probs, axis=0)
    acc = float(accuracy_score(all_targets, all_preds))
    macro_p = float(precision_score(all_targets, all_preds, average="macro", zero_division=0))
    macro_r = float(recall_score(all_targets, all_preds, average="macro", zero_division=0))
    macro_f1 = float(f1_score(all_targets, all_preds, average="macro", zero_division=0))
    weighted_f1 = float(f1_score(all_targets, all_preds, average="weighted", zero_division=0))

    p_arr, r_arr, f1_arr, sup_arr = precision_recall_fscore_support(
        all_targets, all_preds, labels=list(range(num_classes)), zero_division=0
    )
    per_class = {
        class_names[i]: {
            "precision": round(float(p_arr[i]), 4),
            "recall": round(float(r_arr[i]), 4),
            "f1_score": round(float(f1_arr[i]), 4),
            "support": int(sup_arr[i]),
        }
        for i in range(num_classes)
    }
    text_report = classification_report(
        all_targets, all_preds, target_names=class_names, digits=4, zero_division=0
    )

    # Load all experiment histories for plotting
    histories: dict[str, dict[str, Any]] = {}
    for e in comparison["experiments"]:
        ename = e["experiment_name"]
        hist_file = reports_dir / f"{ename}_history.json"
        if hist_file.exists():
            histories[ename] = load_json(hist_file)

    if histories:
        _plot_training_curves(histories, selected_exp, reports_dir)
    cm = _plot_confusion_matrix(all_targets, all_preds, class_names, reports_dir)
    _plot_per_class_performance(per_class, class_names, reports_dir)
    _plot_experiment_comparison(comparison, reports_dir)
    _plot_sample_predictions(test_df, all_targets, all_preds, probs_mat, class_names, reports_dir)

    selected_hist = histories.get(selected_exp, {})
    eval_report = {
        "selected_experiment": selected_exp,
        "architecture": arch,
        "best_epoch": ckpt["epoch"],
        "device_evaluated": str(device),
        "test_samples": len(all_targets),
        "test_metrics": {
            "top1_accuracy": round(acc, 5),
            "macro_precision": round(macro_p, 5),
            "macro_recall": round(macro_r, 5),
            "macro_f1": round(macro_f1, 5),
            "weighted_f1": round(weighted_f1, 5),
        },
        "per_class_metrics": per_class,
        "confusion_matrix": cm.tolist(),
        "classification_report_text": text_report,
        "val_metrics_at_selection": ckpt.get("val_metrics", {}),
        "inference_latency_ms": selected_hist.get("inference_latency_ms", {}),
    }
    save_json(eval_report, reports_dir / "evaluation_report.json")

    # Export production artifacts
    prod_ckpt_path = artifacts_dir / "road_issue_classifier.pt"
    weights_only_path = artifacts_dir / "model_weights_state_dict.pt"

    torch.save(
        {
            "experiment_name": selected_exp,
            "architecture": arch,
            "weights_pretrained": ckpt["model_meta"]["weights"],
            "model_state_dict": ckpt["model_state_dict"],
            "class_names": class_names,
            "class_to_idx": ckpt["class_to_idx"],
            "idx_to_class": {str(v): k for k, v in ckpt["class_to_idx"].items()},
            "image_size": image_size,
            "imagenet_mean": IMAGENET_MEAN,
            "imagenet_std": IMAGENET_STD,
            "best_epoch": ckpt["epoch"],
            "val_metrics": ckpt.get("val_metrics", {}),
            "test_metrics": eval_report["test_metrics"],
            "seed": ckpt.get("seed", 42),
        },
        prod_ckpt_path,
    )
    torch.save(ckpt["model_state_dict"], weights_only_path)

    save_json(
        {
            "classes": class_names,
            "class_to_idx": ckpt["class_to_idx"],
            "idx_to_class": {str(v): k for k, v in ckpt["class_to_idx"].items()},
        },
        artifacts_dir / "class_mapping.json",
    )
    save_json(
        {
            "architecture": arch,
            "num_classes": num_classes,
            "image_size": image_size,
            "imagenet_mean": IMAGENET_MEAN,
            "imagenet_std": IMAGENET_STD,
            "total_params": model_meta["total_params"],
            "checkpoint_size_mb": get_file_size_mb(prod_ckpt_path),
            "weights_only_size_mb": get_file_size_mb(weights_only_path),
        },
        artifacts_dir / "model_config.json",
    )
    shutil.copyfile(resolve_repo_path("models/classification/config.yaml"), artifacts_dir / "training_config.yaml")
    shutil.copyfile(splits_dir / "split_manifest.json", artifacts_dir / "split_manifest.json")
    shutil.copyfile(reports_dir / "evaluation_report.json", artifacts_dir / "evaluation_report.json")
    if (reports_dir / f"{selected_exp}_history.json").exists():
        shutil.copyfile(reports_dir / f"{selected_exp}_history.json", artifacts_dir / "training_history.json")

    print("\n" + "=" * 72)
    print(" HELD-OUT TEST EVALUATION COMPLETE")
    print("=" * 72)
    print(f"  Selected Model : {selected_exp} ({arch}, epoch {ckpt['epoch']})")
    print(f"  Top-1 Accuracy : {acc*100:.2f}%")
    print(f"  Macro F1-Score : {macro_f1:.4f}")
    print(f"  Weighted F1    : {weighted_f1:.4f}")
    print("\n" + text_report)
    return eval_report


if __name__ == "__main__":
    evaluate_and_export()
