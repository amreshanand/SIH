# UrbanSense AI — V4 Dataset Audit & Provenance Report

- **Total Retained Samples:** **`2668`** across **920** source/hash-isolated components.
- **Excluded Legacy Sources Confirmed:** `0` images loaded from `data/rad_dataset/`, `models/classification/data/raw/`, or `models/classification/data/v2/`.
- **Leakage Check:** Union-Find over `source_group` (video ID / Wikimedia uploader / Roboflow original stem / sequential ID block) + near-duplicate `dhash` (`hamming <= 6`) guarantees zero cross-split leakage.

## Class & Split Distribution

| Class | Train | Val | Test | Total |
| :--- | :---: | :---: | :---: | :---: |
| `POTHOLE` | 631 | 136 | 136 | **903** |
| `DAMAGED_ROAD` | 407 | 56 | 55 | **518** |
| `BROKEN_ROAD_SIGN` | 148 | 32 | 32 | **212** |
| `ILLEGAL_PARKING` | 98 | 21 | 21 | **140** |
| `CLEAN_ROAD` | 626 | 135 | 134 | **895** |

- **Hard-Negative Speed Breakers Included (`CLEAN_ROAD`):** `301` (`{'train': 210, 'val': 46, 'test': 45}`)
- **Filtered/Rejected Candidates:** `{'grayscale_or_archival': 109, 'archival_or_document': 6, 'wm_quality_or_scan': 24, 'wm_parking_no_vehicle_detected': 10}`

## Fresh Source Breakdown

- `RoadDefects-ISeg`: **907** samples
- `RDD2022-China_MotorBike`: **663** samples
- `Mendeley-tp95cdvgm8`: **317** samples
- `Zenodo-IndianRuralDashcam2025`: **240** samples
- `Wikimedia-DamagedSigns`: **212** samples
- `Wikimedia-IllegalParking`: **140** samples
- `Wikimedia-Mumbai-Video`: **90** samples
- `Mendeley-Bangalore-Dashcam`: **71** samples
- `Wikimedia-Pothole-Video`: **17** samples
- `Wikimedia-PotholesIndia`: **11** samples
