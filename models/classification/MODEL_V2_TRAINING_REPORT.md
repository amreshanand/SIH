# UrbanSense AI — Road-Issue Classifier V2 Training & Evaluation Report

> **Version:** `v2.0.0` (Approved Option A — Clean 4-Class Baseline)  
> **Training Script:** [train_v2.py](file:///Users/amresh/Desktop/SIH/models/classification/train_v2.py) / [src/train_v2.py](file:///Users/amresh/Desktop/SIH/models/classification/src/train_v2.py)  
> **Evaluation Script:** [evaluate_v2.py](file:///Users/amresh/Desktop/SIH/models/classification/evaluate_v2.py) / [src/evaluate_v2.py](file:///Users/amresh/Desktop/SIH/models/classification/src/evaluate_v2.py)  
> **Dataset Manifest:** [DATASET_V2_MANIFEST.json](file:///Users/amresh/Desktop/SIH/models/classification/DATASET_V2_MANIFEST.json)  
> **Primary Artifact:** [road_issue_classifier_v2.pt](file:///Users/amresh/Desktop/SIH/models/classification/artifacts/v2/road_issue_classifier_v2.pt)

---

## 1. Executive Summary

Following the V1 error analysis ([MODEL_ERROR_ANALYSIS.md](file:///Users/amresh/Desktop/SIH/models/classification/MODEL_ERROR_ANALYSIS.md)) and dataset forensics ([DATASET_REMEDIATION_REPORT.md](file:///Users/amresh/Desktop/SIH/models/classification/DATASET_REMEDIATION_REPORT.md)), Option A (the clean 4-class classification baseline) was trained and evaluated without touching raw images (`models/classification/data/raw/`).

- **Selected Model:** `v2_mobilenetv3_large` (`mobilenet_v3_large`, `IMAGENET1K_V2`, best epoch `17` of `23`, temperature `T = 0.5861`).
- **Validation Performance (Model Selection Split, `n = 198` canonical groups):** `97.98%` accuracy, `0.9383` Macro-F1, `0.9778` Weighted-F1.
- **Held-Out Frozen Test Set (`n = 199` canonical groups, zero group overlap):** `95.98%` Top-1 accuracy, `0.8638` Macro-F1, `0.9507` Weighted-F1.
- **Calibration & Out-of-Scope Gating:** Temperature scaling (`T = 0.5861`) reduced Validation NLL from `0.1977` to `0.1257` and Test ECE from `0.1046` to `0.0278`. With recommended confidence (`0.55`) and margin (`0.15`) gates, in-scope test coverage is `98.99%` with `96.45%` accuracy.
- **Zero-Shot External Validation (`174` color Indian dashcam frames, `data/rad_dataset`):** Exposed the severe grayscale-vs-color domain shortcut (`16.44%` raw pavement recall on `146` `RoadDamages` frames; `119/146` predicted as `Illegal Parking Issues`), while rejecting `25.29%` of dashcam frames as out-of-scope (`0.0%` gated pavement false-positive rate on `25` `SpeedBump`-only frames).

---

## 2. Dataset V2 Composition & Leakage Controls

V2 operates strictly over deduplicated canonical perceptual/prefix source groups derived from [DATASET_V2_MANIFEST.json](file:///Users/amresh/Desktop/SIH/models/classification/DATASET_V2_MANIFEST.json):

| Class | Total Canonical Groups | Train | Validation | Test | Excluded Contamination |
| :--- | :---: | :---: | :---: | :---: | :--- |
| Broken Road Sign Issues | 682 | 484 | 101 | 97 | — |
| Pothole Issues | 546 | 382 | 79 | 85 | — |
| Damaged Road Issues | 84 | 61 | 11 | 12 | 26 speed-bump groups quarantined |
| Illegal Parking Issues | 43 | 31 | 7 | 5 | — |
| *Mixed Issues (Quarantined)* | — | — | — | — | All 29 groups excluded under Option A |
| **Total Clean 4-Class Pool** | **1,355** | **958** | **198** | **199** | **Zero train/val/test group overlap** |

- **Leakage Verification:** `train_val = 0`, `train_test = 0`, `val_test = 0`.
- **Objective Quality Filters Prior to Canonical Selection:** Excluded baked-in blackout (`281`), washout (`97`), and severe rotation-border (`2,147`) augmented duplicates from the `6,113` V1 raw pool before selecting one clean representative per canonical source group (`1,355` total).

---

## 3. Training Methodology & Model Comparison

Both architectures were trained on Apple MPS (`seed = 42`, `image_size = 224`, `batch_size = 32`) using a **two-stage fine-tuning schedule** ([src/train_v2.py](file:///Users/amresh/Desktop/SIH/models/classification/src/train_v2.py)):
1. **Stage 1 (Epochs 1–4):** Frozen backbone, classification head trained (`lr_head = 1e-3`).
2. **Stage 2 (Epochs 5–30, early stopping on Validation Macro-F1):** Full backbone unfrozen (`lr_backbone = 1e-4`), weighted sampling / class-weighted `CrossEntropyLoss`, conservative geometry-preserving augmentations (random resized crop, small rotation, subtle color jitter — avoiding extreme warping of road signs).

### Validation & Footprint Comparison

| Metric | `v2_mobilenetv3_large` (Selected) | `v2_mobilenetv3_small` |
| :--- | :---: | :---: |
| Pretrained Weights | `IMAGENET1K_V2` | `IMAGENET1K_V1` |
| Best Epoch / Epochs Run | 17 / 23 | 10 / 16 |
| Parameters | 4,207,156 | 1,521,956 |
| Checkpoint Size | 16.24 MB | 5.93 MB |
| Validation Accuracy (`n=198`) | **97.98%** | 97.47% |
| Validation Macro-F1 (`n=198`) | **0.9383** | 0.9229 |
| Validation Weighted-F1 (`n=198`) | **0.9778** | 0.9755 |
| Validation Macro-Recall | 0.9091 | **0.9451** |
| Calibrated Temperature (`T`) | 0.5861 | 0.5434 |
| Val NLL (Before → After) | 0.1977 → 0.1257 | 0.2078 → 0.1211 |
| Latency (MPS / CPU, batch=1) | 1.88 ms / 4.30 ms | **1.50 ms / 2.45 ms** |

**Selection Rationale:** `v2_mobilenetv3_large` achieved higher Validation Macro-F1 (`0.9383` vs `0.9229`), `100%` validation precision/recall/F1 on `Illegal Parking Issues` (vs `0.8235` F1 on Small), and `1.88 ms` MPS / `4.30 ms` CPU single-image latency well within Edge latency budgets.

---

## 4. Frozen Held-Out Test Set Evaluation (`n = 199`)

Measured via [MODEL_V2_EVALUATION.json](file:///Users/amresh/Desktop/SIH/models/classification/MODEL_V2_EVALUATION.json):

| Class | Precision | Recall | F1-Score | Average Precision | Support | TP / FP / FN |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Broken Road Sign Issues | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 97 | 97 / 0 / 0 |
| Damaged Road Issues | 1.0000 | 0.3333 | 0.5000 | 0.5082 | 12 | 4 / 0 / 8 |
| Illegal Parking Issues | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 5 | 5 / 0 / 0 |
| Pothole Issues | 0.9140 | 1.0000 | 0.9551 | 0.9635 | 85 | 85 / 8 / 0 |
| **Overall (`n = 199`)** | **0.9785 (macro)** | **0.8333 (macro)** | **0.8638 (macro)** | — | **199** | **191 / 8 errors** |

- **Weighted-F1:** `0.9507`
- **Test ECE:** `0.1046` (uncalibrated) → `0.0278` (temperature-scaled, `T = 0.5861`)
- **Out-of-Scope Gated Metrics (`conf >= 0.55`, `margin >= 0.15`):** Coverage `98.99%` (`197 / 199`), In-Scope Accuracy `96.45%`.

### Explicit Non-Equivalence Notice: V1 vs V2

> [!IMPORTANT]
> **V1 (`84.93%` accuracy, Macro-F1 `0.7151`, `n = 929` across 5 classes) and V2 (`95.98%` accuracy, Macro-F1 `0.8638`, `n = 199` canonical groups across 4 classes) are NOT directly comparable via headline accuracy.**
> V1 evaluated `929` augmented images including duplicate variants, `Mixed Issues`, and speed-bump-contaminated `Damaged Road` groups. V2 removes label-ambiguous `Mixed Issues` and speed-bump noise and evaluates strictly one canonical representative per source group (`n = 199`).

---

## 5. Generated Visual Reports

All evaluation plots are saved under `models/classification/reports/v2/`:
- [v2_training_curves.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/v2/v2_training_curves.png)
- [v2_confusion_matrix.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/v2/v2_confusion_matrix.png)
- [v2_per_class_performance.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/v2/v2_per_class_performance.png)
- [v2_pr_curves.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/v2/v2_pr_curves.png)
- [v2_calibration_reliability.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/v2/v2_calibration_reliability.png)
- [v2_error_gallery.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/v2/v2_error_gallery.png)
- [v2_external_rad_validation.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/v2/v2_external_rad_validation.png)
