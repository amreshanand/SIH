# UrbanSense AI — V4 Independent Held-Out Evaluation Report

- **Test Samples:** `378` (held-out source videos & uploaders)
- **Winning Model:** `mobilenet_v3_large` (`ROI`)
- **Accuracy:** **`89.42%`** | **Macro-F1:** **`0.8695`** | **Weighted-F1:** `0.8852`
- **Calibration:** Temp=`0.8`, ECE=`0.0434`, Brier=`0.147`
- **Safety False-Positive Rates:** Clean-Road FP=`8.21%` (gated `2.99%`), Speed-Breaker FP=`2.22%`
- **Runtime Latency:** CPU=`6.32 ms`, MPS=`1.85 ms`, Size=`16.25 MB`

## Per-Class Performance

| Class | Precision | Recall | F1-Score | Support |
| :--- | :---: | :---: | :---: | :---: |
| `POTHOLE` | 0.9247 | 0.9926 | 0.9574 | 136 |
| `DAMAGED_ROAD` | 0.8438 | 0.4909 | 0.6207 | 55 |
| `BROKEN_ROAD_SIGN` | 1.0000 | 1.0000 | 1.0000 | 32 |
| `ILLEGAL_PARKING` | 0.7778 | 1.0000 | 0.8750 | 21 |
| `CLEAN_ROAD` | 0.8723 | 0.9179 | 0.8945 | 134 |

## Model & ROI Ablation Summary

| Checkpoint | Mode | Acc | Macro-F1 | Clean FP | Speed-Breaker FP | CPU ms | Size MB |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `v4_exp1_mobilenet_v3_small_roi.pt` | ROI | 0.8757 | 0.8695 | 0.1194 | 0.0444 | 2.48 | 5.93 |
| `v4_exp2_mobilenet_v3_large_roi.pt` | ROI | 0.8942 | 0.8695 | 0.0821 | 0.0222 | 6.32 | 16.25 |
| `v4_exp3_efficientnet_b0_roi.pt` | ROI | 0.8968 | 0.8682 | 0.0075 | 0.0000 | 11.35 | 15.59 |
| `v4_exp4_resnet18_roi.pt` | ROI | 0.8783 | 0.8634 | 0.0821 | 0.1111 | 9.46 | 42.72 |
| `v4_exp5_mobilenet_v3_small_fullframe.pt` | FULL_FRAME | 0.6984 | 0.6989 | 0.3731 | 0.6222 | 4.0 | 5.94 |
| `v4_exp2_mobilenet_v3_large_roi.pt` (same weights, FF eval) | FULL_FRAME | 0.7249 | 0.6795 | 0.1119 | 0.1333 | 6.24 | 16.25 |

## Source & Lighting Breakdown

| Slice | Count | Accuracy |
| :--- | :---: | :---: |
| Source: `Mendeley-tp95cdvgm8` | 36 | 1.0000 |
| Source: `RDD2022-China_MotorBike` | 44 | 1.0000 |
| Source: `RoadDefects-ISeg` | 204 | 0.8284 |
| Source: `Wikimedia-DamagedSigns` | 32 | 1.0000 |
| Source: `Wikimedia-IllegalParking` | 21 | 1.0000 |
| Source: `Wikimedia-Mumbai-Video` | 6 | 0.1667 |
| Source: `Zenodo-IndianRuralDashcam2025` | 35 | 1.0000 |
| Lighting: `daylight` | 376 | 0.8936 |
| Lighting: `low_light_dusk` | 2 | 1.0000 |
