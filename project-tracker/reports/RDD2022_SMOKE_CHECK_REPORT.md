# RDD2022 India 3-Class YOLOv8n — Comparative 1-Epoch Smoke-Check Report

> **Status:** **BOTH SMOKE CHECKS PASSED — STOPPED AT MANDATORY TRAINING GATE**
> **Generated:** `2026-12-24`
> **Longer Training (30 Epochs) Started:** **NO** *(awaiting explicit user approval)*
> **Production Weights (`models/road_damage.pt`):** **NOT modified / NOT created / NOT promoted**

---

## 1. Approved Experiment Scope & Consistency Verification

| Field | Value |
|---|---|
| **Source Dataset** | `data/rdd2022_processed/rdd2022_india.yaml` *(untouched; original 4-class labels preserved)* |
| **Base Checkpoint** | `models/yolov8n.pt` (`6.3 MB`, COCO pretrained, untouched) |
| **Included Classes (`nc=3`)** | `0: D00_Longitudinal_Crack`, `1: D20_Alligator_Crack`, `2: D40_Pothole_Rutting` |
| **Excluded Class** | `D10_Transverse_Crack` (`50` train / `9` val / `9` test boxes excluded only in derived copies) |
| **Image Size (`imgsz`)** | `640` |
| **Hyperparameters** | `epochs=1`, `batch=8`, `workers=2`, `seed=42`, `deterministic=True`, `cache=False`, `device=mps` |
| **Split Identity Check** | `splits_identical_between_full_and_roi = true` (`5,392` train / `1,157` val / `1,157` test) |
| **Git Exclusion Check** | `data/rdd2022_raw/`, `data/rdd2022_processed/`, `data/rdd2022_exp_*/` verified ignored via `.gitignore` |

### Derived Dataset Counts
| Dataset | Resolution | Train Imgs / Boxes | Val Imgs / Boxes | Test Imgs / Boxes | Notes |
|---|---|---:|---:|---:|---|
| **`data/rdd2022_exp_full_3cls`** | `720×720` (hardlinked) | `5,392` / `4,697` | `1,157` / `1,057` | `1,157` / `1,009` | `D10` excluded: `50`/`9`/`9` |
| **`data/rdd2022_exp_roi50_3cls`** | `720×360` (JPEG q=95, bottom 50%) | `5,392` / `4,654` | `1,157` / `1,038` | `1,157` / `1,007` | Boxes wholly above `y=360` dropped: `43`/`19`/`1`; top-clipped: `141`/`34`/`26`; sub-pixel dropped: `0`/`0`/`1` |

---

## 2. Hardware & Runtime Environment

- **Chip / OS:** Apple M4, `macOS-27.2.1-arm64`, `16.0 GB` unified RAM (`311G` free SSD)
- **Software:** Python `3.12.16`, `torch==2.16.0`, `ultralytics==8.4.254`, Apple `MPS` backend
- **Ultralytics Default Note:** `warmup_epochs=3.0` (`auto` optimizer, `mosaic=1.0`, `amp=True` default in Ultralytics config); epoch 1 runs during warmup, so loss/metric magnitudes are **sanity-check only**.

---

## 3. Exact Commands Executed

1. **Dataset Build:**
   ```bash
   .venv/bin/python -u scripts/build_rdd2022_3cls_experiments.py
   ```
2. **Smoke Check 1 (Full-Frame):**
   ```bash
   .venv/bin/python -u scripts/run_rdd2022_smoke.py \
     --data data/rdd2022_exp_full_3cls/data.yaml \
     --name smoke_rdd2022_full_3cls_640_1e \
     --weights models/yolov8n.pt --imgsz 640 --batch 8 --workers 2 \
     --epochs 1 --seed 42 --device mps
   ```
3. **Smoke Check 2 (Bottom-50% Road ROI):**
   ```bash
   .venv/bin/python -u scripts/run_rdd2022_smoke.py \
     --data data/rdd2022_exp_roi50_3cls/data.yaml \
     --name smoke_rdd2022_roi50_3cls_640_1e \
     --weights models/yolov8n.pt --imgsz 640 --batch 8 --workers 2 \
     --epochs 1 --seed 42 --device mps
   ```

---

## 4. Side-by-Side Smoke-Check Comparison (1 Epoch — Sanity Only)

