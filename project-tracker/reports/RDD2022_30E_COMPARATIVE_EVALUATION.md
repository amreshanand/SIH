# RDD2022 India 3-Class YOLOv8n — 30-Epoch Comparative Evaluation Report

> **Status:** **BOTH 30-EPOCH EXPERIMENTS COMPLETED & TEST-EVALUATED — NO MODEL PROMOTED**
> **Generated:** `2026-12-24`
> **Production Weights (`models/road_damage.pt`):** **ABSENT / UNCHANGED / NOT PROMOTED** *(awaiting explicit user review & promotion decision)*
> **Primary Evidence:** `models/runs/rdd2022_30e_comparative_test_eval.json`

---

## 1. Execution Status

| Experiment | Run ID | Epochs Completed | Result | Duration | `best.pt` Size / SHA-256 |
|---|---|---:|---|---|---|
| **Exp A — Full-Frame (`720×720`)** | `rdd2022_full_3cls_640_30e` | **`30 / 30`** (`best_ep=30`) | **`PASS`** | `5,309.88 s` (`1h 28m 30s`) | `6.20 MB` / `e87a50fb853b8ebe8443fcd59480cfa22601db562539255ee4b1bd25277e602e` |
| **Exp B — Bottom-50% ROI (`720×360`)** | `rdd2022_roi50_3cls_640_30e` | **`30 / 30`** (`best_ep=30`) | **`PASS`** | `6,118.71 s` (`1h 42m 0s`*) | `6.18 MB` / `8f9792eb9872d9c20d1f36be830aa2c39b795a7f6e71b89ccde61b0f68e4c464` |

*\*Exp B epoch 1 logged `1,340.25 s` wall clock (brief macOS sleep/pause during epoch 1); epochs 2–30 ran steadily at `~162 s/epoch` (~`81 min` active compute).*

---

## 2. Identical Approved Configuration & Hardware

- **Base Weights:** `models/yolov8n.pt` (SHA-256 `f59b3d833e2ff32e194b5bb8e08d211dc7c5bdf144b90d2c8412c47ccfc83b36`)
- **Classes (`nc=3`):** `0: D00_Longitudinal_Crack`, `1: D20_Alligator_Crack`, `2: D40_Pothole_Rutting` (`D10` excluded only in derived copies; original 4-class `data/rdd2022_processed/` untouched)
- **Splits (`seed=42`, `0` cross-split SHA-256/cluster overlaps):** `5,392` train / `1,157` val / `1,157` test
- **Training Params:** `epochs=30`, `patience=0`, `imgsz=640`, `batch=8`, `workers=2`, `seed=42`, `deterministic=True`, `cache=False`, `device=mps`
- **Hardware / Software:** Apple M4, `macOS-27.2.1-arm64`, `16.0 GB` unified RAM, Python `3.12.16`, `torch==2.16.0`, `ultralytics==8.4.254`
- **Commands:**
  - Exp A: `.venv/bin/python scripts/run_rdd2022_experiment.py --data data/rdd2022_exp_full_3cls/data.yaml --name rdd2022_full_3cls_640_30e --weights models/yolov8n.pt --epochs 30 --imgsz 640 --batch 8 --workers 2 --seed 42 --device mps`
  - Exp B: `.venv/bin/python scripts/run_rdd2022_experiment.py --data data/rdd2022_exp_roi50_3cls/data.yaml --name rdd2022_roi50_3cls_640_30e --weights models/yolov8n.pt --epochs 30 --imgsz 640 --batch 8 --workers 2 --seed 42 --device mps`
  - Eval: `.venv/bin/python scripts/evaluate_rdd2022_30e_test.py`

---

## 3. Training Curves & Validation Summary (`best.pt` = Epoch 30 for Both)

