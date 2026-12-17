# UrbanSense AI — Road-Issue Image Classification Training & Evaluation Report

**Date:** 2026-12-17  
**Hardware / Backend:** MacBook Pro M4 Pro (16 GiB RAM, Apple Silicon MPS via PyTorch `2.16.0` & Torchvision `0.29.2`)  
**Seed:** `42`

---

## 1. Dataset & Leakage-Free Preprocessing Summary

Source dataset: `models/classification/data/raw/data/Road Issues/` (5 target classes; `Littering Garbage` [1,419] and `Vandalism` [2,128] excluded).

- **Total Valid Images:** `6,113` (100% `.jpg`, 100% `RGB`, uniform `640 × 640`, `0` corrupt files, `0` exact byte duplicates)
- **Roboflow Augmentation Grouping:** `6,113` images map to `1,426` unique `.rf.` source prefixes, further merged via perceptual hashing (`pHash <= 6` and `dHash <= 6`) into **`1,422` leakage groups** (catching `6` near-duplicate clusters including time-lapse parking-lot frames).
- **Group-Stratified Splits (`0` cross-split group overlaps):**

| Split | Images | Share | Unique Groups | Broken Road Sign | Damaged Road | Illegal Parking | Mixed | Pothole |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Train** | 4,262 | 69.72% | 1,003 | 1,254 | 465 | 71 | 134 | 2,338 |
| **Val** | 922 | 15.08% | 209 | 270 | 106 | 15 | 30 | 501 |
| **Test** | 929 | 15.20% | 210 | 269 | 106 | 18 | 27 | 509 |

Visualizations saved in `models/classification/reports/`:
- [class_distribution.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/class_distribution.png)
- [split_distribution.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/split_distribution.png)
- [sample_images_grid.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/sample_images_grid.png)

---

## 2. Controlled Experiments (Validation Comparison)

All three experiments used transfer learning with pretrained ImageNet weights (`IMAGENET1K_V2` for MobileNetV3-Large, `IMAGENET1K_V1` for MobileNetV3-Small), `224 × 224` input resolution, `AdamW` (`lr_backbone=1e-4`, `lr_head=5e-4`, `weight_decay=1e-4`), cosine annealing LR schedule, `batch_size=32`, and early stopping (`patience=5` on validation Macro-F1 after `min_epochs=8`).

| Experiment | Architecture | Sampling / Loss | Best Epoch (Ran) | Val Acc | Val Macro-F1 | Val Weighted-F1 | Val Macro-Recall | Size (MB) | MPS Latency | CPU Latency |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| **Exp A** | MobileNetV3-Large | Standard (`CrossEntropy` w/ `label_smoothing=0.05`) | 6 (11) | **90.78%** | 0.7442 | **0.9056** | 0.7146 | 16.25 | 1.82 ms | 4.23 ms |
| **Exp B (Selected)** | MobileNetV3-Large | `WeightedRandomSampler(p=0.75)` + mild class weights (`p=0.25`) | 1 (8) | 86.44% | **0.7692** | 0.8804 | **0.7857** | 16.25 | 1.81 ms | 4.19 ms |
| **Exp C** | MobileNetV3-Small | `WeightedRandomSampler(p=0.75)` + mild class weights (`p=0.25`) | 5 (10) | 89.26% | 0.7396 | 0.8964 | 0.7356 | **5.93** | **1.47 ms** | **2.41 ms** |

### Validation Per-Class Recall Across Experiments
Order: `[Broken Road Sign, Damaged Road, Illegal Parking, Mixed, Pothole]`
- **Exp A (Standard):** `[100.0%, 76.42%, 80.00%, 6.67%, 94.21%]` — High overall accuracy (`90.78%`) masks severe collapse on `Mixed Issues` (`6.67%` recall).
- **Exp B (Balanced — Selected):** `[98.89%, 76.42%, 86.67%, 46.67%, 84.23%]` — Highest Validation Macro-F1 (`0.7692`) and Macro-Recall (`0.7857`), lifting `Mixed Issues` recall 7× over Exp A while maintaining strong performance on `Illegal Parking` (`86.67%`) and `Broken Road Sign` (`98.89%`).
- **Exp C (Lightweight):** `[100.0%, 81.13%, 86.67%, 10.00%, 90.02%]` — `5.93 MB` footprint and `2.41 ms` CPU latency, making it an attractive secondary option if ultra-low memory/CPU footprint is prioritized over minority recall.

---

## 3. Held-Out Test Set Evaluation (`exp_b_mobilenetv3_large_balanced`)

Evaluated once on the untouched held-out test set (`929` images, `210` unique source groups):

