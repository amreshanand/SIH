# UrbanSense AI — Road-Issue Classification Taxonomy Proposal (V2)

**Date:** 2026-12-17  
**Status:** Proposed for Human Sign-Off (No raw labels modified)

---

## 1. Evaluation of the Current 5-Class Single-Label Taxonomy

Forensic inspection of all `6,113` images (`1,422` unique source groups) and `140` V1 test errors revealed that three of the five classes do **not** have mutually exclusive visual boundaries:

| Current Class | Unique Source Groups | Visual Definition Integrity | Empirical Issues Observed |
|---|---:|---|---|
| **Broken Road Sign Issues** | 694 | **Strong** (`F1 = 0.9963`) | Visually distinct vertical street signs (bent, faded, graffitied, knocked down). Minimal overlap (`1` FN, `1` FP). `99.6%` color RGB. |
| **Illegal Parking Issues** | 43 | **Moderate–Strong** (`F1 = 0.9730`) | Visually distinct vehicle/parking-bay/curb scenes, though `10` groups come from a single PKLot time-lapse camera (`2012-12-08` / `2012-12-12`). Needs more street-level Indian bus-lane diversity. |
| **Pothole Issues** | 546 | **Moderate** (`F1 = 0.8785`) | Well-defined concave road cavities, but `100%` grayscale in raw data and visually overlaps with cracked-road & mixed-defect photos (`68` FN, `54` FP). |
| **Damaged Road Issues** | 110 | **Broken / Heterogeneous** (`F1 = 0.5957`) | Contains **at least 3 distinct visual concepts**: (1) **26 source groups (`23.6%`) of speed bumps / rubber road humps** (e.g. `GRP-0697`, `GRP-0738`, `GRP-0785`, `GRP-0791`), (2) white chevron road markings (`GRP-0758`), and (3) surface cracking/potholes (`34 / 106` test samples predicted as `Pothole`). |
| **Mixed Issues** | 29 | **Ill-Posed** (`F1 = 0.1319`) | Only `29` unique source photos (`20` train / `4` val / `5` test). Depicts co-occurring defects (potholes + alligator cracks like `GRP-0849`/`GRP-0853`, sign + pothole like `GRP-0857`, vehicle + damaged curb like `GRP-0862`). Mutually exclusive single-label classification cannot separate `Mixed` from `Pothole` (`74.1%` predicted as `Pothole`) or `Damaged Road` (`58` FPs routed into `Mixed`). |

---

## 2. Evaluation of Options for `Mixed Issues`

### Option A — Remove `Mixed Issues` as an Independent Single-Label Class (Recommended Immediate Baseline)
- **How it works:** Quarantine `Mixed Issues` (`29` groups) for human decomposition into clean single-label buckets or multi-label annotations, and train a clean **4-Class Classifier** (`Pothole`, `Surface Road Damage`, `Broken Road Sign`, `Illegal Parking`) on clean canonical source groups.
- **Pros:** Immediately eliminates the `58` false positives (`30%` of all V1 errors were `Pothole -> Mixed`, `11.4%` were `Damaged Road -> Mixed`) and removes an ill-defined `29`-group class.
- **Cons:** Does not explicitly signal simultaneous multi-defect frames unless converted to multi-label (Option B).

### Option B — Convert to a Multi-Label Classification Formulation (Recommended Target Production Architecture)
- **How it works:** Replace the 5-way mutually exclusive `Softmax` (`CrossEntropyLoss`) with **4 independent binary sigmoid heads** (`BCEWithLogitsLoss`):
  1. `pothole`
  2. `road_surface_damage` (cracking, rutting, edge break, alligator cracking)
  3. `broken_road_sign`
  4. `illegal_parking`