| Metric | Exp A — Full-Frame (`1,057` val boxes) | Exp B — ROI-50% (`1,038` cropped val boxes*) |
|---|---:|---:|
| **All Losses Finite** | **`True`** | **`True`** |
| **Final Train Losses (`box / cls / dfl`)** | `1.76687 / 2.10704 / 1.75121` | `1.71608 / 1.92594 / 1.70495` |
| **Final Val Losses (`box / cls / dfl`)** | `1.97824 / 2.13287 / 1.91539` | `1.95551 / 2.07524 / 1.91517` |
| **Best Val Epoch (Ultralytics fitness)** | `30` (`mAP@50=0.3755`, `mAP@50-95=0.1656`) | `30` (`mAP@50=0.4016`, `mAP@50-95=0.1751`) |
| **Standalone Val `mAP@50` / `mAP@50-95`** | `0.3754` / `0.1655` | `0.4016` / `0.1750` |
| **Standalone Val `P / R / F1`** | `0.4448 / 0.3996 / 0.4210` | `0.4487 / 0.4319 / 0.4402` |
| **`D00` / `D20` / `D40` Val `mAP@50`** | `0.2357 / 0.5372 / 0.3532` | `0.2712 / 0.5720 / 0.3615` |
| **`last.pt` Size / SHA-256** | `6.20 MB` / `3c224e56...` | `6.18 MB` / `bc7113d9...` |

*\*Validation metrics above are native per-dataset and NOT the final comparison. Final comparison uses the identical held-out `720×720` test set below.*

---

## 4. Apples-to-Apples Held-Out TEST Evaluation (`1,157` Imgs, `1,009` Full `720×720` GT Boxes)

### Coordinate Mapping Protocol (Mandatory ROI Requirement)
- Bottom-50% crop covers original image rows `y = 360..720` (crop-local coordinates `y_roi = 0..360`).
- Every Exp B prediction was mapped back to original `720×720` pixel space via:
  `y1_orig = clamp(y1_roi + 360.0, 0, 720); y2_orig = clamp(y2_roi + 360.0, 0, 720)` (preserving `720×720` width/height).
- The **`1` test GT box wholly above `y=360`** was **NOT** removed — it remained in the `1,009`-box GT set and counted honestly as a **miss (`FN`)** (note: **both** Full-Frame and ROI-50% missed it at `conf=0.25`!).
- Identical evaluation protocol: `conf >= 0.001, nms_iou = 0.60, max_det = 300` for AP curves; `conf = 0.25, IoU = 0.50` for operating-point `TP/FP/FN` & confusion matrix.

### Aggregate Side-by-Side Test Comparison
| Metric | Exp A — Full-Frame | Exp B — ROI-50% (Mapped `720×720`) | Delta (ROI − Full) |
|---|---:|---:|---:|
| **Held-Out Test `mAP@50`** | `0.3830` | **`0.3953`** | **`+0.0123`** |
| **Held-Out Test `mAP@50-95`** | `0.1565` | **`0.1611`** | **`+0.0046`** |
| **Best-F1-Curve Macro `P / R / F1`** | `0.4708 / 0.3710 / 0.4076` | **`0.4768 / 0.3855 / 0.4214`** | **`+0.0138` F1** |
| **Op-Point (`conf=0.25`) `TP / FP / FN`** | `311 / 210 / 698` | **`339 / 245 / 670`** | **`+28 TP, +35 FP, -28 FN`** |
| **Op-Point (`conf=0.25`) Precision** | **`0.5969`** | `0.5805` | `-0.0164` |
| **Op-Point (`conf=0.25`) Recall** | `0.3082` | **`0.3360`** | **`+0.0278`** |
| **Op-Point (`conf=0.25`) F1** | `0.4065` | **`0.4256`** | **`+0.0191`** |
| **GT Box Wholly Above `y=360` (`1` total)** | `0 hit / 1 miss` | `0 hit / 1 miss` | Tied |
| **Test Wall Time (`1,157` imgs, batch 16)** | `10.50 s` (`110.20 FPS`) | **`5.86 s` (`197.35 FPS`)** | **`1.79×` faster** |
| **Speed (`pre / infer / post` ms/img)** | `0.656 / 0.366 / 5.880` (`6.902` ms) | **`0.362 / 0.317 / 2.900` (`3.579` ms)** | **`-3.323 ms/img`*** |
| **Checkpoint Size (`best.pt`)** | `6.20 MB` | **`6.18 MB`** | `-0.02 MB` |

