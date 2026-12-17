"""Training & Calibration Pipeline for UrbanSense AI Classifier V4 (5-Class + ROI).

Strict invariants:
  - Reads ONLY models/classification/v4/V4_DATASET_MANIFEST.json
  - Asserts zero legacy paths (data/rad_dataset, data/raw, data/v2)
  - Asserts zero source-group or near-dup phash leakage across train/val/test
  - Uses Apple MPS with explicit CPU fallback notice if unsupported
  - Selects checkpoints by Validation Macro-F1 (tie-break clean-road FP rate)
  - Fits Temperature Scaling & OOS thresholds strictly on Validation logits
  - Initially marks exported V4 artifact as EXPERIMENTAL until evaluate_v4.py gates pass
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import time
from typing import Any

import numpy as np
from PIL import Image
from sklearn.metrics import accuracy_score, f1_score
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler
from torchvision import transforms

from models.classification.src.utils import resolve_repo_path, save_json, set_seed
from models.classification.v4.models_v4 import (
    V4_CLASSES,
    build_v4_model,
    get_v4_parameter_groups,
)

FORBIDDEN_PATH_TOKENS = ("rad_dataset", "data/raw", "data/v2")
IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]


def _verify_manifest_integrity(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    records = manifest.get("records", [])
    if not records:
        raise RuntimeError("V4 manifest has zero records.")

    split_groups: dict[str, set[str]] = {"train": set(), "val": set(), "test": set()}
    split_hashes: dict[str, set[str]] = {"train": set(), "val": set(), "test": set()}

    for rec in records:
        for pk in ("image_path", "roi_path", "full_frame_path"):
            val = str(rec.get(pk) or "")
            if any(tok in val for tok in FORBIDDEN_PATH_TOKENS):
                raise RuntimeError(f"Leakage/legacy dataset detected in V4 manifest path: {val}")
        sp = str(rec["split"])
        sg = str(rec["source_group"])
        dg = str(rec.get("dup_group") or rec["phash"])
        split_groups[sp].add(sg)
        split_hashes[sp].add(dg)

    for a, b in (("train", "val"), ("train", "test"), ("val", "test")):
        overlap_g = split_groups[a] & split_groups[b]
        overlap_h = split_hashes[a] & split_hashes[b]
        if overlap_g:
            raise RuntimeError(f"Source-group leakage between {a} and {b}: {list(overlap_g)[:5]}")
        if overlap_h:
            raise RuntimeError(f"Duplicate-group leakage between {a} and {b}: {list(overlap_h)[:5]}")

    return records


class V4Dataset(Dataset):
    def __init__(
        self,
        records: list[dict[str, Any]],
        transform: transforms.Compose,
        use_roi: bool = True,
    ) -> None:
        self.records = records
        self.transform = transform
        self.use_roi = use_roi
        self.class_to_idx = {c: i for i, c in enumerate(V4_CLASSES)}

    def __len__(self) -> int:
        return len(self.records)

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, int]:
        rec = self.records[idx]
        rel = rec["roi_path"] if (self.use_roi and rec.get("roi_path")) else rec["full_frame_path"]
        img_path = resolve_repo_path(rel)
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            tensor = self.transform(rgb)
        label_idx = self.class_to_idx[rec["label"]]
        return tensor, label_idx


def _select_training_device() -> tuple[torch.device, str | None]:
    if torch.backends.mps.is_available():
        return torch.device("mps"), None
    if torch.cuda.is_available():
        return torch.device("cuda"), "MPS unavailable; using CUDA."
    return torch.device("cpu"), "MPS and CUDA unavailable; falling back to CPU for V4 training."


def _get_transforms(img_size: int = 224) -> tuple[transforms.Compose, transforms.Compose]:
    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(img_size, scale=(0.78, 1.0), ratio=(0.85, 1.18)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomAffine(degrees=7, translate=(0.04, 0.04), scale=(0.94, 1.06)),
        transforms.ColorJitter(brightness=0.25, contrast=0.25, saturation=0.22, hue=0.04),
        transforms.RandomGrayscale(p=0.08),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])
    eval_tf = transforms.Compose([
        transforms.Resize((img_size, img_size)),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])
    return train_tf, eval_tf


def _fit_temperature_and_thresholds(
    val_logits: np.ndarray,
    val_labels: np.ndarray,
) -> dict[str, float]:
    """Fit scalar temperature on validation logits and select OOS conf/margin thresholds."""
    logits_t = torch.tensor(val_logits, dtype=torch.float32)
    labels_t = torch.tensor(val_labels, dtype=torch.long)

    best_t = 1.0
    best_nll = float("inf")
    ce = nn.CrossEntropyLoss()
    for t_cand in np.linspace(0.5, 3.0, 51):
        with torch.no_grad():
            nll = float(ce(logits_t / float(t_cand), labels_t).item())
        if nll < best_nll:
            best_nll = nll
            best_t = float(t_cand)

    probs = torch.softmax(logits_t / best_t, dim=1).numpy()
    top_idx = probs.argmax(axis=1)
    sorted_p = np.sort(probs, axis=1)
    confs = sorted_p[:, -1]
    margins = sorted_p[:, -1] - sorted_p[:, -2]

    # Select threshold maximizing selective Macro-F1 while maintaining >= 80% coverage
    best_conf = 0.50
    best_margin = 0.12
    best_score = -1.0
    for c_thr in (0.40, 0.45, 0.50, 0.55, 0.60, 0.65):
        for m_thr in (0.08, 0.12, 0.15, 0.20):
            keep = (confs >= c_thr) & (margins >= m_thr)
            cov = float(keep.mean())
            if cov < 0.78:
                continue
            sel_f1 = float(f1_score(val_labels[keep], top_idx[keep], average="macro", zero_division=0))
            score = sel_f1 + 0.15 * cov
            if score > best_score:
                best_score = score
                best_conf = float(c_thr)
                best_margin = float(m_thr)

    return {
        "temperature": round(best_t, 4),
        "val_nll_calibrated": round(best_nll, 5),
        "conf_threshold": best_conf,
        "margin_threshold": best_margin,
    }


def _evaluate_loader(
    model: nn.Module,
    loader: DataLoader,
    criterion: nn.Module,
    device: torch.device,
) -> tuple[float, float, float, float, np.ndarray, np.ndarray]:
    model.eval()
    total_loss = 0.0
    all_logits: list[np.ndarray] = []
    all_labels: list[np.ndarray] = []

    with torch.inference_mode():
        for x, y in loader:
            x_dev = x.to(device)
            y_dev = y.to(device)
            logits = model(x_dev)
            loss = criterion(logits, y_dev)
            total_loss += float(loss.item()) * len(y)
            all_logits.append(logits.detach().cpu().numpy())
            all_labels.append(y.numpy())

    logits_arr = np.concatenate(all_logits, axis=0)
    labels_arr = np.concatenate(all_labels, axis=0)
    preds = logits_arr.argmax(axis=1)
    mean_loss = total_loss / max(1, len(labels_arr))
    acc = float(accuracy_score(labels_arr, preds))
    macro_f1 = float(f1_score(labels_arr, preds, average="macro", zero_division=0))

    # Clean road FP rate: fraction of CLEAN_ROAD frames misclassified as any defect/other class
    clean_idx = V4_CLASSES.index("CLEAN_ROAD")
    clean_mask = labels_arr == clean_idx
    clean_fp = float((preds[clean_mask] != clean_idx).mean()) if clean_mask.any() else 0.0

    return mean_loss, acc, macro_f1, clean_fp, logits_arr, labels_arr


def train_single_experiment(
    exp_name: str,
    arch: str,
    records: list[dict[str, Any]],
    *,
    use_roi: bool = True,
    seed: int = 42,
    epochs_stage1: int = 4,
    epochs_stage2: int = 18,
    batch_size: int = 32,
    patience: int = 6,
) -> dict[str, Any]:
    set_seed(seed)
    device, fallback_msg = _select_training_device()
    if fallback_msg:
        print(f"[TrainV4:{exp_name}] NOTICE: {fallback_msg}")
    else:
        print(f"[TrainV4:{exp_name}] Training on device: {device.type.upper()} (use_roi={use_roi}, arch={arch})")

    train_recs = [r for r in records if r["split"] == "train"]
    val_recs = [r for r in records if r["split"] == "val"]

    train_tf, eval_tf = _get_transforms(224)
    train_ds = V4Dataset(train_recs, train_tf, use_roi=use_roi)
    val_ds = V4Dataset(val_recs, eval_tf, use_roi=use_roi)

    class_counts = np.zeros(len(V4_CLASSES), dtype=np.float64)
    for r in train_recs:
        class_counts[train_ds.class_to_idx[r["label"]]] += 1.0

    # Smooth inverse-sqrt weighting + WeightedRandomSampler to prevent minority starvation
    inv_sqrt = 1.0 / np.sqrt(np.maximum(class_counts, 1.0))
    class_weights = torch.tensor(inv_sqrt / inv_sqrt.mean(), dtype=torch.float32)

    sample_weights = [
        float(1.0 / max(1.0, class_counts[train_ds.class_to_idx[r["label"]]]))
        for r in train_recs
    ]
    sampler = WeightedRandomSampler(sample_weights, num_samples=len(train_recs), replacement=True)

    train_loader = DataLoader(train_ds, batch_size=batch_size, sampler=sampler, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=0)

    model, model_meta = build_v4_model(arch=arch, num_classes=len(V4_CLASSES), pretrained=True, dropout=0.30)
    model.to(device)
    criterion = nn.CrossEntropyLoss(weight=class_weights.to(device), label_smoothing=0.04)

    ckpt_dir = resolve_repo_path("models/classification/v4/checkpoints")
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    best_ckpt_path = ckpt_dir / f"{exp_name}.pt"

    history: list[dict[str, Any]] = []
    best_val_f1 = -1.0
    best_clean_fp = 1.0
    best_epoch = 0
    best_val_logits: np.ndarray | None = None
    best_val_labels: np.ndarray | None = None
    epochs_no_improve = 0

    def _run_epoch(ep: int, stage: int, optimizer: optim.Optimizer) -> dict[str, Any]:
        nonlocal best_val_f1, best_clean_fp, best_epoch, best_val_logits, best_val_labels, epochs_no_improve, device
        t0 = time.perf_counter()
        model.train()
        running_loss = 0.0
        correct = 0
        seen = 0

        for x, y in train_loader:
            optimizer.zero_grad(set_to_none=True)
            try:
                logits = model(x.to(device))
                loss = criterion(logits, y.to(device))
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
                optimizer.step()
            except RuntimeError as exc:
                if device.type == "mps":
                    print(f"[TrainV4:{exp_name}] MPS op fallback to CPU: {exc}")
                    device = torch.device("cpu")
                    model.to(device)
                    criterion_cpu = nn.CrossEntropyLoss(weight=class_weights.to(device), label_smoothing=0.04)
                    logits = model(x.to(device))
                    loss = criterion_cpu(logits, y.to(device))
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
                    optimizer.step()
                else:
                    raise
            bs = len(y)
            running_loss += float(loss.item()) * bs
            correct += int((logits.detach().cpu().argmax(dim=1) == y).sum().item())
            seen += bs

        val_crit = nn.CrossEntropyLoss(weight=class_weights.to(device), label_smoothing=0.04)
        val_loss, val_acc, val_f1, val_clean_fp, v_logits, v_labels = _evaluate_loader(
            model, val_loader, val_crit, device
        )
        dt = time.perf_counter() - t0
        rec = {
            "epoch": ep,
            "stage": stage,
            "train_loss": round(running_loss / max(1, seen), 4),
            "train_acc": round(correct / max(1, seen), 4),
            "val_loss": round(val_loss, 4),
            "val_acc": round(val_acc, 4),
            "val_macro_f1": round(val_f1, 4),
            "val_clean_road_fp_rate": round(val_clean_fp, 4),
            "lr": optimizer.param_groups[0]["lr"],
            "duration_sec": round(dt, 2),
        }
        history.append(rec)

        improved = (val_f1 > best_val_f1 + 1e-4) or (
            abs(val_f1 - best_val_f1) <= 1e-4 and val_clean_fp < best_clean_fp
        )
        if improved:
            best_val_f1 = val_f1
            best_clean_fp = val_clean_fp
            best_epoch = ep
            best_val_logits = v_logits.copy()
            best_val_labels = v_labels.copy()
            epochs_no_improve = 0
            torch.save({
                "model_state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
                "architecture": arch,
                "experiment_name": exp_name,
                "use_roi": use_roi,
                "class_names": list(V4_CLASSES),
                "image_size": 224,
                "normalize_mean": IMAGENET_MEAN,
                "normalize_std": IMAGENET_STD,
                "best_epoch": ep,
                "best_val_macro_f1": round(val_f1, 4),
                "best_val_clean_road_fp_rate": round(val_clean_fp, 4),
                "model_meta": model_meta,
            }, best_ckpt_path)
        else:
            epochs_no_improve += 1

        print(
            f"  [{exp_name}] Ep {ep:02d} (S{stage}) | "
            f"tr_loss={rec['train_loss']:.4f} val_loss={rec['val_loss']:.4f} "
            f"val_acc={rec['val_acc']:.4f} val_F1={rec['val_macro_f1']:.4f} "
            f"cleanFP={rec['val_clean_road_fp_rate']:.3f} ({dt:.1f}s)"
        )
        return rec

    # Stage 1: freeze backbone, warm up classifier head
    head_prefix = model_meta["head_prefix"]
    for name, p in model.named_parameters():
        p.requires_grad = name.startswith(head_prefix)
    opt1 = optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=1e-3, weight_decay=1e-4)
    ep_num = 0
    for _ in range(epochs_stage1):
        ep_num += 1
        _run_epoch(ep_num, 1, opt1)

    # Stage 2: unfreeze full network with differential learning rates + cosine schedule
    for p in model.parameters():
        p.requires_grad = True
    epochs_no_improve = 0
    param_groups = get_v4_parameter_groups(model, head_prefix=head_prefix, lr_backbone=1.5e-4, lr_head=5e-4)
    opt2 = optim.AdamW(param_groups, weight_decay=1e-4)
    sched = optim.lr_scheduler.CosineAnnealingLR(opt2, T_max=max(1, epochs_stage2), eta_min=1e-6)
    for _ in range(epochs_stage2):
        ep_num += 1
        _run_epoch(ep_num, 2, opt2)
        sched.step()
        if epochs_no_improve >= patience:
            print(f"  [{exp_name}] Early stopping at epoch {ep_num} (best={best_epoch}, F1={best_val_f1:.4f})")
            break

    assert best_val_logits is not None and best_val_labels is not None
    calib = _fit_temperature_and_thresholds(best_val_logits, best_val_labels)

    # Patch calibration parameters into checkpoint
    ckpt_data = torch.load(best_ckpt_path, map_location="cpu", weights_only=False)
    ckpt_data.update({
        "model_name": "UrbanSense Road-Issue Classifier V4",
        "model_version": "v4.0.0",
        "taxonomy": "5_class_domain_generalized_v4",
        "temperature": calib["temperature"],
        "conf_threshold": calib["conf_threshold"],
        "margin_threshold": calib["margin_threshold"],
        "deployment_status": "EXPERIMENTAL",
        "domain_evaluation_status": "FRESH_MULTI_SOURCE_V4",
        "training_config": {
            "seed": seed,
            "epochs_stage1": epochs_stage1,
            "epochs_stage2": epochs_stage2,
            "batch_size": batch_size,
            "patience": patience,
            "use_roi": use_roi,
            "device_used": device.type,
        },
        "history": history,
    })
    torch.save(ckpt_data, best_ckpt_path)

    return {
        "experiment": exp_name,
        "architecture": arch,
        "use_roi": use_roi,
        "total_params": model_meta["total_params"],
        "checkpoint_path": str(best_ckpt_path.relative_to(resolve_repo_path("."))),
        "size_mb": round(best_ckpt_path.stat().st_size / (1024 * 1024), 2),
        "best_epoch": best_epoch,
        "best_val_macro_f1": round(best_val_f1, 4),
        "best_val_clean_road_fp_rate": round(best_clean_fp, 4),
        "calibration": calib,
        "device_used": device.type,
        "history": history,
    }


def run_all_v4_experiments(manifest_path: str = "models/classification/v4/V4_DATASET_MANIFEST.json") -> dict[str, Any]:
    mfile = resolve_repo_path(manifest_path)
    manifest = json.loads(mfile.read_text(encoding="utf-8"))
    records = _verify_manifest_integrity(manifest)

    specs = [
        ("v4_exp1_mobilenet_v3_small_roi", "mobilenet_v3_small", True),
        ("v4_exp2_mobilenet_v3_large_roi", "mobilenet_v3_large", True),
        ("v4_exp3_efficientnet_b0_roi", "efficientnet_b0", True),
        ("v4_exp4_resnet18_roi", "resnet18", True),
        ("v4_exp5_mobilenet_v3_small_fullframe", "mobilenet_v3_small", False),
    ]

    results = []
    for exp_name, arch, use_roi in specs:
        res = train_single_experiment(exp_name=exp_name, arch=arch, records=records, use_roi=use_roi)
        results.append(res)

    # Select best ROI-enabled candidate by Val Macro-F1 (tie-break: lowest clean-road FP rate)
    roi_cands = [r for r in results if r["use_roi"]]
    best = sorted(roi_cands, key=lambda r: (r["best_val_macro_f1"], -r["best_val_clean_road_fp_rate"]), reverse=True)[0]

    art_dir = resolve_repo_path("models/classification/v4/artifacts")
    art_dir.mkdir(parents=True, exist_ok=True)
    best_src = resolve_repo_path(best["checkpoint_path"])
    final_art = art_dir / "road_issue_classifier_v4.pt"
    ckpt = torch.load(best_src, map_location="cpu", weights_only=False)
    torch.save(ckpt, final_art)

    summary = {
        "selected_experiment": best["experiment"],
        "selected_architecture": best["architecture"],
        "final_artifact": str(final_art.relative_to(resolve_repo_path("."))),
        "experiments": [{k: v for k, v in r.items() if k != "history"} for r in results],
    }
    save_json(summary, resolve_repo_path("models/classification/v4/v4_training_summary.json"))
    save_json({"experiments": results}, resolve_repo_path("models/classification/v4/v4_training_histories.json"))
    print(f"V4 Training Complete! Selected winner: {best['experiment']} (Val F1={best['best_val_macro_f1']})")
    return summary


if __name__ == "__main__":
    run_all_v4_experiments()