- **Top-1 Test Accuracy:** `84.93%`
- **Macro Precision:** `0.7222`
- **Macro Recall:** `0.7226`
- **Macro F1-Score:** `0.7151`
- **Weighted F1-Score:** `0.8605`

### Per-Class Held-Out Test Metrics

| Class | Precision | Recall | F1-Score | Support (Images) |
|---|---:|---:|---:|---:|
| **Broken Road Sign Issues** | 0.9963 | 0.9963 | 0.9963 | 269 |
| **Damaged Road Issues** | 0.6829 | 0.5283 | 0.5957 | 106 |
| **Illegal Parking Issues** | 0.9474 | 1.0000 | 0.9730 | 18 |
| **Mixed Issues** | 0.0938 | 0.2222 | 0.1319 | 27 |
| **Pothole Issues** | 0.8909 | 0.8664 | 0.8785 | 509 |

### Confusion Matrix Analysis (`test` split, 929 images)
- `Broken Road Sign Issues`: `268 / 269` correct (`1` predicted as `Illegal Parking`).
- `Illegal Parking Issues`: `18 / 18` correct (`100%` recall, `1` false positive from `Broken Road Sign`).
- `Pothole Issues`: `441 / 509` correct (`26` predicted as `Damaged Road`, `42` predicted as `Mixed`).
- `Damaged Road Issues`: `56 / 106` correct (`34` predicted as `Pothole`, `16` predicted as `Mixed`).
- `Mixed Issues`: `6 / 27` correct (`20` predicted as `Pothole`, `1` as `Broken Road Sign`).

### Evaluation Charts
- [training_loss_curves.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/training_loss_curves.png)
- [training_accuracy_curves.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/training_accuracy_curves.png)
- [experiment_comparison.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/experiment_comparison.png)
- [confusion_matrix.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/confusion_matrix.png)
- [per_class_performance.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/per_class_performance.png)
- [sample_predictions.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/sample_predictions.png)

---

## 4. Honest Limitations & Production Readiness Assessment

**This model should NOT be deployed as an autonomous solo decision-maker in production yet** — it is ready for **auxiliary validation / shadow evaluation**, not unassisted enforcement, for these specific measured reasons:

1. **`Mixed Issues` Generalization Bottleneck (`F1 = 0.1319`):**
   - `Mixed Issues` has only **`29` unique original photos** in the entire dataset (`20` train / `4` val / `5` test) expanded to `191` Roboflow-augmented images, and semantically overlaps with `Pothole Issues` and `Damaged Road Issues`.
   - With `WeightedRandomSampler`, `exp_b` peaked at Epoch 1 (`val_macro_f1=0.7692`) and quickly memorized those `20` `Mixed Issues` source photos (`train_acc -> 99.91%` by Epoch 7), leading to low test precision (`9.38%`) because `42` `Pothole` and `16` `Damaged Road` test images were also routed into `Mixed Issues`.
2. **Pothole vs. Damaged Road Overlap (`Damaged Road F1 = 0.5957`):**
   - Road scenes containing severe cracking and potholes naturally share visual features, causing `34 / 106` `Damaged Road` images to be classified as `Pothole Issues`.
3. **Domain Shift & Task Scope:**
   - This is an **image-level classifier** trained on curated Kaggle/Roboflow web/dashcam images (`640 × 640`), NOT a multi-label or bounding-box object detector.
   - Real municipal bus dashcams experience motion blur, night/rain glare, windshield reflections, and simultaneous defects in the same frame.

### Concrete Next Steps
1. **Expand `Mixed Issues` & `Illegal Parking Issues` with Diverse Indian Bus-Dashcam Frames:** Collect at least `150–300` *unique* source frames per minority class (not Roboflow copies) or treat `Mixed Issues` via **multi-label binary heads** (e.g., `has_pothole`, `has_road_damage`, `has_broken_sign`, `has_illegal_parking`) instead of a mutually exclusive 5th `"Mixed"` class.
2. **Freeze Backbone Warmup + Lower Head/Backbone Overfitting:** Freeze the backbone for 3–5 epochs before unfreezing with stronger regularization (`dropout=0.35`, `weight_decay=1e-3`, `CutMix/MixUp` or `RandAugment`) to prevent Epoch-1 peaking under oversampling.
3. **Shadow-Mode Edge Calibration:** Run `EdgeIssueClassifierAdapter` (`edge/inference/issue_classifier.py`) in shadow mode alongside `FrameInferenceEngine` (YOLOv8) on real bus footage to calibrate confidence thresholds before feeding into `ConfidenceFusionEngine`.