*\*Live deployment on full `720×720` frames with ROI-50% adds a negligible `<0.2 ms` NumPy row-slice crop (`frame[360:, :]`).*

### Per-Class Held-Out Test AP (`1,009` Full-Frame GT Boxes)
| Class | GT Boxes | Full `mAP@50` | ROI-50% `mAP@50` | Delta `mAP@50` | Full `mAP@50-95` | ROI-50% `mAP@50-95` | Full Op `TP/FP/FN` (`F1`) | ROI Op `TP/FP/FN` (`F1`) |
|---|---:|---:|---:|---:|---:|---:|---|---|
| **`D00_Longitudinal_Crack`** | `210` | `0.2452` | **`0.2866`** | **`+0.0414`** | `0.0996` | **`0.1192`** | `35 / 38 / 175` (`0.2473`) | **`48 / 45 / 162` (`0.3168`)** |
| **`D20_Alligator_Crack`** | `297` | **`0.5491`** | `0.5266` | `-0.0225` | **`0.2444`** | `0.2368` | **`145 / 100 / 152` (`0.5351`)** | `142 / 103 / 155` (`0.5240`) |
| **`D40_Pothole_Rutting`** | `502` | `0.3548` | **`0.3727`** | **`+0.0179`** | `0.1255` | **`0.1273`** | `131 / 72 / 371` (`0.3716`) | **`149 / 97 / 353` (`0.3984`)** |

### Confusion Matrices (`conf=0.25, IoU=0.50` — Rows = Predicted, Cols = True `[D00, D20, D40, background]`)

**Exp A — Full-Frame:**
```text
             D00   D20   D40   bg
D00          35     1     0    37
D20           2   145     1    97
D40           1     2   131    69
bg          172   149   370     0
```

**Exp B — ROI-50% (Mapped to `720×720`):**
```text
             D00   D20   D40   bg
D00          46     2     1    44
D20           3   140     2   100
D40           2     1   149    94
bg          159   154   350     0
```
*(Notice inter-class confusion is extremely low for both models — `<10` total cross-defect confusions across all 1,009 boxes! Nearly all errors are missed small cracks/potholes → `bg` or background texture false alarms.)*

### Secondary Diagnostic Cross-Checks (Separated from Primary Eval)
- **Full-Frame Ultralytics `val(split='test')` (`1,009` boxes):** `mAP@50 = 0.3679`, `mAP@50-95 = 0.1633`, `P = 0.4297`, `R = 0.3721` *(differs slightly from `0.3830` above due to Ultralytics internal `iou=0.7` NMS & rectangular batch padding)*.
- **ROI-50% Native Cropped Ultralytics `val(split='test')` (`1,007` cropped boxes — secondary only):** `mAP@50 = 0.3910`, `mAP@50-95 = 0.1714`, `P = 0.4659`, `R = 0.3835`.

### Context vs. Prior `data/rad_dataset` Experiments
- Prior `exp02_rad_roaddamages_1cls` held-out test `mAP@50 = 0.0687`.
- **RDD2022 India `D40_Pothole_Rutting` held-out test `mAP@50` reached `0.3727` (`5.4×` higher than RAD `exp02`!)**, and `D20_Alligator_Crack` reached `0.5491` (Full) / `0.5266` (ROI-50%).

---

## 5. Known Limitations & Scientific Caveats

