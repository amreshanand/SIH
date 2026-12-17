# UrbanSense AI — Road-Issue Classifier V3 Training Report (`EXPERIMENTAL`)

> **Version:** `v3.0.0-experimental` (`exp_e1_mixed_domain_small`, `MobileNetV3-Small`)  
> **Status:** Experimental research candidate — V2 (`road_issue_classifier_v2.pt`) remains frozen and untouched as the production baseline.  
> **Training Script:** [train_v3.py](file:///Users/amresh/Desktop/SIH/models/classification/v3/train_v3.py)  
> **Evaluation Script:** [evaluate_v3.py](file:///Users/amresh/Desktop/SIH/models/classification/v3/evaluate_v3.py)  
> **Experiment Comparison:** [v3_experiment_comparison.json](file:///Users/amresh/Desktop/SIH/models/classification/v3/reports/v3_experiment_comparison.json)

---

## 1. Training Objective & Methodology

V3 directly targets the V2 RGB domain collapse (`119 / 146` Indian dashcam road-damage frames misclassified as `Illegal Parking Issues`). Instead of changing the 4-class UI/API taxonomy or fabricating sub-class pseudo-labels for RAD's single `RoadDamages` detection class, V3 combines:

1. **Grayscale Chromaticity Fix ([augmentations_v3.py](file:///Users/amresh/Desktop/SIH/models/classification/v3/augmentations_v3.py)):** Replaces naive `ColorJitter`-on-grayscale (which kept `R == G == B`) with `RandomGrayscaleTint(p=0.60)`, `RandomCastShadow(p=0.35)`, `RandomDashcamArtifacts(p=0.25)`, and `RandomGrayscale(p=0.45)`.
2. **Leakage-Resistant Mixed-Domain Supervision ([dataset_v3.py](file:///Users/amresh/Desktop/SIH/models/classification/v3/dataset_v3.py)):**
   - Kaggle `kaggle_train` (`958` groups): Exact 4-class class-weighted Cross-Entropy (`label_smoothing = 0.04`).
   - RAD `rad_train` `RoadDamages` (`165` frames across untouched source videos): Verified **pavement-family marginal log-likelihood** $-\log(P(\text{Damaged Road}) + P(\text{Pothole}))$ plus `Illegal Parking` suppression (`0.25 * P(Illegal Parking)`), requiring **zero** pseudo-labels between `Pothole` vs `Damaged Road`.
   - RAD `rad_train` `SpeedBump` & clean traffic (`OOS`): Uncertainty KL + false-parking/false-pavement regularizer.
3. **Two-Stage Fine-Tuning & Calibration:** Stage 1 head-only (`4` epochs, `lr = 1e-3`), Stage 2 full backbone (`lr_backbone = 1.2e-4`, `lr_head = 5e-4`, `CosineAnnealingLR`, early stopping patience `5`), and validation-only temperature scaling (`T = 0.5829` for `exp_e1`).

---

## 2. All V3 Experiments vs Validation Selection Metrics

Executed cleanly on Apple MPS (`seed = 42`, `batch_size = 32`):

| Experiment | Architecture | Strategy | Best Ep | Params / Size | Kaggle Val F1 | Kaggle Val DR Recall | RAD Val Pave Recall | RAD Val IP FP | Latency (CPU / MPS) |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `exp_a_v2_repro` | `mobilenet_v3_large` | V2 repro (Kaggle only) | 6/11 | 4.21M / 16.25 MB | 0.9268 | 0.6364 | 45.61% | 49.12% | 4.19 / 1.86 ms |
| `exp_b_color_aug` | `mobilenet_v3_large` | Tint+Shadow+ColorAug (Kaggle only) | 13/18 | 4.21M / 16.25 MB | 0.9383 | 0.6364 | 64.91% | 29.82% | 4.56 / 1.98 ms |
| `exp_c_domain_robust` | `mobilenet_v3_large` | `(class, gray)` balanced + DomainAug | 10/15 | 4.21M / 16.25 MB | 0.9265 | 0.6364 | 61.40% | 33.33% | 4.58 / 1.90 ms |
| `exp_d_mixed_domain_large` | `mobilenet_v3_large` | Mixed Kaggle + RAD (`Train` split) | 14/19 | 4.21M / 16.25 MB | 0.9255 | 0.7273 | 98.25% | **0.00%** | 4.81 / 2.02 ms |
| **`exp_e1_mixed_domain_small`** *(Selected)* | **`mobilenet_v3_small`** | **Mixed Kaggle + RAD (`Train` split)** | **14/19** | **1.52M / 5.94 MB** | **0.9559** | **0.7273** | **100.00%** | **0.00%** | **2.46 / 1.44 ms** |
| `exp_e2_mixed_domain_effnet_b0` | `efficientnet_b0` | Mixed Kaggle + RAD (`Train` split) | 8/13 | 4.01M / 15.60 MB | 0.9040 | 0.7273 | 96.49% | 0.00% | 7.21 / 2.74 ms |

---

## 3. Acceptance Criteria Assessment (`exp_e1_mixed_domain_small`)

Evaluated on held-out `kaggle_test` (`n=199`), independent `rad_final_test` (`29` videos), and `rad_v2_legacy_174`:

| Experimental Goal | Target | Measured Result (`exp_e1`) | Outcome |
| :--- | :---: | :---: | :--- |
| RAD Pavement Recall (`RoadDamages`) | >= 70.0% | **89.87%** (`rad_final_test`), **89.73%** (`rad_v2_legacy_174`) | **PASSED (+19.9 pts above target)** |
| False `Illegal Parking` on RAD Pavement | < 15.0% | **1.27%** raw / **0.00%** gated (`rad_final_test`) | **PASSED (-73.4 pts vs V2)** |
| Kaggle Held-Out Macro-F1 Retention | >= 0.8338 (`V2 - 3.0 pts`) | **0.8333** (`V2 = 0.8638`, `-3.05` pts; `0.9349` Weighted-F1) | **BORDERLINE (-0.05 pts below threshold)** |
| Improve `Damaged Road` Recall over V2 | > 33.33% | **50.00%** (`+16.67` pts over V2) | **PASSED** |
| Preserve V2 Frozen Artifacts | Untouched | V2 checkpoints, reports, artifacts unmodified | **PASSED** |
| CPU Edge Feasibility | Practical (<15 ms) | **2.46 ms** raw tensor / **6.92 ms** E2E (`1920x1080` BGR) | **PASSED (~145 FPS)** |

---

## 4. Open Engineering Gap Blocking Promotion to Production

Although `exp_e1` reduces false `Illegal Parking` triggers on clean Indian traffic distractors (`n=358`) from `66.48%` (V2) down to **`0.0%` gated**, its **distractor gated pavement false-positive rate** rises from `13.97%` (V2) to **`57.54%`** (`50.0%` gated on `SpeedBump` distractors). Because full-frame `224x224` dashcam scenes with small `0.86%`-area defects look nearly identical globally to clean asphalt roads, the 4-class forced choice fires `Pavement` on clean Indian roads unless downstream of a spatial defect detector or retrained with an explicit 5th `Normal / No-Defect Road` class. For this reason, V3 remains **EXPERIMENTAL** alongside production V2.
