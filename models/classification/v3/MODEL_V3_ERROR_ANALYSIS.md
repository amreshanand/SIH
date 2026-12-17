# UrbanSense AI — V3 Error & Domain-Shift Analysis

> **Evaluated Candidate:** `exp_e1_mixed_domain_small` (`MobileNetV3-Small`, `v3.0.0-experimental`, `T = 0.5829`)  
> **Full Metrics:** [MODEL_V3_EVALUATION.json](file:///Users/amresh/Desktop/SIH/models/classification/v3/MODEL_V3_EVALUATION.json)  
> **Galleries:** [v3_gallery_kaggle_errors.png](file:///Users/amresh/Desktop/SIH/models/classification/v3/reports/v3_gallery_kaggle_errors.png), [v3_gallery_rad_failures.png](file:///Users/amresh/Desktop/SIH/models/classification/v3/reports/v3_gallery_rad_failures.png), [v3_gallery_rad_correct.png](file:///Users/amresh/Desktop/SIH/models/classification/v3/reports/v3_gallery_rad_correct.png)

---

## 1. Domain-by-Domain Performance Breakdown (`exp_e1` vs `V2`)

Never collapsing across domains into a single number:

| Evaluation Domain | Samples (`n`) | V2 Acc / Macro-F1 (or RAD R) | V3 (`exp_e1`) Acc / Macro-F1 (or RAD R) | V2 ECE / Brier | V3 (`exp_e1`) ECE / Brier |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `kaggle_test` (Overall Clean) | 199 | `95.98%` / `0.8638` | `93.47%` / `0.8333` | `0.0278` / `0.0793` | **`0.0206`** / `0.0930` |
| `kaggle_test_rgb` | 101 | `100.0%` / `1.0000` | `99.01%` / `0.9519` | `0.0202` / `0.0013` | `0.0372` / `0.0192` |
| `kaggle_test_grayscale` | 98 | `91.84%` / `0.8184` | `87.76%` / `0.8098` | `0.0745` / `0.1598` | **`0.0686`** / `0.1690` |
| `kaggle_test_daylight` (`85–175` luma) | 183 | `95.63%` / `0.8456` | `92.90%` / `0.8213` | `0.0315` / `0.0862` | **`0.0235`** / `0.1011` |
| `kaggle_test_low_light_real` (`<85` luma) | 6 | `100.0%` / `1.0000` | `100.0%` / `1.0000` | `0.0110` / `0.0003` | `0.0111` / `0.0003` |
| **RAD Independent Final Test (`rad_final_test`)** | **79 RD / 358 OOS** | `22.78%` Recall (`74.68%` IP FP) | **`89.87%` Recall (`1.27%` IP FP)** | — | — |
| **RAD Validation (`rad_val`)** | **57 RD / 322 OOS** | `17.54%` Recall (`73.68%` IP FP) | **`100.0%` Recall (`0.00%` IP FP)** | — | — |
| **RAD Legacy 174 (`rad_v2_legacy_174`)** | **146 RD / 25 SB** | `16.44%` Recall (`81.51%` IP FP) | **`89.73%` Recall (`2.74%` IP FP)** | — | — |
| **Synthetic Low-Light Stress (`brightness*0.45` on RAD)** | **79 RD** | `13.92%` Recall (`83.54%` IP FP) | **`94.94%` Recall (`2.53%` IP FP)** | — | — |

*(Note: Real RAD dataset has `0` low-light night frames; the `0.45x` darkened test is explicitly a synthetic stress check, not a substitute for real night footage.)*

---

## 2. Kaggle Held-Out Error Forensics (`13 / 199` Misses in `exp_e1`)

From [v3_kaggle_test_predictions.csv](file:///Users/amresh/Desktop/SIH/models/classification/v3/reports/v3_kaggle_test_predictions.csv) and [v3_gallery_kaggle_errors.png](file:///Users/amresh/Desktop/SIH/models/classification/v3/reports/v3_gallery_kaggle_errors.png):

1. **1 RGB Confusion (`GRP-0683`):** `Broken Road Sign -> Illegal Parking` at **`55.4%`** confidence (graffiti-covered yellow rectangular sign framed against a brown wall). V2 scored `100%` on signs (`97/97`); adding aggressive color/tint jitter and RAD scene context slightly lowered sign-vs-parking margin on one non-standard sign frame.
2. **Symmetric `Damaged Road <-> Pothole` Boundary (`6` DM->PH, `6` PH->DM):**
   - `Damaged Road` Recall improved **`33.3% -> 50.0%`** (fixing `GRP-0719` & `GRP-0695` that V2 missed), though `6` coarse/rotated crater frames (`GRP-0703`, `GRP-0708`, `GRP-0711`, `GRP-0717`, `GRP-0698`, `GRP-0774`) still predict `Pothole Issues`.
   - Meanwhile, `6` `Pothole` samples (`GRP-0983`, `GRP-0994`, `GRP-1015`, `GRP-1343`, `GRP-1046`, `GRP-1073`) shifted to `Damaged Road` (`3` of those at low confidence `49.9–53.4%`, safely filtered by `OUT_OF_SCOPE` gating).

---

## 3. RAD Final Test Failure & False-Positive Analysis

### 3.1 Missed `RoadDamages` (`8 / 79`, `10.13%`)
Inspecting [v3_rad_final_roaddamages_predictions.csv](file:///Users/amresh/Desktop/SIH/models/classification/v3/reports/v3_rad_final_roaddamages_predictions.csv) and [v3_gallery_rad_failures.png](file:///Users/amresh/Desktop/SIH/models/classification/v3/reports/v3_gallery_rad_failures.png):
- All `8` misses originate from just **two source videos** (`RAD-VID-03_10072023_mp4`: `3` frames; `RAD-VID-47_12-06-2023_mp4`: `5` frames).
- Wide sky + tree canopy + white roadside buildings + billboard occupy >70% of the `1920x1080` frame while the pavement defect box covers `0.77%–2.24%`.
- **Crucially:** Every single one of those `8` misses has confidence **`0.316 – 0.484`**: under the exported validation-tuned gate (`conf >= 0.45`, `margin >= 0.10`), **`7 / 8` are gated `OUT_OF_SCOPE`** (`1` frame at `0.484` predicts `Broken Road Sign`), leaving **`0 / 8` high-confidence defects missed (`>0.50`) and `0.0%` gated `Illegal Parking` false positives**.

### 3.2 Distractor False-Positive Bottleneck (Clean Traffic & `SpeedBump`)
- On `358` non-defect distractors in `rad_final_test` (`329` Clean Traffic, `23` Unsurfaced, `6` SpeedBump):
  - **False `Illegal Parking` (gated):** Collapsed from V2's **`66.48%`** down to **`0.00%`**.
  - **False `Pavement` (gated):** Increased from V2's `13.97%` to **`57.54%`** (`50.0%` on `SpeedBump` distractors).
- **Root Cause:** Without a 5th `"Normal / Clean Road"` class, full-frame `224x224` classification forces a Forced-Choice over 4 defect classes whenever clean Indian asphalt is visible. When `RoadDamages` cues (worn asphalt, patches, sun shadows) look globally similar to normal Indian streets at low spatial resolution, the model predicts `Pothole`/`Damaged Road`.

---

## 4. Recommendations Before Production Promotion of V3

1. **Adopt 5-Class Taxonomy (`+ Normal / No-Defect Road` or Negative Rejection Head):** Train V3 explicitly to predict `Normal / Clean Road` on clean RAD traffic & `SpeedBump` frames rather than relying solely on soft probability flattening over 4 defect classes.
2. **Run Classifier on YOLOv8 Road-Defect BBox Crops (Expanded ROI) Rather Than Whole `1920x1080` Frames:** Solves the `0.86%` defect-area scale problem and eliminates clean-road false positives on non-detection frames.
3. **Collect Real Night / Rain / Low-Light Indian Dashcam Footage:** Fills the observed `0` night-frame gap in RAD.