1. **Neither Run Has Plateaued Yet:** Both Exp A and Exp B achieved their **best fitness at Epoch 30/30**, meaning losses and mAP@50 were still improving when the 30-epoch budget ended.
2. **Below Typical Production Gate (`mAP@50 >= 0.50`):** Overall test `mAP@50 = 0.3953` (`D40 = 0.3727`, `D00 = 0.2866`) is a **major leap** over `rad_dataset` (`0.0687`) but **NOT yet production-grade** without further epochs/tuning or multi-country RDD2022 data.
3. **Cross-Domain Video Check Not Yet Executed:** Neither checkpoint has been benchmarked on the local MP4 dashcam videos (`rad_pothole_dashcam.mp4`, `highway_corridor.mp4`) yet.
4. **D20 Slightly Lower in ROI-50% (`-0.0225`):** Large alligator-crack boxes crossing `y=360` get top-clipped during crop (`141` train / `34` val / `26` test clipped), explaining why Full-Frame edged ROI-50% on `D20`.
5. **D10 Excluded Only in Derived Copies:** Original `data/rdd2022_processed/` 4-class annotations (`D10=68` boxes) remain untouched.
6. **ROI Coordinate Offset Reminder for Edge Integration:** If ROI-50% is ever promoted into `edge/main.py`, the inference wrapper **must** slice the lower road ROI and add `y_offset` back before emitting normalized bounding boxes.
7. **Exp B Epoch-1 Clock Jump:** Wall time includes a brief macOS sleep during epoch 1 (`1,340s`), not GPU slowdown.

---

## 6. Artifact Paths

- **Exp A:** `models/runs/rdd2022_full_3cls_640_30e/` (`weights/{best,last}.pt`, `results.csv`, `experiment_report.json`, `test_eval_720x720.json`)
- **Exp B:** `models/runs/rdd2022_roi50_3cls_640_30e/` (`weights/{best,last}.pt`, `results.csv`, `experiment_report.json`, `test_eval_720x720.json`)
- **Unified Test Eval:** `models/runs/rdd2022_30e_comparative_test_eval.json`
- **Training/Eval Logs:** `models/runs_rdd2022_full_30e.log`, `models/runs_rdd2022_roi50_30e.log`, `models/runs/rdd2022_30e_test_eval.log`
- **Scripts:** `scripts/run_rdd2022_experiment.py`, `scripts/evaluate_rdd2022_30e_test.py`

---

## 7. Recommendation (Do NOT Auto-Promote)

- **Winner on Held-Out `720×720` Test Evidence:** **Experiment B — Bottom-50% ROI (`rdd2022_roi50_3cls_640_30e`)** edges Full-Frame on overall `mAP@50` (`+0.0123`), `mAP@50-95` (`+0.0046`), `F1` (`+0.0191` at `conf=0.25`), `D00` (`+0.0414`), `D40` pothole (`+0.0179`), AND runs **`1.79×` faster** (`197.35` vs `110.20 FPS`). Full-Frame leads slightly only on `D20` (`+0.0225`).
- **Caveat on Margin:** `+0.0123` `mAP@50` is a modest, consistent margin (confirmed across both unified `720×720` eval and Ultralytics `val()`), and **both models are still improving at epoch 30**.
- **Promotion Decision:** **HOLD `models/road_damage.pt` unpromoted** until user reviews this report and decides whether to:
  1. Test **both** checkpoints on real local MP4 dashcam footage (`rad_pothole_dashcam.mp4`) visually/quantitatively first,
  2. Extend **ROI-50%** (or Full-Frame / softer **bottom-60% ROI** to stop clipping `D20` boxes!) for `60–100` epochs or add multi-country RDD2022 data already in the local zip, **or**
  3. Explicitly approve promoting `rdd2022_roi50_3cls_640_30e/weights/best.pt` as an interim experimental detector (with honest `DEGRADED`/beta labeling + ROI y-offset mapping).
