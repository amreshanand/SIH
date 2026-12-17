"""Comprehensive V2 vs V3 vs V4 Evaluation, Calibration, Benchmarking & Gate Verification.

Strictly evaluates on the fresh V4 held-out test split (V4_DATASET_MANIFEST.json)
containing zero RAD / legacy Kaggle files and zero source-group overlap.
Generates charts, error galleries, markdown reports, and v4_model_status.json.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)
import torch
from torchvision import transforms

from models.classification.src.inference import RoadIssueClassifier
from models.classification.src.utils import resolve_repo_path, save_json
from models.classification.v4.models_v4 import V4_CLASSES, build_v4_model

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]

V4_TO_V2_LABEL = {
    "POTHOLE": "Pothole Issues",
    "DAMAGED_ROAD": "Damaged Road Issues",
    "BROKEN_ROAD_SIGN": "Broken Road Sign Issues",
    "ILLEGAL_PARKING": "Illegal Parking Issues",
}


def _compute_ece_and_brier(probs: np.ndarray, labels: np.ndarray, n_bins: int = 10) -> tuple[float, float, list[dict[str, Any]]]:
    confs = probs.max(axis=1)
    preds = probs.argmax(axis=1)
    correct = (preds == labels).astype(np.float64)

    n = len(labels)
    one_hot = np.zeros_like(probs)
    one_hot[np.arange(n), labels] = 1.0
    brier = float(np.mean(np.sum((probs - one_hot) ** 2, axis=1)))

    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    bin_rows: list[dict[str, Any]] = []
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        mask = (confs >= lo) & (confs <= hi if i == n_bins - 1 else confs < hi)
        if mask.any():
            acc_b = float(correct[mask].mean())
            conf_b = float(confs[mask].mean())
            cnt = int(mask.sum())
            ece += (cnt / max(1, n)) * abs(acc_b - conf_b)
            bin_rows.append({"bin": f"{lo:.1f}-{hi:.1f}", "count": cnt, "acc": round(acc_b, 4), "conf": round(conf_b, 4)})
    return round(float(ece), 4), round(brier, 4), bin_rows


def _benchmark_latency(model: torch.nn.Module, device: torch.device, runs: int = 60) -> float | None:
    try:
        model_dev = model.to(device)
        model_dev.eval()
        dummy = torch.randn(1, 3, 224, 224, device=device)
        with torch.inference_mode():
            for _ in range(8):
                _ = model_dev(dummy)
            if device.type == "mps":
                torch.mps.synchronize()
            t0 = time.perf_counter()
            for _ in range(runs):
                _ = model_dev(dummy)
            if device.type == "mps":
                torch.mps.synchronize()
            dt = (time.perf_counter() - t0) * 1000.0 / runs
        return round(float(dt), 2)
    except Exception:
        return None


def _eval_v4_checkpoint(
    ckpt_path: Path,
    test_records: list[dict[str, Any]],
    *,
    force_full_frame: bool = False,
) -> dict[str, Any]:
    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    arch = str(ckpt["architecture"])
    use_roi_ckpt = bool(ckpt.get("use_roi", True)) and not force_full_frame
    temp = float(ckpt.get("temperature", 1.0))
    conf_thr = float(ckpt.get("conf_threshold", 0.55))
    margin_thr = float(ckpt.get("margin_threshold", 0.15))

    model, _ = build_v4_model(arch=arch, num_classes=len(V4_CLASSES), pretrained=False)
    model.load_state_dict(ckpt["model_state_dict"])
    eval_tf = transforms.Compose([
        transforms.Resize((224, 224)),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])

    cpu_ms = _benchmark_latency(model, torch.device("cpu"))
    mps_ms = _benchmark_latency(model, torch.device("mps")) if torch.backends.mps.is_available() else None

    model.cpu()
    model.eval()
    class_to_idx = {c: i for i, c in enumerate(V4_CLASSES)}
    labels = np.array([class_to_idx[r["label"]] for r in test_records], dtype=np.int64)

    probs_list: list[np.ndarray] = []
    with torch.inference_mode():
        for i in range(0, len(test_records), 32):
            batch_recs = test_records[i : i + 32]
            tensors = []
            for rec in batch_recs:
                rel = rec["roi_path"] if (use_roi_ckpt and rec.get("roi_path")) else rec["full_frame_path"]
                with Image.open(resolve_repo_path(rel)) as im:
                    tensors.append(eval_tf(im.convert("RGB")))
            logits = model(torch.stack(tensors, dim=0))
            p = torch.softmax(logits / max(0.05, temp), dim=1).numpy()
            probs_list.append(p)

    probs = np.concatenate(probs_list, axis=0)
    preds = probs.argmax(axis=1)
    sorted_p = np.sort(probs, axis=1)
    confs = sorted_p[:, -1]
    margins = sorted_p[:, -1] - sorted_p[:, -2]
    in_scope = (confs >= conf_thr) & (margins >= margin_thr)

    acc = float(accuracy_score(labels, preds))
    macro_f1 = float(f1_score(labels, preds, average="macro", zero_division=0))
    weighted_f1 = float(f1_score(labels, preds, average="weighted", zero_division=0))
    pr, rc, f1c, sup = precision_recall_fscore_support(labels, preds, labels=list(range(len(V4_CLASSES))), zero_division=0)
    per_class = {
        cls: {
            "precision": round(float(pr[i]), 4),
            "recall": round(float(rc[i]), 4),
            "f1": round(float(f1c[i]), 4),
            "support": int(sup[i]),
        }
        for i, cls in enumerate(V4_CLASSES)
    }
    cm = confusion_matrix(labels, preds, labels=list(range(len(V4_CLASSES))))
    ece, brier, calib_bins = _compute_ece_and_brier(probs, labels)

    # Key domain/safety rates
    clean_idx = class_to_idx["CLEAN_ROAD"]
    clean_mask = labels == clean_idx
    clean_fp_raw = float((preds[clean_mask] != clean_idx).mean()) if clean_mask.any() else 0.0
    # Gated clean-road FP: predicted as a defect with in_scope=True
    clean_fp_gated = float(((preds != clean_idx) & in_scope)[clean_mask].mean()) if clean_mask.any() else 0.0

    sb_mask = np.array([bool(r.get("is_speed_breaker", False)) for r in test_records])
    sb_fp_raw = float((preds[sb_mask] != clean_idx).mean()) if sb_mask.any() else 0.0
    sb_fp_gated = float(((preds != clean_idx) & in_scope)[sb_mask].mean()) if sb_mask.any() else 0.0

    sel_acc = float(accuracy_score(labels[in_scope], preds[in_scope])) if in_scope.any() else 0.0

    # Per-source and lighting slices
    by_source: dict[str, dict[str, Any]] = {}
    for src in sorted({str(r["source_name"]) for r in test_records}):
        m = np.array([str(r["source_name"]) == src for r in test_records])
        by_source[src] = {
            "count": int(m.sum()),
            "accuracy": round(float(accuracy_score(labels[m], preds[m])), 4),
        }

    by_lighting: dict[str, dict[str, Any]] = {}
    for lt in sorted({str(r.get("lighting", "daylight")) for r in test_records}):
        m = np.array([str(r.get("lighting", "daylight")) == lt for r in test_records])
        by_lighting[lt] = {
            "count": int(m.sum()),
            "accuracy": round(float(accuracy_score(labels[m], preds[m])), 4),
        }

    return {
        "checkpoint": str(ckpt_path.name),
        "architecture": arch,
        "eval_input_mode": "ROI" if use_roi_ckpt else "FULL_FRAME",
        "size_mb": round(ckpt_path.stat().st_size / (1024 * 1024), 2),
        "cpu_latency_ms": cpu_ms,
        "mps_latency_ms": mps_ms,
        "temperature": temp,
        "conf_threshold": conf_thr,
        "margin_threshold": margin_thr,
        "accuracy": round(acc, 4),
        "macro_f1": round(macro_f1, 4),
        "weighted_f1": round(weighted_f1, 4),
        "ece": ece,
        "brier_score": brier,
        "oos_coverage": round(float(in_scope.mean()), 4),
        "selective_accuracy": round(sel_acc, 4),
        "clean_road_fp_rate_raw": round(clean_fp_raw, 4),
        "clean_road_fp_rate_gated": round(clean_fp_gated, 4),
        "speed_breaker_fp_rate_raw": round(sb_fp_raw, 4),
        "speed_breaker_fp_rate_gated": round(sb_fp_gated, 4),
        "per_class": per_class,
        "confusion_matrix": cm.tolist(),
        "calibration_bins": calib_bins,
        "by_source": by_source,
        "by_lighting": by_lighting,
        "_probs": probs,
        "_preds": preds,
        "_labels": labels,
        "_in_scope": in_scope,
    }


def _eval_legacy_v2_or_v3(
    ckpt_rel: str,
    label_name: str,
    test_records: list[dict[str, Any]],
) -> dict[str, Any]:
    ckpt_path = resolve_repo_path(ckpt_rel)
    if not ckpt_path.exists():
        return {"model": label_name, "available": False}

    clf = RoadIssueClassifier(checkpoint_path=ckpt_path, device="cpu", apply_oos_gating=True)
    four_mask = []
    four_y_true = []
    four_y_pred = []
    clean_fp_count = 0
    clean_total = 0
    sb_fp_count = 0
    sb_total = 0

    for rec in test_records:
        img_path = resolve_repo_path(rec.get("roi_path") or rec["full_frame_path"])
        t0 = time.perf_counter()
        res = clf.predict(img_path)
        is_defect_pred = (not res["out_of_scope"]) and (res["predicted_class"] != "OUT_OF_SCOPE")

        if rec["label"] == "CLEAN_ROAD":
            clean_total += 1
            if is_defect_pred:
                clean_fp_count += 1
            if rec.get("is_speed_breaker"):
                sb_total += 1
                if is_defect_pred:
                    sb_fp_count += 1
        elif rec["label"] in V4_TO_V2_LABEL:
            four_mask.append(True)
            four_y_true.append(V4_TO_V2_LABEL[rec["label"]])
            four_y_pred.append(res["raw_top_class"])

    acc_4 = float(accuracy_score(four_y_true, four_y_pred)) if four_y_true else 0.0
    f1_4 = float(f1_score(four_y_true, four_y_pred, average="macro", zero_division=0)) if four_y_true else 0.0

    return {
        "model": label_name,
        "available": True,
        "note": "Evaluated on comparable 4-defect subset + CLEAN_ROAD false-alarm rate (V2/V3 lack CLEAN_ROAD class, so any non-OOS prediction on CLEAN_ROAD is a false defect alert).",
        "four_defect_subset_count": len(four_y_true),
        "four_defect_accuracy": round(acc_4, 4),
        "four_defect_macro_f1": round(f1_4, 4),
        "clean_road_count": clean_total,
        "clean_road_fp_rate": round(clean_fp_count / max(1, clean_total), 4),
        "speed_breaker_count": sb_total,
        "speed_breaker_fp_rate": round(sb_fp_count / max(1, sb_total), 4),
    }


def _plot_reports(
    winner_res: dict[str, Any],
    all_v4_res: list[dict[str, Any]],
    v2_res: dict[str, Any],
    v3_res: dict[str, Any],
    test_records: list[dict[str, Any]],
    reports_dir: Path,
) -> None:
    reports_dir.mkdir(parents=True, exist_ok=True)

    # 1. Confusion Matrix
    cm = np.array(winner_res["confusion_matrix"])
    fig, ax = plt.subplots(figsize=(7.2, 6))
    im = ax.imshow(cm, cmap="Blues")
    ax.set_xticks(range(len(V4_CLASSES)))
    ax.set_yticks(range(len(V4_CLASSES)))
    ax.set_xticklabels(V4_CLASSES, rotation=28, ha="right", fontsize=8)
    ax.set_yticklabels(V4_CLASSES, fontsize=8)
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            ax.text(j, i, str(cm[i, j]), ha="center", va="center",
                    color="white" if cm[i, j] > cm.max() * 0.5 else "black", fontsize=9)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    ax.set_title(f"V4 Held-Out Confusion Matrix ({winner_res['architecture']})")
    fig.colorbar(im, ax=ax, shrink=0.8)
    fig.tight_layout()
    fig.savefig(reports_dir / "confusion_matrix_v4.png", dpi=150)
    plt.close(fig)

    # 2. V2 vs V3 vs V4 Clean-Road & Speed-Breaker FP Comparison
    fig, ax = plt.subplots(figsize=(8, 4.5))
    names = ["V2 Frozen", "V3 Experimental", f"V4 ({winner_res['architecture']})"]
    clean_fps = [
        v2_res.get("clean_road_fp_rate", 0.0) * 100.0,
        v3_res.get("clean_road_fp_rate", 0.0) * 100.0,
        winner_res["clean_road_fp_rate_raw"] * 100.0,
    ]
    sb_fps = [
        v2_res.get("speed_breaker_fp_rate", 0.0) * 100.0,
        v3_res.get("speed_breaker_fp_rate", 0.0) * 100.0,
        winner_res["speed_breaker_fp_rate_raw"] * 100.0,
    ]
    x = np.arange(len(names))
    w = 0.34
    ax.bar(x - w / 2, clean_fps, w, label="Clean-Road False Positive %", color="#2563eb")
    ax.bar(x + w / 2, sb_fps, w, label="Speed-Breaker False Positive %", color="#d97706")
    ax.set_xticks(x)
    ax.set_xticklabels(names)
    ax.set_ylabel("False Positive Rate (%)")
    ax.set_title("Clean-Road & Speed-Breaker False-Alarm Reduction (Fresh V4 Test Set)")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(reports_dir / "v2_v3_v4_comparison.png", dpi=150)
    plt.close(fig)

    # 3. Calibration Reliability Diagram
    bins = winner_res["calibration_bins"]
    if bins:
        fig, ax = plt.subplots(figsize=(5.5, 5))
        confs = [b["conf"] for b in bins]
        accs = [b["acc"] for b in bins]
        ax.plot([0, 1], [0, 1], "k--", alpha=0.5, label="Perfect Calibration")
        ax.plot(confs, accs, "o-", color="#059669", label=f"V4 (ECE={winner_res['ece']})")
        ax.set_xlabel("Mean Confidence")
        ax.set_ylabel("Empirical Accuracy")
        ax.set_title("V4 Confidence Reliability Diagram")
        ax.legend()
        ax.grid(alpha=0.3)
        fig.tight_layout()
        fig.savefig(reports_dir / "calibration_reliability_v4.png", dpi=150)
        plt.close(fig)

    # 4. Error Gallery (top mistakes + high-confidence clean-road / defect mistakes)
    preds = winner_res["_preds"]
    labels = winner_res["_labels"]
    probs = winner_res["_probs"]
    err_idx = np.where(preds != labels)[0]
    if len(err_idx) > 0:
        err_sorted = err_idx[np.argsort(-probs.max(axis=1)[err_idx])][:12]
        cols = 4
        rows = max(1, (len(err_sorted) + cols - 1) // cols)
        fig, axes = plt.subplots(rows, cols, figsize=(13, 3.2 * rows))
        axes_flat = np.atleast_1d(axes).ravel()
        for k, ax in enumerate(axes_flat):
            ax.axis("off")
            if k >= len(err_sorted):
                continue
            idx = int(err_sorted[k])
            rec = test_records[idx]
            rel = rec.get("roi_path") or rec["full_frame_path"]
            with Image.open(resolve_repo_path(rel)) as im:
                ax.imshow(im.convert("RGB"))
            t_lbl = V4_CLASSES[labels[idx]]
            p_lbl = V4_CLASSES[preds[idx]]
            p_conf = probs[idx].max()
            ax.set_title(f"True: {t_lbl}\nPred: {p_lbl} ({p_conf:.2f})", fontsize=8, color="#991b1b")
        fig.suptitle("V4 Held-Out Top Misclassifications", fontsize=11)
        fig.tight_layout()
        fig.savefig(reports_dir / "error_gallery_v4.png", dpi=140)
        plt.close(fig)


def run_v4_evaluation() -> dict[str, Any]:
    v4_dir = resolve_repo_path("models/classification/v4")
    reports_dir = v4_dir / "reports"
    manifest = json.loads((v4_dir / "V4_DATASET_MANIFEST.json").read_text(encoding="utf-8"))
    test_records = [r for r in manifest["records"] if r["split"] == "test"]
    if not test_records:
        raise RuntimeError("No held-out test records found in V4_DATASET_MANIFEST.json")

    train_sum = json.loads((v4_dir / "v4_training_summary.json").read_text(encoding="utf-8"))
    all_v4_results = []
    roi_ablation = None

    for exp in train_sum["experiments"]:
        ckpt_path = resolve_repo_path(exp["checkpoint_path"])
        res = _eval_v4_checkpoint(ckpt_path, test_records)
        all_v4_results.append(res)
        if exp["experiment"] == train_sum["selected_experiment"]:
            roi_ablation = _eval_v4_checkpoint(ckpt_path, test_records, force_full_frame=True)

    winner_name = Path(train_sum["selected_experiment"]).name + ".pt"
    winner_res = next(r for r in all_v4_results if r["checkpoint"] == winner_name)

    v2_res = _eval_legacy_v2_or_v3("models/classification/artifacts/v2/road_issue_classifier_v2.pt", "V2 Frozen", test_records)
    v3_res = _eval_legacy_v2_or_v3("models/classification/v3/artifacts/road_issue_classifier_v3_exp.pt", "V3 Experimental", test_records)

    _plot_reports(winner_res, all_v4_results, v2_res, v3_res, test_records, reports_dir)

    # Deployment Gates (conservative, production-safety-first)
    min_recall = min(v["recall"] for v in winner_res["per_class"].values())
    gates = {
        "macro_f1_ge_0_78": winner_res["macro_f1"] >= 0.78,
        "min_class_recall_ge_0_65": min_recall >= 0.65,
        "clean_road_fp_le_0_12": winner_res["clean_road_fp_rate_raw"] <= 0.12,
        "speed_breaker_fp_le_0_15": winner_res["speed_breaker_fp_rate_raw"] <= 0.15,
        "cpu_latency_le_50ms": (winner_res["cpu_latency_ms"] or 999.0) <= 50.0,
    }
    all_gates_pass = all(gates.values())
    decision = "PRODUCTION" if all_gates_pass else "EXPERIMENTAL"

    # Update artifact & status JSON honestly
    art_path = v4_dir / "artifacts/road_issue_classifier_v4.pt"
    ckpt = torch.load(art_path, map_location="cpu", weights_only=False)
    ckpt["deployment_status"] = decision
    torch.save(ckpt, art_path)

    now_iso = datetime.now(timezone.utc).isoformat()
    status_payload = {
        "model_version": "v4.0.0",
        "architecture": winner_res["architecture"],
        "taxonomy": "5_class_domain_generalized_v4",
        "deployment_status": decision,
        "last_evaluated_at": now_iso,
        "inference_latency_cpu_ms": winner_res["cpu_latency_ms"],
        "inference_latency_mps_ms": winner_res["mps_latency_ms"],
        "evaluation_summary": {
            "test_count": len(test_records),
            "accuracy": winner_res["accuracy"],
            "macro_f1": winner_res["macro_f1"],
            "clean_road_fp_rate": winner_res["clean_road_fp_rate_raw"],
            "speed_breaker_fp_rate": winner_res["speed_breaker_fp_rate_raw"],
            "gates": gates,
        },
    }
    save_json(status_payload, v4_dir / "artifacts/v4_model_status.json")

    def _strip_arr(d: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in d.items() if not k.startswith("_")}

    eval_out = {
        "evaluated_at": now_iso,
        "test_count": len(test_records),
        "winner": _strip_arr(winner_res),
        "roi_vs_fullframe_winner_eval": _strip_arr(roi_ablation) if roi_ablation else None,
        "all_v4_models": [_strip_arr(r) for r in all_v4_results],
        "v2_comparison": v2_res,
        "v3_comparison": v3_res,
        "deployment_gates": gates,
        "deployment_decision": decision,
    }
    save_json(eval_out, v4_dir / "V4_EVALUATION_RESULTS.json")
    _write_markdown_reports(v4_dir, train_sum, eval_out)
    print(f"V4 Evaluation Complete! Decision={decision}, Acc={winner_res['accuracy']}, Macro-F1={winner_res['macro_f1']}, CleanFP={winner_res['clean_road_fp_rate_raw']}")
    return eval_out


def _write_markdown_reports(v4_dir: Path, train_sum: dict[str, Any], eval_out: dict[str, Any]) -> None:
    w = eval_out["winner"]
    v2 = eval_out["v2_comparison"]
    v3 = eval_out["v3_comparison"]
    dec = eval_out["deployment_decision"]
    gates = eval_out["deployment_gates"]

    # 1. V4_TRAINING_REPORT.md
    tr_lines = [
        "# UrbanSense AI — V4 Training Report",
        "",
        f"- **Selected Model:** `{train_sum['selected_experiment']}` (`{w['architecture']}`)",
        f"- **Dataset:** Strictly fresh multi-source V4 (`0` RAD / legacy Kaggle files, group-split by source video / uploader).",
        "- **Experiments:** 4 ROI-trained architectures + 1 full-frame ablation (`mobilenet_v3_small`).",
        "",
        "| Experiment | Architecture | Input | Params | Size (MB) | Best Epoch | Val Macro-F1 | Val Clean-Road FP |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for e in train_sum["experiments"]:
        tr_lines.append(
            f"| `{e['experiment']}` | `{e['architecture']}` | {'ROI' if e['use_roi'] else 'Full-Frame'} | "
            f"{e['total_params']:,} | {e['size_mb']} | {e['best_epoch']} | **{e['best_val_macro_f1']}** | {e['best_val_clean_road_fp_rate']} |"
        )
    (v4_dir / "V4_TRAINING_REPORT.md").write_text("\n".join(tr_lines) + "\n", encoding="utf-8")

    # 2. V4_EVALUATION_REPORT.md
    ev_lines = [
        "# UrbanSense AI — V4 Independent Held-Out Evaluation Report",
        "",
        f"- **Test Samples:** `{eval_out['test_count']}` (held-out source videos & uploaders)",
        f"- **Winning Model:** `{w['architecture']}` (`{w['eval_input_mode']}`)",
        f"- **Accuracy:** **`{w['accuracy']*100:.2f}%`** | **Macro-F1:** **`{w['macro_f1']:.4f}`** | **Weighted-F1:** `{w['weighted_f1']:.4f}`",
        f"- **Calibration:** Temp=`{w['temperature']}`, ECE=`{w['ece']}`, Brier=`{w['brier_score']}`",
        f"- **Safety False-Positive Rates:** Clean-Road FP=`{w['clean_road_fp_rate_raw']*100:.2f}%` (gated `{w['clean_road_fp_rate_gated']*100:.2f}%`), Speed-Breaker FP=`{w['speed_breaker_fp_rate_raw']*100:.2f}%`",
        f"- **Runtime Latency:** CPU=`{w['cpu_latency_ms']} ms`, MPS=`{w['mps_latency_ms']} ms`, Size=`{w['size_mb']} MB`",
        "",
        "## Per-Class Performance",
        "",
        "| Class | Precision | Recall | F1-Score | Support |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for cls, st in w["per_class"].items():
        ev_lines.append(f"| `{cls}` | {st['precision']:.4f} | {st['recall']:.4f} | {st['f1']:.4f} | {st['support']} |")

    ev_lines.extend(["", "## Model & ROI Ablation Summary", "", "| Checkpoint | Mode | Acc | Macro-F1 | Clean FP | Speed-Breaker FP | CPU ms | Size MB |", "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |"])
    for m in eval_out["all_v4_models"]:
        ev_lines.append(
            f"| `{m['checkpoint']}` | {m['eval_input_mode']} | {m['accuracy']:.4f} | {m['macro_f1']:.4f} | "
            f"{m['clean_road_fp_rate_raw']:.4f} | {m['speed_breaker_fp_rate_raw']:.4f} | {m['cpu_latency_ms']} | {m['size_mb']} |"
        )
    if eval_out.get("roi_vs_fullframe_winner_eval"):
        rf = eval_out["roi_vs_fullframe_winner_eval"]
        ev_lines.append(
            f"| `{rf['checkpoint']}` (same weights, FF eval) | FULL_FRAME | {rf['accuracy']:.4f} | {rf['macro_f1']:.4f} | "
            f"{rf['clean_road_fp_rate_raw']:.4f} | {rf['speed_breaker_fp_rate_raw']:.4f} | {rf['cpu_latency_ms']} | {rf['size_mb']} |"
        )

    ev_lines.extend(["", "## Source & Lighting Breakdown", "", "| Slice | Count | Accuracy |", "| :--- | :---: | :---: |"])
    for k, v in w["by_source"].items():
        ev_lines.append(f"| Source: `{k}` | {v['count']} | {v['accuracy']:.4f} |")
    for k, v in w["by_lighting"].items():
        ev_lines.append(f"| Lighting: `{k}` | {v['count']} | {v['accuracy']:.4f} |")
    (v4_dir / "V4_EVALUATION_REPORT.md").write_text("\n".join(ev_lines) + "\n", encoding="utf-8")

    # 3. V2_VS_V3_VS_V4_COMPARISON.md
    cmp_lines = [
        "# V2 vs V3 vs V4 Honest Model Comparison",
        "",
        "> Note: V2 and V3 were trained on 4 defect classes without a `CLEAN_ROAD` class; their 4-class accuracies and Clean-Road False-Positive rates below are reported separately rather than conflating distinct taxonomies into one number.",
        "",
        "| Metric | V2 (Frozen Production Baseline) | V3 (Experimental) | V4 (`" + w["architecture"] + "`) |",
        "| :--- | :---: | :---: | :---: |",
        f"| Taxonomy | 4 classes (no clean-road class) | 4 classes (no clean-road class) | **5 classes (+ `CLEAN_ROAD` + `UNKNOWN`)** |",
        f"| Fresh 4-Defect Subset Accuracy | {v2.get('four_defect_accuracy', 'N/A')} | {v3.get('four_defect_accuracy', 'N/A')} | Measured inside 5-class test (`{w['accuracy']:.4f}` overall) |",
        f"| Clean-Road False-Positive Rate | {v2.get('clean_road_fp_rate', 'N/A')} | {v3.get('clean_road_fp_rate', 'N/A')} | **`{w['clean_road_fp_rate_raw']:.4f}`** (gated `{w['clean_road_fp_rate_gated']:.4f}`) |",
        f"| Speed-Breaker False-Positive Rate | {v2.get('speed_breaker_fp_rate', 'N/A')} | {v3.get('speed_breaker_fp_rate', 'N/A')} | **`{w['speed_breaker_fp_rate_raw']:.4f}`** |",
    ]
    (v4_dir / "V2_VS_V3_VS_V4_COMPARISON.md").write_text("\n".join(cmp_lines) + "\n", encoding="utf-8")

    # 4. V4_ERROR_ANALYSIS.md
    cm = np.array(w["confusion_matrix"])
    err_lines = [
        "# UrbanSense AI — V4 Error Analysis",
        "",
        f"Analyzed `{eval_out['test_count']}` held-out test images/ROIs (`v4/reports/error_gallery_v4.png`).",
        "",
        "## Key Confusion Pairs",
        "",
    ]
    pairs = []
    for i, t_cls in enumerate(V4_CLASSES):
        for j, p_cls in enumerate(V4_CLASSES):
            if i != j and cm[i, j] > 0:
                pairs.append((int(cm[i, j]), t_cls, p_cls))
    for cnt, t_cls, p_cls in sorted(pairs, reverse=True)[:10]:
        err_lines.append(f"- `{t_cls}` misclassified as `{p_cls}`: **{cnt}** sample(s)")
    err_lines.extend([
        "",
        "## Mitigations & Human-Review Safeguards",
        "- Confidence/margin gating (`OUT_OF_SCOPE`/`UNKNOWN`) catches ambiguous dusk, glare, and uncropped scenes (`OOS coverage`: `" + str(w["oos_coverage"]) + "`).",
        "- `ROAD_REGION_ROI` + `YOLO_ROI` prevents distant buildings/sky/vehicles from triggering false pavement defect alerts.",
    ])
    (v4_dir / "V4_ERROR_ANALYSIS.md").write_text("\n".join(err_lines) + "\n", encoding="utf-8")

    # 5. V4_DEPLOYMENT_DECISION.md
    dec_lines = [
        "# UrbanSense AI — V4 Deployment Decision",
        "",
        f"## Decision: **`{dec}`**",
        "",
        "V2 remains untouched (`road_issue_classifier_v2.pt`). V4 promotion requires passing ALL 5 automated safety & performance gates:",
        "",
        "| Gate | Requirement | Measured | Status |",
        "| :--- | :--- | :---: | :---: |",
        f"| Held-out Macro-F1 | >= 0.78 | `{w['macro_f1']:.4f}` | {'PASS' if gates['macro_f1_ge_0_78'] else 'FAIL'} |",
        f"| Worst Class Recall | >= 0.65 | `{min(v['recall'] for v in w['per_class'].values()):.4f}` | {'PASS' if gates['min_class_recall_ge_0_65'] else 'FAIL'} |",
        f"| Clean-Road False Positive | <= 0.12 | `{w['clean_road_fp_rate_raw']:.4f}` | {'PASS' if gates['clean_road_fp_le_0_12'] else 'FAIL'} |",
        f"| Speed-Breaker False Positive | <= 0.15 | `{w['speed_breaker_fp_rate_raw']:.4f}` | {'PASS' if gates['speed_breaker_fp_le_0_15'] else 'FAIL'} |",
        f"| CPU Edge Latency | <= 50.0 ms | `{w['cpu_latency_ms']} ms` | {'PASS' if gates['cpu_latency_le_50ms'] else 'FAIL'} |",
        "",
        "V4 deployment metadata has been written to `models/classification/v4/artifacts/v4_model_status.json` and reflected dynamically by FastAPI `/api/system/models` and Next.js `/system`.",
    ]
    (v4_dir / "V4_DEPLOYMENT_DECISION.md").write_text("\n".join(dec_lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    run_v4_evaluation()
