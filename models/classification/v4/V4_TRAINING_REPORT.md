# UrbanSense AI — V4 Training Report

- **Selected Model:** `v4_exp2_mobilenet_v3_large_roi` (`mobilenet_v3_large`)
- **Dataset:** Strictly fresh multi-source V4 (`0` RAD / legacy Kaggle files, group-split by source video / uploader).
- **Experiments:** 4 ROI-trained architectures + 1 full-frame ablation (`mobilenet_v3_small`).

| Experiment | Architecture | Input | Params | Size (MB) | Best Epoch | Val Macro-F1 | Val Clean-Road FP |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `v4_exp1_mobilenet_v3_small_roi` | `mobilenet_v3_small` | ROI | 1,522,981 | 5.93 | 3 | **0.8255** | 0.0667 |
| `v4_exp2_mobilenet_v3_large_roi` | `mobilenet_v3_large` | ROI | 4,208,437 | 16.25 | 15 | **0.8864** | 0.0222 |
| `v4_exp3_efficientnet_b0_roi` | `efficientnet_b0` | ROI | 4,013,953 | 15.59 | 12 | **0.8809** | 0.0 |
| `v4_exp4_resnet18_roi` | `resnet18` | ROI | 11,179,077 | 42.72 | 9 | **0.8642** | 0.0148 |
| `v4_exp5_mobilenet_v3_small_fullframe` | `mobilenet_v3_small` | Full-Frame | 1,522,981 | 5.94 | 1 | **0.7361** | 0.2667 |
