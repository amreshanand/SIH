# UrbanSense AI — Post-Training Error Analysis (`MobileNetV3-Large`, Balanced)

**Date:** 2026-12-17  
**Analyzed Artifact:** [road_issue_classifier.pt](file:///Users/amresh/Desktop/SIH/models/classification/artifacts/road_issue_classifier.pt) (`exp_b_mobilenetv3_large_balanced`, Epoch 1)  
**Source Reports:** [evaluation_report.json](file:///Users/amresh/Desktop/SIH/models/classification/reports/evaluation_report.json), [experiment_comparison.json](file:///Users/amresh/Desktop/SIH/models/classification/reports/experiment_comparison.json), [error_analysis_summary.json](file:///Users/amresh/Desktop/SIH/models/classification/reports/error_analysis/error_analysis_summary.json)  
**Constraint Compliance:** Read-only post-hoc evaluation on the frozen held-out test set (`n = 929`, `210` leakage-free groups). No retraining or test-set tuning performed.

---

## 1. Executive Summary

- **Held-Out Test Metrics (`n = 929`):**
  - **Top-1 Accuracy:** `84.93%` (`789` correct, `140` errors)
  - **Macro Precision / Recall / F1:** `0.7222` / `0.7226` / `0.7151`
  - **Weighted F1:** `0.8605`
- **Primary Finding:** The `13.42` percentage-point gap between Weighted-F1 (`0.8605`) and Macro-F1 (`0.7151`) is driven almost entirely by **two structural factors**:
  1. **Severe semantic overlap & label ambiguity** among the three pavement-surface classes (`Pothole Issues`, `Damaged Road Issues`, `Mixed Issues`), which account for **`138 / 140` (`98.57%`)** of all test errors.
  2. **Extreme Roboflow offline augmentation inflation + grayscale domain split** in the raw Kaggle dataset (`Mixed Issues` has only `29` unique source images across the entire dataset — `5` in test — while `100%` of pavement-defect source groups are grayscale vs. `0.4%` for `Broken Road Sign` and `23.3%` for `Illegal Parking`).

---

## 2. Confusion Matrix & Per-Class Performance

### Held-Out Test Confusion Matrix (`n = 929`)
Rows = True Class, Columns = Predicted Class:

| True \ Predicted | Broken Road Sign | Damaged Road | Illegal Parking | Mixed | Pothole | Support |
|---|---:|---:|---:|---:|---:|---:|
| **Broken Road Sign Issues** | **268** | 0 | 1 | 0 | 0 | 269 |
| **Damaged Road Issues** | 0 | **56** | 0 | 16 | 34 | 106 |
| **Illegal Parking Issues** | 0 | 0 | **18** | 0 | 0 | 18 |
| **Mixed Issues** | 1 | 0 | 0 | **6** | 20 | 27 |
| **Pothole Issues** | 0 | 26 | 0 | 42 | **441** | 509 |

### Class-Wise TP, FP, FN, Error Rates & F1

| Class | Support | TP | FP | FN | TN | Precision | Recall | F1-Score | FPR | FNR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Broken Road Sign Issues** | 269 | 268 | 1 | 1 | 659 | 0.9963 | 0.9963 | **0.9963** | 0.15% | 0.37% |
| **Illegal Parking Issues** | 18 | 18 | 1 | 0 | 910 | 0.9474 | 1.0000 | **0.9730** | 0.11% | 0.00% |
| **Pothole Issues** | 509 | 441 | 54 | 68 | 366 | 0.8909 | 0.8664 | **0.8785** | 12.86% | 13.36% |
| **Damaged Road Issues** | 106 | 56 | 26 | 50 | 797 | 0.6829 | 0.5283 | **0.5957** | 3.16% | 47.17% |
| **Mixed Issues** | 27 | 6 | 58 | 21 | 844 | 0.0938 | 0.2222 | **0.1319** | 6.43% | 77.78% |

Visual reference: [fp_fn_breakdown.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/error_analysis/fp_fn_breakdown.png) and [confusion_matrix.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/confusion_matrix.png).

---

## 3. Three Weakest Classes

Ranked from weakest to strongest by Test F1-Score:

1. **`Mixed Issues` (`F1 = 0.1319`, Precision `9.38%`, Recall `22.22%`):**
   - **False Negatives (`21 / 27`, FNR `77.78%`):** `20` misclassified as `Pothole Issues`, `1` as `Broken Road Sign Issues`.
   - **False Positives (`58`):** `42` `Pothole Issues` and `16` `Damaged Road Issues` were misrouted into `Mixed Issues`. Because `WeightedRandomSampler` oversampled `Mixed Issues`'s `20` training groups while `exp_b` stopped at Epoch 1, the classifier draws an overly broad boundary around `Mixed Issues`, creating `58` false alarms for only `6` true positives.
2. **`Damaged Road Issues` (`F1 = 0.5957`, Precision `68.29%`, Recall `52.83%`):**
   - **False Negatives (`50 / 106`, FNR `47.17%`):** `34` misclassified as `Pothole Issues` (`32.08%` of the class) and `16` as `Mixed Issues` (`15.09%`).
   - **False Positives (`26`):** All `26` came from `Pothole Issues`.
3. **`Pothole Issues` (`F1 = 0.8785`, Precision `89.09%`, Recall `86.64%`):**
   - Strong overall, yet accounts for the largest **absolute** error counts (`68` FN, `54` FP) due to large test support (`509`): `42` predicted as `Mixed`, `26` as `Damaged Road`, while absorbing `34` `Damaged Road` and `20` `Mixed` samples as FPs.

---

## 4. Misclassification Patterns & Confidence Calibration

### Ranked Confusion Pairs (`140` Total Errors)
| Rank | True Class | Predicted Class | Count | % of All Errors | % of True Class |
|---|---|---|---:|---:|---:|
| 1 | `Pothole Issues` | `Mixed Issues` | 42 | 30.00% | 8.25% |
| 2 | `Damaged Road Issues` | `Pothole Issues` | 34 | 24.29% | 32.08% |
| 3 | `Pothole Issues` | `Damaged Road Issues` | 26 | 18.57% | 5.11% |
| 4 | `Mixed Issues` | `Pothole Issues` | 20 | 14.29% | 74.07% |
| 5 | `Damaged Road Issues` | `Mixed Issues` | 16 | 11.43% | 15.09% |
| 6 | `Broken Road Sign Issues` | `Illegal Parking Issues` | 1 | 0.71% | 0.37% |
| 7 | `Mixed Issues` | `Broken Road Sign Issues` | 1 | 0.71% | 3.70% |

### Confidence, Margin & Group-Correlation Patterns
- **Confidence Calibration ([confidence_calibration_errors.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/error_analysis/confidence_calibration_errors.png)):**
  - Correct predictions (`n = 789`): mean confidence **`87.21%`**, median **`93.25%`**, mean top-1/top-2 margin **`0.7986`**.
  - Misclassified predictions (`n = 140`): mean confidence **`71.22%`**, median **`71.86%`**, mean margin **`0.5249`**.
  - **Overconfident Errors:** `74 / 140` (`52.9%`) errors have confidence `>= 70%`, and `50 / 140` (`35.7%`) have confidence `>= 80%` — indicating genuine visual/label overlap rather than mere uncertainty.
  - **Top-2 Recovery:** In **`101 / 140` (`72.1%`)** errors, the true label was the model's **2nd highest probability** (meaning the semantic ambiguity is mostly binary per sample: `Pothole` vs `Damaged Road`, or `Pothole` vs `Mixed`).
- **Source-Group Failure Clustering:**
  - Errors cascade across Roboflow augmented variants of the same original photo: e.g., `GRP-1172` (`9/9` copies predicted `Mixed` instead of `Pothole`), `GRP-0717` (`9/9` copies `Damaged Road -> Pothole`), `GRP-0716` (`7/7` copies `Damaged Road -> Mixed`), `GRP-0853` (`7/7` copies `Mixed -> Pothole`).
  - Group-level accuracy per class: `Broken Road Sign` **`99.66%`** (`98/99` groups 100% correct), `Illegal Parking` **`100.0%`** (`5/5`), `Pothole` **`85.52%`** (`58/85`), `Damaged Road` **`54.17%`** (`8/16` 100% correct, `7/16` 0% correct), `Mixed` **`24.76%`** (`0/5` 100% correct, `2/5` 0% correct).

---

## 5. Visual Gallery Inspection

All galleries saved under [models/classification/reports/error_analysis/](file:///Users/amresh/Desktop/SIH/models/classification/reports/error_analysis):
- **Representative Correct Predictions:** [gallery_correct_predictions.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/error_analysis/gallery_correct_predictions.png)
- **Representative Misclassified Samples:** [gallery_misclassified_errors.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/error_analysis/gallery_misclassified_errors.png)
- **Ambiguity Deep-Dive (`Damaged Road ↔ Pothole ↔ Mixed`):** [ambiguity_damaged_mixed_pothole.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/error_analysis/ambiguity_damaged_mixed_pothole.png)

### Direct Visual Findings from Galleries
1. **Baked-in Roboflow Offline Augmentations in Raw Data:**
   - Pavement classes in `data/raw/` already contain extreme offline transforms: `90°/270°` sideways/upside-down rotations with black border triangles (`GRP-0698`, `GRP-1343`, `GRP-0857`), blown-out overexposure (`GRP-1172`, `GRP-1070`), near-black underexposure (`GRP-0698`, `GRP-0703`), and stock-photo watermarks (`shutterstock` on `GRP-1015`, `alamy` on `Damaged Road -> Pothole`).
   - Adding further random rotation (`±12°`) and brightness/contrast jitter on top of already extreme crops compounds distortion.
2. **Heterogeneous Concepts Inside `Damaged Road Issues`:**
   - `gallery_correct_predictions.png` shows `GRP-0738` (a black/yellow **speed bump** rotated 90°) and `GRP-0758` (**painted white chevron road markings**), both predicted as `Damaged Road` with `99.8%` and `99.5%` confidence — whereas cracked-asphalt and pothole-adjacent `Damaged Road` photos (`ambiguity_damaged_mixed_pothole.png`, row 1) visibly contain large potholes and are predicted as `Pothole` (`95.2%–95.3%`).

---

## 6. Visual Ambiguity, Label Noise & Diversity Investigation

### A. Visual Ambiguity (`Mixed Issues` & `Damaged Road Issues`)
- **Confirmed High Ambiguity:**
  - `Mixed Issues` is defined as co-occurring defects (e.g., potholes + severe cracking, or pothole + signage like `GRP-0857`), which makes single-label mutual exclusion ill-posed. Visually, `Mixed` images like `GRP-0853` (a single large pothole surrounded by alligator cracks) are indistinguishable from `Pothole` images like `GRP-1394`.
  - `Damaged Road Issues` conflates non-pothole asphalt cracking, speed bumps/markings, and actual potholes.

### B. Class-Label Noise Evidence
1. **Cross-Class Near-Duplicate:** During dataset auditing ([PROJECT_AUDIT.md](file:///Users/amresh/Desktop/SIH/models/classification/PROJECT_AUDIT.md)), `Mixed Issues/434_jpg...` and `Pothole Issues/249_jpg...` matched with exact `dHash` distance `0` and pixel `MAE = 11.37`, demonstrating borderline/inconsistent labeling between `Mixed` and `Pothole`.
2. **Training-Split High-Confidence Disagreements:** Running inference over `train.csv` (`n = 4,262`) found `195` disagreements (`4.58%`), including **`35` samples where the model disagreed with the ground-truth label at `>= 80%` confidence** (e.g., `Pothole -> Mixed` 110, `Pothole -> Damaged Road` 53, `Damaged Road -> Pothole` 19; top cases `GRP-0888` at `99.53%` and `GRP-0714` at `98.90%`).

### C. Source Diversity & Grayscale Domain Shortcut
Measured directly across unique `leakage_group` representatives in the full dataset ([group_diversity_vs_error.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/error_analysis/group_diversity_vs_error.png)):

| Class | Total Images | Unique Source Groups | Avg Copies / Group | Grayscale Groups (%) | Test F1 |
|---|---:|---:|---:|---:|---:|
| **Broken Road Sign Issues** | 1,793 | **694** | 2.58× | **0.4%** (3/694) | 0.9963 |
| **Pothole Issues** | 3,348 | **546** | 6.13× | **100.0%** (546/546) | 0.8785 |
| **Damaged Road Issues** | 677 | **110** | 6.15× | **100.0%** (110/110) | 0.5957 |
| **Illegal Parking Issues** | 104 | **43** | 2.42× | **23.3%** (10/43) | 0.9730 |
| **Mixed Issues** | 191 | **29** | 6.59× | **100.0%** (29/29) | 0.1319 |

- **Critical Insight:** `Mixed Issues` has only **`29` unique source photos** (`20` train / `4` val / `5` test), inflated `6.59×` by Roboflow augmentations. Similarly, `Damaged Road` has only `110` unique photos (`16` in test).
- **Spurious Grayscale Shortcut Risk:** Because `100%` of `Pothole`, `Damaged Road`, and `Mixed` source photos are grayscale while `99.6%` of `Broken Road Sign` and `76.7%` of `Illegal Parking` are color RGB, any real-world **color** bus dashcam image of a pothole risks domain mismatch unless color road-defect data or grayscale training augmentation is introduced.

---

## 7. Architecture & Experiment Comparison: MobileNetV3-Large vs. MobileNetV3-Small

| Metric (Validation Set, `n = 922`) | Exp A: MobileNetV3-Large (Standard) | Exp B: MobileNetV3-Large (Balanced — Selected) | Exp C: MobileNetV3-Small (Balanced) |
|---|---:|---:|---:|
| **Parameters** | 4,208,437 | 4,208,437 | **1,522,981** (-63.8%) |
| **Checkpoint Size** | 16.25 MB | 16.25 MB | **5.93 MB** (-63.5%) |
| **Single-Image Latency (MPS)** | 1.82 ms | 1.81 ms | **1.47 ms** (1.23× faster) |
| **Single-Image Latency (CPU)** | 4.23 ms | 4.19 ms | **2.41 ms** (1.74× faster) |
| **Val Top-1 Accuracy** | **90.78%** | 86.44% | 89.26% |
| **Val Macro-F1** | 0.7442 | **0.7692** | 0.7396 |
| **Val Macro-Recall** | 0.7146 | **0.7857** | 0.7356 |
| `Broken Road Sign` Val Recall | **100.00%** | 98.89% | **100.00%** |
| `Damaged Road` Val Recall | 76.42% | 76.42% | **81.13%** |
| `Illegal Parking` Val Recall | 80.00% | **86.67%** | **86.67%** |
| `Mixed Issues` Val Recall | 6.67% | **46.67%** | 10.00% |
| `Pothole` Val Recall | **94.21%** | 84.23% | 90.02% |

**Trade-off Verdict:**
- **MobileNetV3-Large (`exp_b`)** retains higher representational capacity (`4.21M` params), enabling `46.67%` validation recall on `Mixed Issues` vs `10.00%` on `MobileNetV3-Small` (`exp_c`) under the same balanced sampler, while remaining sub-`5 ms` on CPU (`4.19 ms`).
- **MobileNetV3-Small (`exp_c`)** is `2.74×` smaller (`5.93 MB`) and `1.74×` faster on CPU (`2.41 ms`), even outperforming `exp_b` on `Damaged Road` (`81.13%`) and `Pothole` (`90.02%`) val recall, at the cost of collapsing on `Mixed Issues` (`10.00%`). If `Mixed Issues` is refactored/removed (see plan below), MobileNetV3-Small becomes a highly competitive edge candidate.

---

## 8. Prioritized Improvement Plan

### Priority 1 (P0 — Data & Taxonomy Fixes; Highest Expected Gain)
1. **Collect Real Color Dashcam Data for Minority & Pavement Classes:**
   - Add `150–300+` genuinely distinct (non-Roboflow-duplicated), **color RGB** images for `Mixed Issues` (or drop the ambiguous class — see item 2), `Damaged Road Issues`, and `Illegal Parking Issues`, sourced from actual UrbanSense Indian bus-dashcam clips (e.g., `data/rad_dataset` / `data/videos`).
2. **Resolve the `Mixed Issues` & `Damaged Road` Label Ambiguity:**
   - **Recommended Option A (Multi-Label Formulation):** Replace single-label 5-way softmax with 4 independent binary heads (`pothole`, `damaged_road`, `broken_road_sign`, `illegal_parking`) using `BCEWithLogitsLoss`; an image with both potholes and cracks naturally activates both heads instead of forcing an ill-defined `Mixed` bucket.
   - **Option B (Taxonomy Cleanup if keeping single-label):** Audit and clean `Damaged Road Issues` (remove non-defect speed bumps/zebra markings like `GRP-0738`/`GRP-0758` and clear single potholes) and audit `train.csv` high-confidence disagreements (`35` candidates).
3. **Deduplicate & Filter Destructive Offline Roboflow Artifacts:**
   - Cap group expansion at `<= 2–3` variants per source group (or train on 1 canonical representative per `leakage_group` with online PyTorch augmentations) and filter out `90°/180°` upside-down images and heavily watermarked/blackout samples (`mean_pixel < 25` or `> 235`).

### Priority 2 (P1 — Training & Regularization Strategy)
4. **Two-Stage Fine-Tuning (Frozen Warmup → Unfrozen Decay) + Stronger Regularization:**
   - Freeze backbone for `3–5` epochs (`lr_head=1e-3`) so the random classifier head stabilizes before updating ImageNet weights; then unfreeze with `lr_backbone=5e-5`, higher `dropout=0.35`, `weight_decay=1e-3`, and `MixUp`/`LabelSmoothing=0.1` to prevent the Epoch-1 peaking observed in `exp_b`.
5. **Color-Invariant Augmentation (`RandomGrayscale(p=0.35)`):**
   - Apply `RandomGrayscale(p=0.35)` to **all** classes during training so the model cannot rely on the `color` vs `grayscale` shortcut separating `Broken Road Sign` / `Illegal Parking` from pavement defects.
6. **Tune `WeightedRandomSampler` Power Gently (`power=0.5` instead of `0.75` + `0.25` loss weights):**
   - Reduce oversampling intensity on `20`-group classes so the model achieves balanced recall without generating `58` false positives on `Mixed Issues`.

### Priority 3 (P2 — Inference & UrbanSense Integration Calibration)
7. **Temperature Scaling & Confidence Thresholding in `EdgeIssueClassifierAdapter`:**
   - Calibrate softmax temperature on the validation set and require `confidence >= 0.75` and `margin >= 0.25` before emitting auxiliary confirmations in `edge/inference/issue_classifier.py` (since `52.9%` of test errors had confidence `< 0.72` or narrow top-2 margins).
8. **Shadow-Mode Evaluation on `MobileNetV3-Small` vs `Large` Post-Cleanup:**
   - Once P0/P1 are applied, re-benchmark `MobileNetV3-Small` (`5.93 MB`, `2.41 ms` CPU) alongside `MobileNetV3-Large` (`16.25 MB`, `4.19 ms` CPU) — if macro-F1 converges after fixing `Mixed Issues`, `MobileNetV3-Small` is preferable for multi-camera bus edge deployments.