| Metric / Check | Full-Frame (`720×720 → 640`) | Bottom-50% ROI (`720×360 → 640`) |
|---|---|---|
| **Run Name** | `smoke_rdd2022_full_3cls_640_1e` | `smoke_rdd2022_roi50_3cls_640_1e` |
| **Overall Pass** | **`PASS`** | **`PASS`** |
| **Best / Last Checkpoint Created** | Yes (`6.20 MB`) / Yes | Yes (`6.18 MB`) / Yes |
| **`results.csv` Created** | Yes | Yes |
| **All Losses Finite** | **`True`** | **`True`** |
| **Train Duration (incl. inline val)** | `183.51 s` (`3.06 min`) | `167.87 s` (`2.80 min`) |
| **Standalone `val()` Duration** | `10.90 s` | `6.76 s` |
| **Total Wall Time** | **`194.41 s`** | **`174.63 s`** |
| **RAM RSS (before → after val)** | `241.8 MB → 701.3 MB` | `241.6 MB → 750.2 MB` |
| **Sys RAM Avail (before → after val)** | `3.32 GB → 2.50 GB` | `4.79 GB → 4.04 GB` |
| **Peak MPS Memory (progress bar)** | `~2.15 G` | `~2.15 G` |
| **Train Losses (`box / cls / dfl`)** | `2.75565 / 5.04211 / 2.69555` | `2.78955 / 5.11655 / 2.84232` |
| **Val Losses (`box / cls / dfl`)** | `2.66191 / 3.74252 / 2.71724` | `2.55821 / 3.68319 / 2.77399` |
| **Val `mAP@50` / `mAP@50-95`** | `0.0320` / `0.0082` | `0.0500` / `0.0151` |
| **Val `P / R / F1`** | `0.0539 / 0.0589 / 0.0563` | `0.0067 / 0.6024 / 0.0132` |
| **`D00_Longitudinal_Crack` `mAP@50` (`P/R`)** | `0.0304` (`0.0887 / 0.0522`) | `0.0246` (`0.0059 / 0.4826`) |
| **`D20_Alligator_Crack` `mAP@50` (`P/R`)** | `0.0276` (`0.0000 / 0.0000`) | `0.0883` (`0.0080 / 0.7508`) |
| **`D40_Pothole_Rutting` `mAP@50` (`P/R`)** | `0.0381` (`0.0729 / 0.1245`) | `0.0373` (`0.0061 / 0.5737`) |
| **Speed (`pre / infer / post` ms/img)** | `0.20 / 0.62 / 6.00` | `0.17 / 0.54 / 3.24` |
| **Estimated 30-Epoch Time (MPS)** | **~`85–95 min`** *(~`2.8–3.1 min/ep`)* | **~`78–86 min`** *(~`2.6–2.9 min/ep`)* |

---

## 5. Artifact Paths

- **Full-Frame Smoke Run:** `models/runs/smoke_rdd2022_full_3cls_640_1e/` (`weights/best.pt`, `weights/last.pt`, `results.csv`, `smoke_report.json`, `resolved_data.yaml`)
- **ROI-50% Smoke Run:** `models/runs/smoke_rdd2022_roi50_3cls_640_1e/` (`weights/best.pt`, `weights/last.pt`, `results.csv`, `smoke_report.json`, `resolved_data.yaml`)
- **Logs:** `models/runs_smoke_full.log`, `models/runs_smoke_roi50.log`
- **Build Manifests:** `data/rdd2022_exp_full_3cls/build_verification.json`, `data/rdd2022_exp_roi50_3cls/build_verification.json`

---

## 6. Failures, Caveats & Limitations

1. **Zero Runtime / Data Failures:** Both runs completed cleanly (`exit 0`, zero NaN/Inf losses, zero corrupt images, zero invalid box coords, safe memory usage on 16 GB Apple M4).
2. **NO Accuracy Comparison Claimed After 1 Epoch:** Epoch 1 is inside Ultralytics' 3-epoch warmup window. The ROI-50% run's `0.0500` vs `0.0320` `mAP@50` is **not** evidence of superiority — note its very low precision / high recall operating point (`P=0.0067, R=0.6024`).
3. **Apples-to-Apples ROI Evaluation Disclosure:** `val` for the ROI-50% config has `1,038` boxes (`19` boxes wholly above `y=360` dropped), whereas full-frame `val` has `1,057` boxes. For final 30-epoch comparison, ROI predictions should also be mapped back to full-frame `720×720` coordinates (or evaluated against full-frame GT) before choosing a winner!
4. **D10 Excluded Only in Derived Copies:** Original `data/rdd2022_processed/` 4-class labels remain intact.
5. **No Thermal/Swap Stress Observed at `batch=8`**, though `3.3–4.8 GB` system RAM headroom means keeping `workers=2` and running the two 30-epoch experiments **sequentially** (never concurrently) is mandatory.

---

## 7. Mandatory Training Gate

**STOPPED.** Neither 30-epoch experiment has been started. Total estimated sequential wall time on Apple M4 MPS for both 30-epoch runs is **`~163–181 min` (~2.7–3.0 hours)**, or **`~80–90 min`** for one config first. Awaiting explicit user approval before starting longer training.
