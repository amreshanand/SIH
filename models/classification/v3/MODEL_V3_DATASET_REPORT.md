# UrbanSense AI — V3 Multi-Domain Dataset Report

> **Manifest:** [V3_DATASET_MANIFEST.json](file:///Users/amresh/Desktop/SIH/models/classification/v3/V3_DATASET_MANIFEST.json)  
> **Generator:** [build_v3_dataset.py](file:///Users/amresh/Desktop/SIH/models/classification/v3/build_v3_dataset.py)  
> **Overview Chart:** [v3_dataset_overview.png](file:///Users/amresh/Desktop/SIH/models/classification/v3/reports/v3_dataset_overview.png)

---

## 1. Leakage-Resistant 6-Partition Strategy

V3 separates **Kaggle V2 clean canonical groups** and **RAD Indian RGB dashcam source videos** into strictly disjoint partitions by source identity (`GRP-xxxx` for Kaggle, `RAD-VID-<mp4>` for RAD):

| Partition | Purpose | Total Images | Unique Groups / Videos | Color Composition (`Gray / RGB`) | Lighting (`Day / Low / Bright`) | Labels / Annotation Scope |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `kaggle_train` | V3 Supervised 4-Class Train | 958 | 958 | 446 / 512 | 878 / 55 / 25 | `Broken Sign` 484, `Pothole` 382, `Damaged Road` 61, `Illegal Parking` 31 |
| `kaggle_val` | V3 Calibration & 4-Class Val | 198 | 198 | 90 / 108 | 184 / 9 / 5 | `Broken Sign` 101, `Pothole` 79, `Damaged Road` 11, `Illegal Parking` 7 |
| `kaggle_test` | Frozen V2/V3 Kaggle Test | 199 | 199 | 98 / 101 | 183 / 6 / 10 | `Broken Sign` 97, `Pothole` 85, `Damaged Road` 12, `Illegal Parking` 5 |
| `rad_train` | Exp D/E RAD Fine-Tuning (Untouched in V2) | 1,141 | 62 videos | 0 / 1,141 | 1,141 / 0 / 0 | `Clean Traffic (OOS)` 954, `RAD_RoadDamages` 165, `SpeedBump (OOS)` 16, `Unsurfaced` 3, Overlap 3 |
| `rad_val` | V3 RAD Domain Validation (Untouched in V2) | 383 | 22 videos | 0 / 383 | 383 / 0 / 0 | `Clean Traffic (OOS)` 299, `RAD_RoadDamages` 57, `Unsurfaced` 18, `SpeedBump` 5, Overlap 4 |
| `rad_final_test` | **Independent RAD Final Test** (Never tuned) | 440 | 29 videos | 0 / 440 | 440 / 0 / 0 | `Clean Traffic (OOS)` 329, `RAD_RoadDamages` 79, `Unsurfaced` 23, `SpeedBump` 6, Overlap 3 |
| `rad_v2_legacy_174` | Identical V2 Benchmark (`valid+test`) | 174 | 40 videos | 0 / 174 | 174 / 0 / 0 | `RAD_RoadDamages` 141 (+5 `Unsurfaced` overlap = 146 in V2 script), `SpeedBump` 25, Overlap 3 |

---

## 2. Anti-Leakage & Data Integrity Verification

- **Source-Group Overlaps Across Active Splits:** **`0`** (verified between all pairs of `kaggle_train`, `kaggle_val`, `kaggle_test`, `rad_train`, `rad_val`, `rad_final_test`, and `rad_v2_legacy_174`).
- **Exact Perceptual Hash (`dHash`) Collisions:** **`0`** test overlaps anywhere (`kaggle_test` and `rad_final_test` share zero hashes with any train/val split). One legacy `kaggle_train__kaggle_val_dhash` match (`n = 1`) from V2 was preserved to maintain exact V2 Kaggle benchmark parity.
- **Corrupt / Truncated Files Excluded:** `1` truncated JPEG detected in strict PIL load (`data/rad_dataset/train/images/16_10-07-2023_mp4-43_jpg.rf.6ddb28a2a6f16b64cc9a4322c89fd207.jpg`, `39 bytes not processed`) and excluded before splitting.

---

## 3. Domain & Labeling Constraints (Honest Limitations)

1. **Kaggle Chromaticity Bias:** `100%` of `Pothole Issues` (`382/382`) and `Damaged Road Issues` (`61/61`) training samples are grayscale, whereas `99.4%` of `Broken Road Sign` and `96.8%` of `Illegal Parking` are RGB color.
2. **RAD Coarse Superclass Label:** `data/rad_dataset/` provides YOLO `RoadDamages` boxes covering cracks, surface raveling, patches, and potholes under a single label (`fine_label_verified = False`). V3 never fabricates sub-class pseudo-labels (`Pothole` vs `Damaged Road`) for RAD frames; Experiment D/E optimizes **verified pavement superclass marginal log-likelihood** (`Damaged Road U Pothole`) on `RAD_RoadDamages` and **OOS uncertainty / False-Illegal-Parking suppression** on `SpeedBump` and clean moving traffic.
3. **Low-Light Data Gap:** `data/rad_dataset/` contains **`0` true night/low-light frames** (`luma < 85`). Real low-light performance can only be measured directly on Kaggle `low_light` (`n = 6` test images), supplemented by an explicitly labeled **synthetic low-light stress benchmark** (`gamma / brightness * 0.45`) on `rad_final_test` until night dashcam footage is collected.
