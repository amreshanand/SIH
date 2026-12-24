# RDD2022 India-Only Dataset Preparation Report

> **Status:** **PREPARED & VERIFIED — AWAITING TRAINING APPROVAL**
> **Generated:** `2026-12-24T04:45:57Z`
> **Training Executed:** **NO** *(strictly halted before model training per post-audit authorization rules)*
> **Script:** `scripts/prepare_rdd2022_india.py`

---

## 1. Archive Acquisition & Integrity Verification

| Check | Expected | Actual | Result |
|---|---|---|---|
| **Archive File** | `RDD2022_released_through_CRDDC2022.zip` | `RDD2022_released_through_CRDDC2022.zip` | `PASS` |
| **Byte Size** | `13,264,172,619` | `13,264,172,619` | `PASS` |
| **MD5 Checksum** | `b62bd51d2ffcfaa76c60f234f0cc2bb3` | `b62bd51d2ffcfaa76c60f234f0cc2bb3` | `PASS` |
| **SHA-256 Checksum** | *(computed locally)* | `5d230a2941e8f2ac5fbca1a0faddee393314368dd17f9304effc11ec532845b6` | RECORDED |
| **Zip Central Directory** | Readable | `7` entries | `PASS` |
| **India Entries** | `India/train` + `India/test` | `17,371` inner files extracted (`0.656 GB`; `1` outer zip entry) | PASS |
| **Nested Zip Present** | Checked | `['RDD2022/India.zip']` | INFO |

Top-level archive folders detected: `['RDD2022']`

---

## 2. Image & Annotation Integrity Audit

| Metric | Count | Details |
|---|---:|---|
| **Official `India/train/images`** | `7,706` | Labeled source pool |
| **Official `India/train/annotations/xmls`** | `7,706` | Pascal VOC XML files |
| **Images Missing XML** | `0` | — |
| **Orphan XMLs Missing Image** | `0` | — |
| **Corrupt / Unreadable Train Images** | `0` | Full PIL verify + decode |
| **XML Parse Errors** | `0` | — |
| **XML vs Actual Dimension Mismatches** | `0` | Converted using **actual decoded PIL size** |
| **Valid YOLO Bounding Boxes** | `6,831` | Written to `labels/{train,val,test}/` |
| **Minor OOB Boxes Clipped (≤2px or partial)** | `0` | Clamped to `[0, W] x [0, H]` |
| **Invalid Boxes Rejected** | `0` | See `reports/integrity_report.json` |
| **Unknown XML Class Labels Skipped** | `1372` | See table below |
| **Empty-Label (Background) Train Images** | `4,483` | Valid negative road frames kept |
| **Official `India/test/images` (Unlabeled)** | `1,959` | Stored separately in `images/official_test_unlabeled/` |
| **Corrupt Official Test Images** | `0` | Full PIL verify + decode |

Top image resolutions (`train`): `[('720x720', 7706)]`

---

## 3. Raw XML Labels & Class Mapping Compatibility

### Raw `<name>` tags in India XMLs
| Raw XML Label | Count | Mapped Class ID |
|---|---:|---|
| `D00` | `1,555` | `0` |
| `D01` | `179` | `UNKNOWN/SKIPPED` |
| `D0w0` | `1` | `UNKNOWN/SKIPPED` |
| `D10` | `68` | `1` |
| `D11` | `45` | `UNKNOWN/SKIPPED` |
| `D20` | `2,021` | `2` |
| `D40` | `3,187` | `3` |
| `D43` | `57` | `UNKNOWN/SKIPPED` |
| `D44` | `1,062` | `UNKNOWN/SKIPPED` |
| `D50` | `28` | `UNKNOWN/SKIPPED` |

### Canonical Mapping (`models/training/rdd2022_train.py` & `edge/detection/classes.py`)
| Class ID | YOLO Name (`rdd2022_india.yaml`) | Canonical Edge Class | Total Boxes | Images Containing Class | Frac in Bottom 30% (`yc≥0.70`) | Median `yc` |
|---:|---|---|---:|---:|---:|---:|
| `0` | `D00_Longitudinal_Crack` | `longitudinal_crack` | `1,555` | `1,109` | `0.8341` | `0.7931` |
| `1` | `D10_Transverse_Crack` | `transverse_crack` | `68` | `60` | `0.8529` | `0.7851` |
| `2` | `D20_Alligator_Crack` | `alligator_crack` | `2,021` | `1,758` | `0.9357` | `0.8167` |
| `3` | `D40_Pothole_Rutting` | `pothole` | `3,187` | `1,530` | `0.6536` | `0.7465` |

