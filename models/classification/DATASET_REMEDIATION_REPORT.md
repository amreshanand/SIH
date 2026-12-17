# UrbanSense AI — Dataset Forensics & Remediation Report (V1 → V2)

**Date:** 2026-12-17  
**Workspace:** [models/classification/](file:///Users/amresh/Desktop/SIH/models/classification)  
**Source Artifacts Inspected:** [PROJECT_AUDIT.md](file:///Users/amresh/Desktop/SIH/models/classification/PROJECT_AUDIT.md), [TRAINING_REPORT.md](file:///Users/amresh/Desktop/SIH/models/classification/TRAINING_REPORT.md), [MODEL_ERROR_ANALYSIS.md](file:///Users/amresh/Desktop/SIH/models/classification/MODEL_ERROR_ANALYSIS.md), [error_analysis_summary.json](file:///Users/amresh/Desktop/SIH/models/classification/reports/error_analysis/error_analysis_summary.json), [duplicate_report.json](file:///Users/amresh/Desktop/SIH/models/classification/reports/duplicate_report.json), [dataset_split_report.json](file:///Users/amresh/Desktop/SIH/models/classification/reports/dataset_split_report.json)  
**Raw Data Integrity:** `models/classification/data/raw/` preserved **100% untouched**. No labels were automatically overwritten.

---

## 1. Phase 1 — Read-Only Dataset Forensics (`n = 6,113` Images, `1,422` Source Groups)

Automated pixel-level forensics ([forensics.py](file:///Users/amresh/Desktop/SIH/models/classification/src/forensics.py)) and visual gallery inspection revealed **five systemic dataset defects** behind V1's pavement-class errors:

### 1.1 Per-Class Forensic Summary
| Class | Raw Images | Unique Groups | Copy Multiplier | Grayscale Groups | Rotation Border (`>=8%`) | Blackout (`luma<=25` / `>=50%` clip) | Washout (`luma>=225`) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Broken Road Sign Issues** | 1,793 | 694 | 2.58× | **0.4%** | 12.3% (220) | 15 | 32 |
| **Damaged Road Issues** | 677 | 110 | 6.15× | **100.0%** | **51.7%** (350) | **137** (43 near-0) | 9 |
| **Illegal Parking Issues** | 104 | 43 | 2.42× | **23.3%** | 12.5% (13) | 6 | 0 |
| **Mixed Issues** | 191 | 29 | **6.59×** | **100.0%** | **44.5%** (85) | 6 (2 near-0) | 6 |
| **Pothole Issues** | 3,348 | 546 | 6.13× | **100.0%** | **46.9%** (1,570) | 123 (27 near-0) | 50 |
| **Total** | **6,113** | **1,422** | **4.30×** | — | **2,238 (36.6%)** | **287** | **97** |

### 1.2 Specific Defect Categories Identified
1. **Destroyed / Non-Informative Offline Augmentations ([review_gallery_artifacts.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/remediation/review_gallery_artifacts.png)):**
   - **72 completely/nearly pure-black images (`mean_luma <= 10`)** (`43` in `Damaged Road`, `27` in `Pothole`, `2` in `Mixed`) and `281` severe blackouts (`mean_luma <= 25` or `>=50%` pure black pixels) caused by offline exposure/cutout augmentations (e.g., `GRP-1079`, `GRP-1274`, `GRP-0746`).
   - **97 washed-out overexposed images** (`mean_luma >= 225`, e.g., `GRP-1126`, `GRP-1247`, `GRP-0714`) that erase asphalt texture.
   - **Baked-in Roboflow Cutout patches** (e.g., `Damaged Road | GRP-0696` containing ~12 large black cutout squares) and **90°/180°/270° rotated frames with black triangle borders** affecting `44.5%–51.7%` of all pavement images (`2,147` images have `>=15%` black border strip).
2. **Severe Label Contamination Inside `Damaged Road Issues` ([review_gallery_mixed_vs_damaged.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/remediation/review_gallery_mixed_vs_damaged.png)):**
   - **`26 / 110` unique `Damaged Road` source groups (`23.6%`, `151` images)** have filenames explicitly indicating **intact speed bumps / road humps** (e.g., `30mm-rubber-road-speed-hump-500x500`, `Speed-Hump-Installation`, `Vanguard-Interlocking-Rubber-Speed-Hump`, `readymade-speed-breaker-bump`, `road-markings-to-indicate-road-humps`).
   - Visual inspection also confirmed clean intact street scenes (`GRP-0695`) and painted chevron road markings (`GRP-0758`) inside `Damaged Road Issues`.
3. **Watermarked Stock Photos:**
   - Visual inspection confirmed prominent `iStock` (`Mixed | GRP-0851`), `alamy` (`Pothole | GRP-0888`), `shutterstock` (`Pothole | GRP-1015`), and `depositphotos` (`Damaged Road | GRP-0714`) watermarks across pavement scenes.
4. **Insufficient Source Diversity in Minority Classes:**
   - `Mixed Issues`: only **`29` unique source photos** inflated `6.59×` to `191` images (`1` group can hold up to `9` copies).
   - `Illegal Parking Issues`: `43` unique source groups, of which `10` groups (`29` images) come from the same fixed overhead PKLot parking-lot camera (`2012-12-08_*` / `2012-12-12_*`).
5. **Cross-Class Label Noise & Near-Duplicates:**
   - Cross-class exact `dHash` match between `Mixed Issues/434_jpg...` and `Pothole Issues/249_jpg...` (pixel `MAE = 11.37`).
   - `195 / 4,262` (`4.58%`) train-split disagreements with V1 predictions (`35` at `>=80%` confidence, e.g., `GRP-0888`, `GRP-0714`) and `train+val` high-confidence disagreements captured in [review_gallery_label_noise.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/remediation/review_gallery_label_noise.png).

---

## 2. Phase 4 — Color & Domain Bias Investigation

Visual & pixel-level evidence ([forensics_color_domain_bias.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/remediation/forensics_color_domain_bias.png)):

- **Measured Domain Split:**
  - `Broken Road Sign Issues`: **`99.6%` Color RGB** (`mean_saturation = 0.304–0.566`); only `3 / 694` groups (`0.4%`) are grayscale.
  - `Illegal Parking Issues`: **`76.7%` Color RGB** (`mean_saturation = 0.119–0.185`); `10 / 43` groups (`23.3%`) are grayscale.
  - `Pothole`, `Damaged Road`, `Mixed`: **`100.0%` Grayscale** (`mean_saturation = 0.000`, `max(|R-G|, |G-B|) <= 2` across all `685` unique source groups!).
- **Root-Cause Proof — Preprocessing Origin, NOT Camera Hardware:**
  - Inspection of the `43` unique `Illegal Parking` source groups revealed **`16` source groups (`GRP-0805` through `GRP-0844`) where the exact same `.rf.` source photo exists as BOTH color RGB and grayscale copies** (e.g., `GRP-0807`: `6` color + `2` grayscale; `GRP-0808`: `2` color + `1` grayscale).
  - This proves conclusively that grayscale images originated from **Roboflow's offline export preprocessing** (a merged Roboflow export with `Grayscale: 100%` for pavement defects, `~25%` random grayscale for `Illegal Parking`, and color for `Broken Road Sign`), **not** from monochrome dashcams.
- **Why Simply Converting Everything to Grayscale or Color Fails:**
  - Converting everything to grayscale destroys true color cues needed in production (`red/yellow` warning signs, brake lights/curb paint in illegal parking, wet vs dry asphalt).
  - Artificial colorization fabricates hallucinated RGB textures.
  - **Correct Remediation:** Use `RandomGrayscale(p=0.35)` + `ColorJitter` during training to break the color-vs-grayscale shortcut, while supplementing pavement classes with **real color Indian dashcam frames** (e.g., `data/rad_dataset`) and evaluating separately on an untouched color dashcam set.

---

## 3. Phase 3 — Human Review Dataset ([HUMAN_REVIEW_MANIFEST.csv](file:///Users/amresh/Desktop/SIH/models/classification/HUMAN_REVIEW_MANIFEST.csv))

Created a non-destructive audit manifest of **`2,703` rows (`861` unique source groups)** without modifying any original labels:
- Columns: `image_path`, `split_v1`, `current_label`, `source_group`, `is_grayscale`, `mean_luma`, `border_black_pct`, `reason_for_review`, `suggested_label`, `recommendation_confidence`.
- Reason flags include: `TAXONOMY_AMBIGUOUS_MIXED_CLASS`, `SPEED_BUMP_OR_NON_DEFECT_KEYWORD_IN_DAMAGED_ROAD`, `CROSS_CLASS_NEAR_DUPLICATE`, `BAKED_IN_ROTATION_BORDER`, `EXTREME_UNDEREXPOSURE`, `EXTREME_OVEREXPOSURE`, and `TRAINVAL_MODEL_DISAGREEMENT` (strictly computed on `train` + `val` only).
- Visual review galleries saved in [models/classification/reports/remediation/](file:///Users/amresh/Desktop/SIH/models/classification/reports/remediation):
  - [review_gallery_artifacts.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/remediation/review_gallery_artifacts.png)
  - [review_gallery_mixed_vs_damaged.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/remediation/review_gallery_mixed_vs_damaged.png)
  - [review_gallery_label_noise.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/remediation/review_gallery_label_noise.png)

---

## 4. Phase 5 — Staged Dataset V2 Manifest ([DATASET_V2_MANIFEST.json](file:///Users/amresh/Desktop/SIH/models/classification/DATASET_V2_MANIFEST.json))

Built via [build_dataset_v2.py](file:///Users/amresh/Desktop/SIH/models/classification/src/build_dataset_v2.py) ([dataset_v2_comparison.png](file:///Users/amresh/Desktop/SIH/models/classification/reports/remediation/dataset_v2_comparison.png)):

1. **Objective Artifact Removal (`2,247` / `6,113` images removed; `3,866` clean images retained):**
   - `281` blackouts (`mean_luma <= 25` or `>=50%` pure black), `97` washouts (`mean_luma >= 225` or `>=50%` pure white), `2,147` severe rotation borders (`border_black_pct >= 15%`).
2. **Quarantined Pending Taxonomy/Human Sign-Off:**
   - `29` `Mixed Issues` groups (`191` raw images)
   - `26` `Damaged Road` speed-bump keyword groups (`151` raw images)
3. **Group-Level Deduplication (`1` cleanest canonical image per clean `leakage_group`) — Zero Train/Val/Test Leakage:**
   - Preserved V1's leakage-free `train / val / test` group assignments (`train_val=0`, `train_test=0`, `val_test=0` overlaps):

| V2 Canonical 4-Class Core | Total Groups | Train | Val | Test |
|---|---:|---:|---:|---:|
| **Broken Road Sign Issues** | 682 | 484 | 101 | 97 |
| **Pothole Issues** | 546 | 382 | 79 | 85 |
| **Damaged Road Issues** *(excl. 26 speed-bump grps)* | 84 | 61 | 11 | 12 |
| **Illegal Parking Issues** | 43 | 31 | 7 | 5 |
| **Total V2 Core Canonical Groups** | **1,355** | **958** | **198** | **199** |

4. **Separate Untouched External Color Domain Validation Set:**
   - Indexed **`174` untouched color Indian dashcam frames** from `data/rad_dataset` (`valid` + `test` splits): `149` containing `RoadDamages` and `28` containing `SpeedBump` (to measure real-world color dashcam generalization & speed-bump false-positive rate!).