- **How `Mixed Issues` maps cleanly:** Every image currently labeled `Mixed Issues` (`29` groups) is reviewed once by a human annotator and assigned its true active binary flags (e.g., `GRP-0853` → `[pothole=1, road_surface_damage=1]`; `GRP-0857` → `[pothole=1, broken_road_sign=1]`). At inference time, a frame is reported as **"Mixed / Multiple Issues"** whenever `>= 2` heads exceed their calibrated thresholds!
- **Pros:** Mathematically solves the `Mixed Issues` contradiction; preserves all `29` source scenes without wasting data; matches real-world bus dashcams where potholes and cracks frequently co-occur.
- **Cons:** Requires human multi-label verification of the `29` `Mixed` groups (and borderline `Damaged Road` / `Pothole` samples) in `HUMAN_REVIEW_MANIFEST.csv`.

### Option C — Replace with Finer-Grained Defect Labels
- **How it works:** Split `Damaged Road Issues` into `Surface Cracks / Rutting` vs. `Speed Bump (Non-Defect)` (and align with UrbanSense `edge/detection/classes.py` 9-class vocabulary: `pothole`, `longitudinal_crack`, `transverse_crack`, `alligator_crack`, `edge_break`, `rutting`, `surface_wear`, `patch_failure`, `utility_cover_damage`).
- **Verdict:** Splitting `Speed Bump` out of `Damaged Road` is **mandatory** (26 intact speed-bump groups are currently mislabeled as `Damaged Road`!). However, splitting cracks into 9 sub-types at image level without bounding boxes is premature until bus-dashcam sample counts exceed `150+` unique source groups per subclass.

---

## 3. Recommended V2 Taxonomy (Two-Step Evolution)

### Step 1 (Immediate V2 Clean Single-Label Benchmark — Zero Unverified Relabeling)
Use a **4-Class Clean Taxonomy** (`Pothole`, `Surface Road Damage [excl. Speed Bumps]`, `Broken Road Sign`, `Illegal Parking`), quarantining `Mixed Issues` (`29` groups) and the `26` speed-bump-keyword `Damaged Road` groups in `HUMAN_REVIEW_MANIFEST.csv` until human review confirms each item.

### Step 2 (Production V2.1 Multi-Label Architecture — Post Human Review)
Upgrade the 4 clean classes into **4 binary multi-label heads** (`pothole`, `surface_road_damage`, `broken_road_sign`, `illegal_parking`) + optional **`speed_bump`** auxiliary class (if municipal teams wish to distinguish speed bumps from potholes rather than discarding them):

| V2 Head / Class | Visual Definition (Inclusion Criteria) | Exclusion Criteria (Not This Class) | UrbanSense Adapter Mapping |
|---|---|---|---|
| `pothole` | Distinct concave cavity, depression, or missing asphalt patch exposing sub-base | Intact speed bumps, manhole covers, hairline surface cracks with no cavity | `pothole` |
| `surface_road_damage` | Alligator cracking, longitudinal/transverse cracks, edge break, rutting, severe surface wear | Intact rubber/asphalt speed bumps (`GRP-0697`, `GRP-0738`), painted road markings (`GRP-0758`) | `damaged_road` |
| `broken_road_sign` | Damaged, bent, knocked-over, rusted, faded, or graffitied traffic/road signage | Intact signs without visible damage (unless separate healthy negative class added) | `broken_road_sign` |
| `illegal_parking` | Vehicles parked in no-parking zones, bus bays, sidewalks, crosswalks, or blocking lanes | Normal moving traffic or properly parked vehicles in marked parking lots | `illegal_parking` |
| *(Optional)* `speed_bump` | Intact rubber/concrete/painted speed breakers or humps (currently 26 groups inside `Damaged Road`) | Actual potholes or broken asphalt | *Suppressed / Non-defect* (`speed_breaker` exclusion in `edge/detection/classes.py`) |

> **Critical Alignment Note:** UrbanSense AI's edge module (`edge/detection/classes.py`) **already** defines `speed_breaker` under `NEGATIVE_EXCLUSION_CLASSES` to prevent speed bumps from generating false pothole alerts! Removing those `26` speed-bump groups from `Damaged Road Issues` aligns the image classifier directly with the production edge pipeline's negative-exclusion rules.