> **Comparison vs `data/rad_dataset/`:** `rad_dataset` had only `330` positive `RoadDamages` train images with `90%+` of boxes in the bottom 30% (`yc median = 0.87`). Verify RDD2022 India's `D40_Pothole_Rutting` box count and vertical distribution above before deciding on ROI cropping vs full-frame training.

---

## 4. Duplicate, Near-Duplicate & Sequence Leakage Audit

| Metric | Value |
|---|---:|
| **Exact SHA-256 Duplicate Groups (within `train`)** | `0` (`0` extra copies) |
| **64-bit dHash Threshold (Hamming ≤)** | `4` + pixel **MAE ≤ `8.0`** |
| **dHash Candidate Pairs / Confirmed True Near-Dup Edges** | `5,857` candidates → **`192` confirmed** |
| **Total Unique Clusters** | `7,535` |
| **Multi-Image Clusters** | `101` (`272` images; max size `12`) |
| **Exact SHA-256 Overlap (`train` vs `official_test_unlabeled`)** | `0` |
| **Cross-Split SHA-256 Overlaps (`train`/`val`/`test`)** | **`0`** |
| **Cross-Split Cluster Overlaps (`train`/`val`/`test`)** | **`0`** |

> **Video/Source-Level Leakage Caveat:** RDD2022 India filenames (`India_000000.jpg`–`India_009870.jpg`) do **not** include original video IDs or GPS timestamps. We mitigated exact and near-duplicate leakage via SHA-256 + 64-bit dHash (`Hamming ≤ 4`) + `64×64` RGB pixel `MAE ≤ 8.0` connected-component clustering prior to splitting, **but** visually distinct consecutive frames along the same road trip cannot be grouped without original sequence metadata. This limitation is recorded honestly.

---

## 5. Deterministic Split Verification (`70% / 15% / 15%`, Seed `42`)

| Split | Images | Background | Total Boxes | Clusters | D00 | D10 | D20 | D40 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `train` | `5,392` | `3,139` | `4,747` | `5,275` | `1,115` | `50` | `1,411` | `2,171` |
| `val` | `1,157` | `672` | `1,066` | `1,126` | `230` | `9` | `313` | `514` |
| `test` | `1,157` | `672` | `1,018` | `1,134` | `210` | `9` | `297` | `502` |

---

## 6. Training Script & Pipeline Compatibility

| Check | Result |
|---|---|
| **Portable YAML (`path: .`)** | `PASS` (`data/rdd2022_processed/rdd2022_india.yaml`) |
| **Matches `models/training/rdd2022_train.py` classes** | `PASS` |
| **Edge `normalize_road_damage_class()` mapping** | `PASS` (`{0: 'longitudinal_crack', 1: 'transverse_crack', 2: 'alligator_crack', 3: 'pothole'}`) |
| **Ultralytics `check_det_dataset()` (no training)** | `PASS` (`nc=4`) |
| **Notes / Errors** | `None` |

---

## 7. Licensing Summary

See [RDD2022_LICENSING_RECORD.md](./RDD2022_LICENSING_RECORD.md).
- User approved Figshare download under **`CC BY 4.0`** (`2026-12-23`).
- Figshare API v2 returned `license: null`; official `sekilab/RoadDamageDetector` specifies **`CC BY-SA 4.0`**.
- **Conservative compliance policy:** Attribution + **`CC BY-SA 4.0`** share-alike compatibility adopted for any redistributed dataset derivatives.

---

## 8. Generated Artifacts Index

- Manifest (JSON / CSV): `data/rdd2022_processed/dataset_manifest.json`, `data/rdd2022_processed/dataset_manifest.csv`
- Integrity Report: `data/rdd2022_processed/reports/integrity_report.json`
- Class Distribution Report: `data/rdd2022_processed/reports/class_distribution_report.json`
- Split Verification Report: `data/rdd2022_processed/reports/split_verification_report.json`
- Licensing Record: `data/rdd2022_processed/reports/licensing_record.json`, `project-tracker/reports/RDD2022_LICENSING_RECORD.md`
- Dataset YAML: `data/rdd2022_processed/rdd2022_india.yaml`

---

## 9. Training Gate

**STOPPED BEFORE TRAINING.** No YOLO training run, fine-tuning, or promotion to `models/road_damage.pt` has been performed. Explicit user approval is required before launching any training experiment.
