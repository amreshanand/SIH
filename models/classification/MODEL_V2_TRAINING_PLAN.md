# UrbanSense AI — Classification V2 Training Plan

**Date:** 2026-12-17  
**Prerequisite Gate:** **DO NOT START V2 TRAINING** until [DATASET_REMEDIATION_REPORT.md](file:///Users/amresh/Desktop/SIH/models/classification/DATASET_REMEDIATION_REPORT.md) and [TAXONOMY_PROPOSAL.md](file:///Users/amresh/Desktop/SIH/models/classification/TAXONOMY_PROPOSAL.md) are approved and human review of [HUMAN_REVIEW_MANIFEST.csv](file:///Users/amresh/Desktop/SIH/models/classification/HUMAN_REVIEW_MANIFEST.csv) is signed off.

---

## 1. Training Data Foundation (V2)

- **Source Manifest:** [DATASET_V2_MANIFEST.json](file:///Users/amresh/Desktop/SIH/models/classification/DATASET_V2_MANIFEST.json)
- **Canonical Group Sampling:** Train on **1 cleanest canonical image per `leakage_group`** (`958` train / `198` val / `199` test across the 4 clean classes) instead of `6.1×–6.6×` pre-augmented Roboflow duplicates, eliminating offline exposure/rotation artifact bias and letting PyTorch online augmentations generate fresh diversity every epoch.
- **External Zero-Shot Color Validation:** Evaluate the V2 model on the `174` untouched color Indian dashcam frames from `data/rad_dataset/` (`149` `RoadDamages`, `28` `SpeedBump`) to verify zero color-shortcut failure and low speed-bump false alarms.

---

## 2. Architecture Selection: MobileNetV3-Large vs. MobileNetV3-Small

| Criterion | MobileNetV3-Large (Primary V2) | MobileNetV3-Small (Lightweight V2) |
|---|---|---|
| Parameters / Size | 4.21M / 16.25 MB | 1.52M / 5.93 MB |
| CPU / MPS Latency | 4.19 ms / 1.81 ms | 2.41 ms / 1.47 ms |
| Recommendation | **Primary V2 candidate** for multi-label / fine-grained surface discrimination (`Damaged Road` vs `Pothole`) | **Co-trained comparison candidate**; promote to edge default if Macro-F1 gap after removing `Mixed` & speed bumps drops `< 0.015` |

---

## 3. Loss Function & Imbalance Handling

1. **Formulation (Pending Taxonomy Sign-off):**
   - **If 4-Class Clean Single-Label (V2 Step 1):** Smoothed `CrossEntropyLoss(weight=class_weights, label_smoothing=0.08)` with gentle inverse-frequency power `0.35`.
   - **If 4-Head Multi-Label (V2 Step 2 Target):** `BCEWithLogitsLoss(pos_weight=capped_pos_weights)` where `pos_weight` is capped at `[1.0, 4.0]` to prevent the `58`-FP over-triggering seen in V1 `exp_b`.
2. **Balanced Sampling:**
   - Use `WeightedRandomSampler(power=0.50)` (softer than V1's `0.75` + `0.25` loss weights) so minority classes (`Illegal Parking` `31` groups, `Damaged Road` `61` groups) appear reliably in every batch without causing overfitting in Epoch 1.

---

## 4. Two-Stage Fine-Tuning Schedule

| Stage | Epochs | Trainable Layers | Optimizer / LR | Goal |
|---|---:|---|---|---|
| **Stage 1: Head Warmup** | 4 epochs | `classifier.*` only (backbone frozen) | `AdamW(lr=1e-3, wd=1e-3)` | Stabilize randomly initialized classification head without distorting ImageNet filters |
| **Stage 2: Full Fine-Tune** | Up to 26 epochs (early stop `patience=6` on Val Macro-F1) | All layers (`dropout=0.35`) | `AdamW(lr_backbone=5e-5, lr_head=3e-4, wd=1e-3)` + `CosineAnnealingLR` | Gently adapt backbone features while preventing Epoch-1 overfitting |

---

## 5. Domain-Invariant Augmentation Pipeline (Online)

Because V1 proved `100%` of pavement images in `data/raw/` are grayscale while `99.6%` of road signs are color, V2 training transforms must neutralize the grayscale shortcut without destroying color signs:

1. `RandomResizedCrop(224, scale=(0.75, 1.0), ratio=(0.85, 1.15))`
2. `RandomHorizontalFlip(p=0.5)` *(Note: do **not** apply vertical flip or 90°/180° rotations)*
3. `RandomRotation(degrees=8)` *(gentle camera roll only; avoids black border artifacts)*
4. `RandomGrayscale(p=0.35)` *(applied uniformly across all classes to break the color-vs-grayscale domain shortcut)*
5. `ColorJitter(brightness=0.20, contrast=0.20, saturation=0.20, hue=0.04)`
6. `RandomErasing(p=0.15, scale=(0.02, 0.08))` *(lightweight occlusion robustness without destroying context)*
7. `Normalize(IMAGENET_MEAN, IMAGENET_STD)`

---

## 6. Calibration & Post-Training Acceptance Targets

### Post-Training Calibration (Fit strictly on `val`, never `test`)
- Fit **temperature scaling** (`T > 0` minimizing validation NLL) on validation logits to eliminate overconfident errors (`50/140` V1 errors had `>=80%` confidence).
- Tune `EdgeIssueClassifierAdapter` acceptance thresholds on `val` (target: `confidence >= 0.75` and `top1 - top2 margin >= 0.25` for auxiliary confirmation).

### V2 Acceptance & Per-Class Recall Targets (Held-Out Test Set)
| Class | V1 Test Recall | V2 Target Recall | V2 Target F1 |
|---|---:|---:|---:|
| **Broken Road Sign Issues** | 99.63% | `>= 98.0%` | `>= 0.98` |
| **Illegal Parking Issues** | 100.00% | `>= 90.0%` | `>= 0.90` |
| **Pothole Issues** | 86.64% | `>= 90.0%` | `>= 0.90` |
| **Damaged Road Issues** *(cleaned)* | 52.83% | `>= 80.0%` | `>= 0.80` |
| **Overall Macro-F1** | `0.7151` | — | **`>= 0.88` (4-class clean)** |

### External Color Domain Gate (`data/rad_dataset`)
- On the `149` external color `RoadDamages` frames: `>= 75%` combined pavement defect detection (`Pothole` or `Damaged Road`).
- On the `28` external `SpeedBump` frames: `< 15%` false-positive defect rate (verifying speed bumps are no longer confused with `Damaged Road`).

---

## 7. Next Action Required Before Execution
1. Review [HUMAN_REVIEW_MANIFEST.csv](file:///Users/amresh/Desktop/SIH/models/classification/HUMAN_REVIEW_MANIFEST.csv) and the visual galleries in [reports/remediation/](file:///Users/amresh/Desktop/SIH/models/classification/reports/remediation).
2. Approve V2 Taxonomy choice in [TAXONOMY_PROPOSAL.md](file:///Users/amresh/Desktop/SIH/models/classification/TAXONOMY_PROPOSAL.md) (4-Class Clean Baseline vs. 4-Head Multi-Label).
3. Optionally incorporate additional color bus-dashcam frames (`Illegal Parking` & `Damaged Road` from Indian roads) before running V2 training.
