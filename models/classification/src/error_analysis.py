"""Post-training error analysis & diagnostic visualization suite (read-only on test set)."""

from __future__ import annotations

from collections import Counter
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
from torch.utils.data import DataLoader

from .dataset import RoadIssueDataset, build_transforms
from .model import build_model
from .utils import load_config, load_json, resolve_repo_path, save_json, select_device


def _entropy(probs: np.ndarray) -> np.ndarray:
    p = np.clip(probs, 1e-8, 1.0)
    return -np.sum(p * np.log(p), axis=1)


def _check_cross_class_hash_proximity(all_df: pd.DataFrame, max_hamming: int = 12) -> list[dict[str, Any]]:
    """Scan unique group representatives across different classes for visual proximity (label noise check)."""
    reps = all_df.drop_duplicates("leakage_group").reset_index(drop=True)
    n = len(reps)
    ph_bits = np.unpackbits(
        np.frombuffer(b"".join(bytes.fromhex(h) for h in reps["phash"]), dtype=np.uint8).reshape(n, 8),
        axis=1,
    ).astype(np.int16)
    dh_bits = np.unpackbits(
        np.frombuffer(b"".join(bytes.fromhex(h) for h in reps["dhash"]), dtype=np.uint8).reshape(n, 8),
        axis=1,
    ).astype(np.int16)

    ph_sum = ph_bits.sum(axis=1, keepdims=True)
    ph_dist = ph_sum + ph_sum.T - 2 * (ph_bits @ ph_bits.T)
    dh_sum = dh_bits.sum(axis=1, keepdims=True)
    dh_dist = dh_sum + dh_sum.T - 2 * (dh_bits @ dh_bits.T)

    cls_arr = reps["class_name"].tolist()
    close_cross_class: list[dict[str, Any]] = []
    ii, jj = np.where((ph_dist <= max_hamming) & (dh_dist <= max_hamming))
    for i, j in zip(ii.tolist(), jj.tolist()):
        if i >= j or cls_arr[i] == cls_arr[j]:
            continue
        p_a = resolve_repo_path(str(reps.iloc[i]["raw_path"]))
        p_b = resolve_repo_path(str(reps.iloc[j]["raw_path"]))
        with Image.open(p_a) as ia, Image.open(p_b) as ib:
            mae = float(np.mean(np.abs(np.asarray(ia, dtype=np.float32) - np.asarray(ib, dtype=np.float32))))
        close_cross_class.append({
            "class_a": cls_arr[i],
            "group_a": reps.iloc[i]["leakage_group"],
            "file_a": Path(str(reps.iloc[i]["raw_path"])).name,
            "raw_a": str(reps.iloc[i]["raw_path"]),
            "class_b": cls_arr[j],
            "group_b": reps.iloc[j]["leakage_group"],
            "file_b": Path(str(reps.iloc[j]["raw_path"])).name,
            "raw_b": str(reps.iloc[j]["raw_path"]),
            "phash_dist": int(ph_dist[i, j]),
            "dhash_dist": int(dh_dist[i, j]),
            "pixel_mae": round(mae, 2),
        })
    close_cross_class.sort(key=lambda d: (d["pixel_mae"], d["phash_dist"] + d["dhash_dist"]))
    return close_cross_class


