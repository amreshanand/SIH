# UrbanSense AI — V4 Error Analysis

Analyzed `378` held-out test images/ROIs (`v4/reports/error_gallery_v4.png`).

## Key Confusion Pairs

- `DAMAGED_ROAD` misclassified as `CLEAN_ROAD`: **17** sample(s)
- `DAMAGED_ROAD` misclassified as `POTHOLE`: **11** sample(s)
- `CLEAN_ROAD` misclassified as `ILLEGAL_PARKING`: **6** sample(s)
- `CLEAN_ROAD` misclassified as `DAMAGED_ROAD`: **5** sample(s)
- `POTHOLE` misclassified as `CLEAN_ROAD`: **1** sample(s)

## Mitigations & Human-Review Safeguards
- Confidence/margin gating (`OUT_OF_SCOPE`/`UNKNOWN`) catches ambiguous dusk, glare, and uncropped scenes (`OOS coverage`: `0.9233`).
- `ROAD_REGION_ROI` + `YOLO_ROI` prevents distant buildings/sky/vehicles from triggering false pavement defect alerts.
