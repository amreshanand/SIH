# UrbanSense AI — Road-Issue Image Classification Audit

**Audit Date:** 2026-12-17  
**Workspace:** `models/classification/`  
**Repository Root:** `/Users/amresh/Desktop/SIH`

---

## 1. Repository & Existing Workspace Inspection

### Existing Repository Structure
- `edge/`: Real-time bus edge pipeline (`edge/main.py`, `edge/inference/yoloframe.py`, `edge/detection/classes.py`, `edge/segmentation/`, `edge/tracking/`, `edge/validation/`).
- `backend/`: FastAPI + async SQLAlchemy + PostgreSQL/PostGIS API server (`backend/app/`).
- `frontend/`: Next.js 16 dashboard (`frontend/app/`).
- `models/training/`: Existing YOLOv8 object detection training scripts (`rad_train.py`, `rdd2022_train.py`, `selection_report.json`).
- `models/classification/`: Newly initialized ML workspace containing only `data/raw/` and `.venv/`. No pre-existing classification scripts or checkpoints were present.

### Reusability of Existing Training Scripts
- `models/training/rad_train.py` and `models/training/rdd2022_train.py` are **Ultralytics YOLOv8 object-detection pipelines** (requiring bounding-box YOLO `.txt` labels and `data.yaml`).
- They **cannot** be directly reused for folder-based 5-class image classification.
- Useful takeaways preserved from `rad_train.py`: explicit device selection, reproducible reporting (`selection_report.json`), and keeping custom road-damage classification cleanly separated from YOLO detection.

---

## 2. Environment, Hardware & Compatibility Check

| Component | Verified Value |
|---|---|
| OS / Machine | macOS (Apple Silicon — MacBook Pro M4 Pro) |
| System Memory | 16 GiB (`17,179,869,184` bytes) |
| Disk Space | 460 GiB total, **335 GiB available** (`24%` used) |
| Virtual Env Python | `3.12.16` (`models/classification/.venv/bin/python`) |
| PyTorch | `2.16.0` |
| Torchvision | `0.29.2` |
| Pillow | `13.0.0` |
| Apple MPS | `built=True`, `available=True` (verified tensor ops on `mps`) |
| Pretrained Weights | `MobileNet_V3_Large_Weights.IMAGENET1K_V2` & `MobileNet_V3_Small_Weights.IMAGENET1K_V1` downloaded & cached successfully |
| Additional Packages Installed in `.venv` | `scikit-learn 1.10.0`, `matplotlib 3.11.2`, `seaborn 0.13.2`, `pandas 3.1.2`, `PyYAML 6.0.5`, `tqdm 4.70.2`, `ImageHash 5.0.3` |

---

## 3. Dataset Inspection (`models/classification/data/raw/`)

### Observed Directory Layout
The extracted Kaggle dataset (`programmerrdai/road-issues-detection-dataset`) sits under `models/classification/data/raw/data/`:

#### Included (5 Target Road-Issue Classes under `data/Road Issues/`)
| Raw Folder Name (exact) | Canonical Class Name | Total Files | Valid Images | Corrupt |
|---|---|---|---|---|
| `Pothole Issues` | `Pothole Issues` | 3,348 | 3,348 | 0 |
| `Broken Road Sign Issues` | `Broken Road Sign Issues` | 1,793 | 1,793 | 0 |
| `Damaged Road issues` *(lowercase `i`)* | `Damaged Road Issues` | 677 | 677 | 0 |
| `Mixed Issues` | `Mixed Issues` | 191 | 191 | 0 |
| `Illegal Parking Issues` | `Illegal Parking Issues` | 104 | 104 | 0 |
| **Total (5 target classes)** | — | **6,113** | **6,113** | **0** |

#### Excluded (Under `data/Public Cleanliness + Environmental Issues/`)
- `Littering Garbage on Public Places Issues`: 1,419 files (excluded per objective)
- `Vandalism Issues`: 2,128 files (excluded per objective)

### Image Properties & Integrity
- **Formats:** 100% `.jpg` (`6,113 / 6,113`).
- **Color Mode:** 100% `RGB` (`6,113 / 6,113`).
- **Resolution:** Uniform `640 × 640` pixels (`min=640, median=640, max=640` for both width and height).
- **Corrupt / Unreadable Files:** `0`.
- **Annotations:** Folder-based single-label classification only (no bounding-box annotations).

---

## 4. Duplicate, Augmentation & Data-Leakage Risk Analysis

A critical finding during filename and hash inspection:

1. **Roboflow Augmented Copies (Major Leakage Risk):**
   - Nearly all filenames follow Roboflow's export naming `<source_prefix>.rf.<32-char-hash>.jpg`.
   - Across the 6,113 files, there are only **1,425 unique `.rf.` prefixes** (`1,226` prefixes have multiple augmented versions, averaging `2.26x` to `6.59x` copies per original image):
     - `Broken Road Sign Issues`: **695** source groups → 1,793 images (2.58x)
     - `Damaged Road issues`: **110** source groups → 677 images (6.15x)
     - `Illegal Parking Issues`: **46** source groups → 104 images (2.26x)
     - `Mixed Issues`: **29** source groups → 191 images (6.59x)
     - `Pothole Issues`: **546** source groups → 3,348 images (6.13x)
   - **Why this matters:** A naive image-level stratified split would leak augmented variants of the same original photo across train, validation, and test sets, producing artificially inflated accuracy.
2. **Exact & Perceptual Hashes:**
   - Exact SHA-256 byte duplicates: `0`
   - Exact 64×64 pixel-hash duplicates: `0`
   - Exact 8×8 dHash collisions: `65` groups (`70` extra files), including `2` cross-class dHash collisions (`Damaged Road issues/373_jpg...` vs `Pothole Issues/281_jpg...` with pixel MAE `33.55`, and `Mixed Issues/434_jpg...` vs `Pothole Issues/249_jpg...` with pixel MAE `11.37`).
   - Only `1` generic filename prefix (`maxresdefault_jpg`) appeared in two classes (`Broken Road Sign Issues` and `Illegal Parking Issues`), and those two images are visually unrelated (`dHash` Hamming distance = `33`).

### Mitigation Strategy for Preprocessing & Splitting
- Group images by `(class_name, source_prefix)` AND merge near-duplicate connected components detected via perceptual hashing (pHash + dHash within strict Hamming distance thresholds) using Union-Find.
- Perform **group-aware stratified splitting** (`70%` train / `15%` val / `15%` test) over source groups so that **all augmented variants or near-duplicates of a source photo remain strictly in a single split**.
- Address the severe class imbalance (`3,348` Pothole vs `104` Illegal Parking, ~32:1 image ratio / ~19:1 group ratio in `Mixed Issues` 29 groups vs `Broken Road Sign` 695 groups) in controlled experiments comparing standard training vs. class-weighted / balanced sampling.
