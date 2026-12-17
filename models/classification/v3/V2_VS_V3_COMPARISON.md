# UrbanSense AI — V2 vs V3 Comparison Report

> **Frozen V2 Baseline:** [MODEL_V2_EVALUATION.json](file:///Users/amresh/Desktop/SIH/models/classification/MODEL_V2_EVALUATION.json) (`v2_mobilenetv3_large`, `v2.0.0`)  
> **Experimental V3 Candidate:** [MODEL_V3_EVALUATION.json](file:///Users/amresh/Desktop/SIH/models/classification/v3/MODEL_V3_EVALUATION.json) (`exp_e1_mixed_domain_small`, `v3.0.0-experimental`)

---

## 1. Side-by-Side Comparison Matrix

| Metric | V2 (`v2_mobilenetv3_large`, Frozen Prod) | V3 (`exp_e1_mixed_domain_small`, Experimental) | Delta (V3 − V2) |
| :--- | :---: | :---: | :--- |
| Architecture / Size / Params | `mobilenet_v3_large` / 16.24 MB / 4.21M | `mobilenet_v3_small` / **5.94 MB** / 1.52M | **-63.4% size (-10.3 MB)** |
| Latency (CPU / MPS, `224x224` tensor) | 4.42 ms / 1.97 ms | **2.46 ms / 1.44 ms** | **1.8x faster CPU** |
| Calibrated Temperature (`T`) | 0.5861 | 0.5829 | Consistent |
| Kaggle Test Top-1 Accuracy (`n=199`) | **95.98%** | 93.47% | -2.51 pts |
| Kaggle Test Macro-F1 (`n=199`) | **0.8638** | 0.8333 | -3.05 pts |
| Kaggle Test Weighted-F1 (`n=199`) | **0.9507** | 0.9349 | -1.58 pts |
| Kaggle `Damaged Road` Recall (`n=12`) | 33.33% | **50.00%** | **+16.67 pts** |
| Kaggle Test ECE / Brier | 0.0278 / **0.0793** | **0.0206** / 0.0930 | **-25.9% ECE** |
| RAD Legacy 174 Pavement Recall (`n=146`) | 16.44% | **89.73%** | **+73.29 pts** |
| RAD Legacy 174 False `Illegal Parking` Rate | 81.51% (`119/146`) | **2.74%** (`4/146`) | **-78.77 pts** |
| RAD Indep. Final Test Pavement Recall (`n=79`) | 22.78% | **89.87%** | **+67.09 pts** |
| RAD Indep. Final False `Illegal Parking` Rate | 74.68% | **1.27%** (0.0% gated) | **-73.41 pts** |
| RAD Indep. Distractors (`n=358`) Gated `Illegal Parking` FP | 66.48% | **0.00%** | **-66.48 pts** |
| RAD Indep. Distractors (`n=358`) Gated `Pavement` FP | **13.97%** (`0.0%` SpeedBump) | 57.54% (`50.0%` SpeedBump) | **+43.57 pts regression** |

---

## 2. Deployment Recommendation

**Keep V2 (`v2.0.0`) as the default baseline in Edge/Backend, and retain V3 (`v3.0.0-experimental`) strictly as a shadow / research model (`EXPERIMENTAL — NOT PRODUCTION APPROVED`).**

Why: V3 solves the catastrophic `Illegal Parking` false-positive failure (`74.68% -> 1.27%`) and lifts real RGB Indian dashcam `RoadDamages` recall (`22.78% -> 89.87%`) while cutting compute footprint by 63%. However, V3 currently achieves that gain at the cost of a `57.54%` gated pavement false-positive rate on clean Indian traffic/speed-bump dashcam frames (`rad_final_test` distractors). Once paired with YOLOv8 bounding-box cropping or a 5th `Clean Road / No-Defect` class, a future V3.1/V4 candidate will resolve both failure modes simultaneously.
