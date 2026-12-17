# UrbanSense AI — Classifier V2 Error & Domain-Shift Analysis

> **Model:** `v2_mobilenetv3_large` (`v2.0.0`, `T = 0.5861`)  
> **Held-Out Test Predictions:** [v2_test_predictions.csv](file:///Users/amresh/Desktop/SIH/models/classification/reports/v2/v2_test_predictions.csv)  
> **Error Gallery:** [v2_error_gallery.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/v2/v2_error_gallery.png)  
> **External Validation Chart:** [v2_external_rad_validation.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/v2/v2_external_rad_validation.png)

---

## 1. Frozen Held-Out Test Confusion Matrix (`n = 199`)

| True \ Predicted | Broken Road Sign | Damaged Road | Illegal Parking | Pothole | Support | Recall |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Broken Road Sign Issues** | **97** | 0 | 0 | 0 | 97 | 100.0% |
| **Damaged Road Issues** | 0 | **4** | 0 | 8 | 12 | 33.3% |
| **Illegal Parking Issues** | 0 | 0 | **5** | 0 | 5 | 100.0% |
| **Pothole Issues** | 0 | 0 | 0 | **85** | 85 | 100.0% |

Every single error in the entire held-out test set (`8 / 199`, `4.02%`) occurs strictly in one direction: **`Damaged Road Issues` (`n = 12`) predicted as `Pothole Issues` (`8 / 12`)**. Zero errors occur between signage, parking, and pavement defects on the Kaggle domain.

---

## 2. Case-by-Case Forensics of All 8 Held-Out Test Errors

Inspection of [v2_error_gallery.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/v2/v2_error_gallery.png) and [v2_test_predictions.csv](file:///Users/amresh/Desktop/SIH/models/classification/reports/v2/v2_test_predictions.csv) reveals why these 8 samples failed:

| Canonical Group | Raw Image Filename | Pred (`Conf`, `Margin`) | Forensic Root Cause |
| :--- | :--- | :--- | :--- |
| `GRP-0717` | `465_jpg.rf.5f75d2a0...` | Pothole (`0.975`, `0.958`) | Deep spalled asphalt cavity directly visible next to painted triangle — visually indistinguishable from a pothole. |
| `GRP-0703` | `359_jpg.rf.7ec062e2...` | Pothole (`0.985`, `0.974`) | Multi-crater street section with prominent deep potholes in the foreground. Label ambiguity in upstream Kaggle dataset. |
| `GRP-0711` | `409_jpg.rf.490d365b...` | Pothole (`0.911`, `0.858`) | Prominent rubble-filled pothole adjacent to white lane markings (`alamy` stock photo). |
| `GRP-0708` | `384_jpg.rf.6c70f698...` | Pothole (`0.937`, `0.877`) | Water-filled depression over fractured brick/paver surface. |
| `GRP-0774` | `images-39_jpg.rf.93ae...` | Pothole (`0.525`, `0.323`) | Sideways-rotated frame (`BUMP 15 MPH` diamond sign + pavement striping) — **flagged `OUT_OF_SCOPE` by confidence gate (`0.525 < 0.55`)**. |
| `GRP-0698` | `312_jpg.rf.0e38cb7d...` | Pothole (`0.931`, `0.886`) | Severely rotated road view (~75 deg) showing discrete longitudinal depressions resembling potholes. |
| `GRP-0719` | `508_jpg.rf.584cfc13...` | Pothole (`0.994`, `0.990`) | Cracked urban street corridor where Pothole prior (`382:61` train group ratio = `6.3:1`) dominates coarse road distress. |
| `GRP-0695` | `234_jpg.rf.492fb837...` | Pothole (`0.651`, `0.321`) | Wide wide-angle street scene (`MID-DAY` watermark) with patched depressions; `Pothole` wins due to class imbalance and coarse asphalt texture. |

### Key Takeaways on Held-Out Errors
1. **Upstream Label Overlap Remains Between Potholes and Damaged Road:** At least 4 of the 8 `Damaged Road` misses (`GRP-0717`, `GRP-0703`, `GRP-0711`, `GRP-0708`) literally depict unmistakable deep potholes. Under mutual exclusivity, Kaggle source annotators labeled multi-defect pothole scenes inconsistently between `Pothole Issues` and `Damaged Road Issues`.
2. **Severe Support Scarcity on `Damaged Road` (`12` test / `61` train) and `Illegal Parking` (`5` test / `31` train):** Small minority group counts make single-sample variance high (`1` group = `8.3%` recall on `Damaged Road`, `20%` on `Illegal Parking`).

---

## 3. Critical Finding: Zero-Shot External RAD Indian Color Dashcam Validation (`n = 174`)

Evaluating the untouched `174` color dashcam frames from `data/rad_dataset` (`valid + test`) proves why high Kaggle test accuracy (`95.98%`) does **not** equate to production dashcam readiness:

- **146 `RoadDamages`-only frames:**
  - Raw compatible pavement recall (`Pothole` or `Damaged Road`): **`16.44%`** (`16` `Pothole` + `8` `Damaged Road` = `24 / 146`)
  - Misclassified as `Illegal Parking Issues`: **`119 / 146` (`81.51%`)**
  - Misclassified as `Broken Road Sign Issues`: `3 / 146` (`2.05%`)
  - In-scope subset (`108` frames passing `conf >= 0.55` & `margin >= 0.15`): pavement precision `7.41%`
- **25 `SpeedBump`-only frames (out-of-scope obstacle test):**
  - Predicted distribution: `Illegal Parking Issues` (`21`), `Pothole Issues` (`3`), `Damaged Road Issues` (`1`)
  - Raw pavement FP rate: `16.0%` (`4 / 25`)
  - **Out-of-Scope Gated pavement FP rate: `0.0%` (`0 / 25` passed gating as pavement!)**
- **Overall RAD Rejection Behavior:** Mean confidence `0.7125`; **`25.29%` of dashcam frames rejected as `OUT_OF_SCOPE`** (`44 / 174`).

### Why `119 / 146` Color Dashcam Frames Mapped to `Illegal Parking Issues`

In the Kaggle training dataset, **100% of canonical `Pothole Issues` (`546/546`) and `Damaged Road Issues` (`84/84`) images are grayscale**, whereas **`Broken Road Sign Issues` (`682`) and `Illegal Parking Issues` (`43`) are color**. Despite light `ColorJitter` during Stage 2, the backbone still learned a strong chromatic shortcut: *"color street scenes with vehicles/dashcam context = Illegal Parking Issues; grayscale asphalt = Pothole/Damaged Road"*. On color Indian dashcam frames with passing traffic and roadside vehicles, `119 / 146` road-damage frames trigger the color-vehicle `Illegal Parking` cue.

---

## 4. Prioritized Next Steps

1. **Collect/Label ~300–500 Color Bus-Dashcam Pavement & Signage Crops (Highest Impact):** Domain adaptation / fine-tuning on real RGB Indian bus-mounted camera frames (e.g., cropped from the primary YOLOv8 pipeline + human-reviewed telemetry) will break the Kaggle grayscale-vs-color shortcut.
2. **Grayscale-Probability Training Augmentation (`RandomGrayscale(p=0.5)`) Across All 4 Classes:** Force `Broken Road Sign` and `Illegal Parking` to be learned via geometric/semantic structure rather than presence of RGB color channels.
3. **Human-in-the-Loop Verification Before Auto-Ticket Creation:** Keep V2 strictly as an **auxiliary evidence signal** with mandatory operator review for `OUT_OF_SCOPE`, `Broken Road Sign Issues`, and `Illegal Parking Issues`, never overriding the 9-class YOLOv8 pavement-defect detector.
4. **Separate Pavement vs Corridor Taxonomies in Backend/UI:** Already enforced via `CLASSIFIER_TO_YOLO_COMPATIBILITY` (`Broken Road Sign` and `Illegal Parking` map to `[]` compatible YOLO classes).