def _render_image_gallery(
    rows: pd.DataFrame,
    title: str,
    out_path: Path,
    cols: int = 4,
    show_probs: bool = True,
) -> None:
    """Render a high-clarity visual gallery of images with labels and confidence."""
    n = len(rows)
    if n == 0:
        return
    r_count = max(1, (n + cols - 1) // cols)
    fig, axes = plt.subplots(r_count, cols, figsize=(4.2 * cols, 4.3 * r_count))
    axes_flat = np.array(axes).reshape(-1)
    for ax in axes_flat:
        ax.axis("off")

    for idx, (_, row) in enumerate(rows.iterrows()):
        if idx >= len(axes_flat):
            break
        ax = axes_flat[idx]
        p = resolve_repo_path(str(row["processed_path"]))
        with Image.open(p) as im:
            ax.imshow(ImageOps.exif_transpose(im).convert("RGB"))
        t_lbl = str(row["true_label"]).replace(" Issues", "")
        p_lbl = str(row["pred_label"]).replace(" Issues", "")
        ok = bool(row["correct"])
        color = "#15803d" if ok else "#b91c1c"
        line1 = f"True: {t_lbl} | Pred: {p_lbl}"
        line2 = f"Conf: {row['confidence']*100:.1f}% | Margin: {row['margin']*100:.1f}% | {row['leakage_group']}"
        if show_probs and "top2_label" in row:
            t2 = str(row["top2_label"]).replace(" Issues", "")
            line3 = f"2nd: {t2} ({row['top2_prob']*100:.1f}%)"
            caption = f"{line1}\n{line2}\n{line3}"
        else:
            caption = f"{line1}\n{line2}"
        ax.set_title(caption, fontsize=8.5, color=color, fontweight="bold")
        for spine in ax.spines.values():
            spine.set_visible(True)
            spine.set_color(color)
            spine.set_linewidth(2.0)

    fig.suptitle(title, fontsize=13, fontweight="bold", y=0.99)
    plt.tight_layout(rect=[0, 0, 1, 0.95], h_pad=1.8, w_pad=0.8)
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def run_error_analysis() -> dict[str, Any]:
    cfg = load_config()
    splits_dir = resolve_repo_path(cfg["data"]["splits_dir"])
    reports_dir = resolve_repo_path(cfg["data"]["reports_dir"])
    artifacts_dir = resolve_repo_path(cfg["artifacts"]["artifacts_dir"])
    out_dir = reports_dir / "error_analysis"
    out_dir.mkdir(parents=True, exist_ok=True)

    eval_report = load_json(reports_dir / "evaluation_report.json")
    exp_comp = load_json(reports_dir / "experiment_comparison.json")
    class_dist = load_json(reports_dir / "class_distribution_report.json")
    dup_report = load_json(reports_dir / "duplicate_report.json")

    ckpt_path = artifacts_dir / "road_issue_classifier.pt"
    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    arch = ckpt["architecture"]
    class_names: list[str] = ckpt["class_names"]
    image_size = int(ckpt["image_size"])
    num_classes = len(class_names)

    model, _ = build_model(arch=arch, num_classes=num_classes, pretrained=False)
    model.load_state_dict(ckpt["model_state_dict"])
    device = select_device("auto")
    model = model.to(device).eval()

    test_df = pd.read_csv(splits_dir / "test.csv")
    all_df = pd.read_csv(splits_dir / "all_samples.csv")
    _, eval_tf = build_transforms(image_size)
    test_ds = RoadIssueDataset(test_df, transform=eval_tf)
    test_loader = DataLoader(test_ds, batch_size=32, shuffle=False, num_workers=0)

    probs_list: list[np.ndarray] = []
    with torch.no_grad():
        for images, _ in test_loader:
            logits = model(images.to(device))
            probs_list.append(torch.softmax(logits, dim=1).detach().cpu().numpy())
    probs = np.concatenate(probs_list, axis=0)

    # Verify exact match with evaluation_report.json
    y_true = test_df["class_idx"].to_numpy(dtype=int)
    y_pred = probs.argmax(axis=1)
    assert int(len(y_true)) == int(eval_report["test_samples"])
    assert abs(float((y_true == y_pred).mean()) - float(eval_report["test_metrics"]["top1_accuracy"])) < 1e-4

    sorted_idx = np.argsort(-probs, axis=1)
    top1_prob = probs[np.arange(len(y_true)), sorted_idx[:, 0]]
    top2_prob = probs[np.arange(len(y_true)), sorted_idx[:, 1]]
    margin = top1_prob - top2_prob
    ent = _entropy(probs)

    pred_df = test_df.copy()
    pred_df["true_idx"] = y_true
    pred_df["pred_idx"] = y_pred
    pred_df["true_label"] = [class_names[i] for i in y_true]
    pred_df["pred_label"] = [class_names[i] for i in y_pred]
    pred_df["top2_label"] = [class_names[i] for i in sorted_idx[:, 1]]
    pred_df["confidence"] = top1_prob
    pred_df["top2_prob"] = top2_prob
    pred_df["margin"] = margin
    pred_df["entropy"] = ent
    pred_df["correct"] = (y_true == y_pred)
    for i, cname in enumerate(class_names):
        pred_df[f"prob_{cname}"] = probs[:, i]

    errors_df = pred_df[~pred_df["correct"]].copy()
    correct_df = pred_df[pred_df["correct"]].copy()
    errors_df.to_csv(out_dir / "misclassified_samples.csv", index=False)

    # 1. Class-wise TP, FP, FN, TN, FPR, FNR
    cm = np.array(eval_report["confusion_matrix"], dtype=int)
    total_n = int(cm.sum())
    class_error_stats: dict[str, dict[str, Any]] = {}
    for i, cname in enumerate(class_names):
        tp = int(cm[i, i])
        fn = int(cm[i, :].sum() - tp)
        fp = int(cm[:, i].sum() - tp)
        tn = int(total_n - tp - fn - fp)
        fpr = fp / max(1, fp + tn)
        fnr = fn / max(1, fn + tp)
        class_error_stats[cname] = {
            "support": tp + fn,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "fpr": round(fpr, 4),
            "fnr": round(fnr, 4),
            "precision": eval_report["per_class_metrics"][cname]["precision"],
            "recall": eval_report["per_class_metrics"][cname]["recall"],
            "f1_score": eval_report["per_class_metrics"][cname]["f1_score"],
        }

    # 2. Confusion pairs ranked by count
    confusion_pairs = []
    for i, t_name in enumerate(class_names):
        for j, p_name in enumerate(class_names):
            if i != j and cm[i, j] > 0:
                confusion_pairs.append({
                    "true_class": t_name,
                    "predicted_class": p_name,
                    "count": int(cm[i, j]),
                    "pct_of_all_errors": round(float(cm[i, j]) / len(errors_df) * 100.0, 2),
                    "pct_of_true_class": round(float(cm[i, j]) / max(1, cm[i, :].sum()) * 100.0, 2),
                })
    confusion_pairs.sort(key=lambda d: d["count"], reverse=True)

    # 3. Group-level error analysis (Roboflow augmentation correlation!)
    grp_stats = (
        pred_df.groupby(["true_label", "leakage_group"])
        .agg(
            n_images=("correct", "size"),
            n_correct=("correct", "sum"),
            n_errors=("correct", lambda s: int((~s).sum())),
            mean_conf=("confidence", "mean"),
        )
        .reset_index()
    )
    grp_stats["group_acc"] = grp_stats["n_correct"] / grp_stats["n_images"]
    group_level_summary = {}
    for cname in class_names:
        sub = grp_stats[grp_stats["true_label"] == cname]
        all_wrong = int((sub["n_correct"] == 0).sum())
        mixed_grp = int(((sub["n_correct"] > 0) & (sub["n_errors"] > 0)).sum())
        all_right = int((sub["n_errors"] == 0).sum())
        group_level_summary[cname] = {
            "total_test_groups": int(len(sub)),
            "groups_100pct_correct": all_right,
            "groups_partially_wrong": mixed_grp,
            "groups_0pct_correct": all_wrong,
            "mean_group_accuracy": round(float(sub["group_acc"].mean()), 4),
        }

    # 4. Confidence calibration & high-confidence error patterns
    conf_summary = {
        "correct_mean_conf": round(float(correct_df["confidence"].mean()), 4),
        "correct_median_conf": round(float(correct_df["confidence"].median()), 4),
        "error_mean_conf": round(float(errors_df["confidence"].mean()), 4),
        "error_median_conf": round(float(errors_df["confidence"].median()), 4),
        "correct_mean_margin": round(float(correct_df["margin"].mean()), 4),
        "error_mean_margin": round(float(errors_df["margin"].mean()), 4),
        "high_conf_errors_ge_70pct": int((errors_df["confidence"] >= 0.70).sum()),
        "high_conf_errors_ge_80pct": int((errors_df["confidence"] >= 0.80).sum()),
        "errors_where_true_was_top2": int(
            sum(
                1 for _, r in errors_df.iterrows()
                if r["true_label"] == r["top2_label"]
            )
        ),
        "total_errors": int(len(errors_df)),
    }

    # 5. Cross-class hash proximity / potential label noise across entire 6,113 dataset
    cross_class_close = _check_cross_class_hash_proximity(all_df, max_hamming=12)

    # 6. Visualizations in reports/error_analysis/
    plt.style.use("seaborn-v0_8-whitegrid")

    # V1: Class-wise FP and FN breakdown
    short_names = [c.replace(" Issues", "") for c in class_names]
    fps = [class_error_stats[c]["fp"] for c in class_names]
    fns = [class_error_stats[c]["fn"] for c in class_names]
    tps = [class_error_stats[c]["tp"] for c in class_names]
    x = np.arange(len(class_names))
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    w = 0.36
    b_fp = axes[0].bar(x - w / 2, fps, width=w, label="False Positives (FP)", color="#f97316")
    b_fn = axes[0].bar(x + w / 2, fns, width=w, label="False Negatives (FN)", color="#dc2626")
    axes[0].bar_label(b_fp, padding=2)
    axes[0].bar_label(b_fn, padding=2)
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(short_names, rotation=15, ha="right")
    axes[0].set_ylabel("Image Count (Test n=929)")
    axes[0].set_title("Class-Wise False Positives vs. False Negatives")
    axes[0].legend()

    fnrs = [class_error_stats[c]["fnr"] * 100 for c in class_names]
    fprs = [class_error_stats[c]["fpr"] * 100 for c in class_names]
    b_fnr = axes[1].bar(x - w / 2, fnrs, width=w, label="False Negative Rate (%)", color="#b91c1c")
    b_fpr = axes[1].bar(x + w / 2, fprs, width=w, label="False Positive Rate (%)", color="#ea580c")
    axes[1].bar_label(b_fnr, fmt="%.1f", padding=2, fontsize=8.5)
    axes[1].bar_label(b_fpr, fmt="%.1f", padding=2, fontsize=8.5)
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(short_names, rotation=15, ha="right")
    axes[1].set_ylim(0, 92)
    axes[1].set_ylabel("Rate (%)")
    axes[1].set_title("Class-Wise Error Rates (FNR vs. FPR)")
    axes[1].legend()
    plt.tight_layout()
    fig.savefig(out_dir / "fp_fn_breakdown.png", dpi=160)
    plt.close(fig)

    # V2: Confidence & Margin distribution (Correct vs Misclassified)
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    bins = np.linspace(0.2, 1.0, 17)
    axes[0].hist(correct_df["confidence"], bins=bins, alpha=0.65, label=f"Correct (n={len(correct_df)}, mean={conf_summary['correct_mean_conf']*100:.1f}%)", color="#16a34a", density=True)
    axes[0].hist(errors_df["confidence"], bins=bins, alpha=0.70, label=f"Misclassified (n={len(errors_df)}, mean={conf_summary['error_mean_conf']*100:.1f}%)", color="#dc2626", density=True)
    axes[0].set_xlabel("Top-1 Predicted Probability")
    axes[0].set_ylabel("Density")
    axes[0].set_title("Prediction Confidence: Correct vs. Misclassified")
    axes[0].legend(fontsize=8.5)

    sns.boxplot(
        data=pred_df.assign(
            short_cls=pred_df["true_label"].str.replace(" Issues", "", regex=False),
            status=np.where(pred_df["correct"], "Correct", "Error"),
        ),
        x="short_cls",
        y="margin",
        hue="status",
        palette={"Correct": "#22c55e", "Error": "#ef4444"},
        ax=axes[1],
    )
    axes[1].set_xlabel("True Class")
    axes[1].set_ylabel("Top-1 minus Top-2 Probability Margin")
    axes[1].set_title("Decision Margin by Class (Correct vs. Error)")
    axes[1].tick_params(axis="x", rotation=15)
    plt.tight_layout()
    fig.savefig(out_dir / "confidence_calibration_errors.png", dpi=160)
    plt.close(fig)

    # V3: Unique Source Group Diversity vs Test F1 / Accuracy
    fig, ax1 = plt.subplots(figsize=(10, 5))
    train_groups = [
        int(all_df[(all_df["split"] == "train") & (all_df["class_name"] == c)]["leakage_group"].nunique())
        for c in class_names
    ]
    test_f1s = [class_error_stats[c]["f1_score"] * 100 for c in class_names]
    bars = ax1.bar(x, train_groups, width=0.5, color="#3b82f6", alpha=0.75, label="Unique Train Source Groups")
    ax1.bar_label(bars, padding=3, fontsize=9)
    ax1.set_ylabel("Unique Train Source Groups", color="#1d4ed8")
    ax1.set_xticks(x)
    ax1.set_xticklabels(short_names, rotation=15, ha="right")
    ax2 = ax1.twinx()
    ax2.plot(x, test_f1s, color="#dc2626", marker="o", lw=2.5, markersize=8, label="Test F1-Score (%)")
    for xi, yi in zip(x, test_f1s):
        ax2.annotate(f"{yi:.1f}%", (xi, yi), textcoords="offset points", xytext=(0, 8), ha="center", color="#b91c1c", fontweight="bold")
    ax2.set_ylabel("Test F1-Score (%)", color="#b91c1c")
    ax2.set_ylim(0, 115)
    ax1.set_title("Source-Group Diversity in Training vs. Held-Out Test F1-Score")
    plt.tight_layout()
    fig.savefig(out_dir / "group_diversity_vs_error.png", dpi=160)
    plt.close(fig)

    # V4: Visual Gallery — Representative Correct Predictions (2 per class, distinct groups)
    correct_picks = []
    for cname in class_names:
        sub = (
            correct_df[correct_df["true_label"] == cname]
            .sort_values("confidence", ascending=False)
            .drop_duplicates("leakage_group")
            .head(2)
        )
        correct_picks.append(sub)
    _render_image_gallery(
        pd.concat(correct_picks, ignore_index=True),
        "Representative Correct Predictions on Held-Out Test Set (Distinct Source Groups)",
        out_dir / "gallery_correct_predictions.png",
        cols=5,
        show_probs=False,
    )

    # V5: Visual Gallery — Representative Misclassified Images (covering all error modes)
    # Pick top errors from distinct groups across the major confusion pairs
    err_picks = []
    seen_groups: set[str] = set()
    for pair in confusion_pairs:
        sub = errors_df[
            (errors_df["true_label"] == pair["true_class"])
            & (errors_df["pred_label"] == pair["predicted_class"])
        ].sort_values("confidence", ascending=False)
        take = 3 if pair["count"] >= 16 else 1
        taken = 0
        for _, r in sub.iterrows():
            if r["leakage_group"] in seen_groups:
                continue
            seen_groups.add(str(r["leakage_group"]))
            err_picks.append(r)
            taken += 1
            if taken >= take:
                break
    _render_image_gallery(
        pd.DataFrame(err_picks).head(12),
        "Representative Misclassified Test Images (Sorted by Major Confusion Modes)",
        out_dir / "gallery_misclassified_errors.png",
        cols=4,
        show_probs=True,
    )

    # V6: Visual Ambiguity Gallery — Damaged Road <-> Pothole <-> Mixed Issues
    ambig_subsets = [
        ("Damaged Road -> Pothole", errors_df[(errors_df["true_label"] == "Damaged Road Issues") & (errors_df["pred_label"] == "Pothole Issues")].drop_duplicates("leakage_group").head(4)),
        ("Pothole -> Mixed", errors_df[(errors_df["true_label"] == "Pothole Issues") & (errors_df["pred_label"] == "Mixed Issues")].drop_duplicates("leakage_group").head(4)),
        ("Mixed -> Pothole", errors_df[(errors_df["true_label"] == "Mixed Issues") & (errors_df["pred_label"] == "Pothole Issues")].drop_duplicates("leakage_group").head(4)),
        ("Pothole -> Damaged Road", errors_df[(errors_df["true_label"] == "Pothole Issues") & (errors_df["pred_label"] == "Damaged Road Issues")].drop_duplicates("leakage_group").head(4)),
    ]
    fig, axes = plt.subplots(4, 4, figsize=(16, 16))
    for r_i, (row_title, sub_df) in enumerate(ambig_subsets):
        for c_i in range(4):
            ax = axes[r_i, c_i]
            ax.axis("off")
            if c_i < len(sub_df):
                row = sub_df.iloc[c_i]
                p = resolve_repo_path(str(row["processed_path"]))
                with Image.open(p) as im:
                    ax.imshow(ImageOps.exif_transpose(im).convert("RGB"))
                ax.set_title(
                    f"[{row_title}]\nConf: {row['confidence']*100:.1f}% | 2nd: {row['top2_label'].replace(' Issues','')} ({row['top2_prob']*100:.1f}%)",
                    fontsize=8.5,
                    fontweight="bold",
                    color="#991b1b",
                )
    fig.suptitle("Visual Ambiguity Analysis: Damaged Road ↔ Pothole ↔ Mixed Issues", fontsize=14, fontweight="bold", y=0.995)
    plt.tight_layout(rect=[0, 0, 1, 0.98])
    fig.savefig(out_dir / "ambiguity_damaged_mixed_pothole.png", dpi=150)
    plt.close(fig)

    summary = {
        "overall": eval_report["test_metrics"],
        "class_error_stats": class_error_stats,
        "weakest_classes_by_f1": sorted(
            [{"class": k, "f1_score": v["f1_score"], "precision": v["precision"], "recall": v["recall"], "fp": v["fp"], "fn": v["fn"]}
             for k, v in class_error_stats.items()],
            key=lambda d: d["f1_score"],
        )[:3],
        "confusion_pairs": confusion_pairs,
        "group_level_summary": group_level_summary,
        "confidence_calibration": conf_summary,
        "cross_class_close_pairs_count": len(cross_class_close),
        "cross_class_close_pairs": cross_class_close[:15],
        "architecture_comparison": exp_comp["experiments"],
    }
    save_json(summary, out_dir / "error_analysis_summary.json")
    print("[ERROR_ANALYSIS] Completed successfully. Outputs saved to:", out_dir)
    print("  Total errors:", len(errors_df), "/", len(pred_df))
    print("  Weakest 3 classes:", [(w["class"], w["f1_score"]) for w in summary["weakest_classes_by_f1"]])
    print("  Top confusion pairs:", [(p["true_class"], "->", p["predicted_class"], p["count"]) for p in confusion_pairs[:6]])
    print("  Confidence stats:", conf_summary)
    print("  Cross-class hash-close pairs:", len(cross_class_close))
    return summary


if __name__ == "__main__":
    run_error_analysis()
