# UrbanSense AI — Road-Issue Image Classifier

5-class road-issue image classification pipeline built with PyTorch & Torchvision (`MobileNetV3-Large` / `MobileNetV3-Small`) for **UrbanSense AI**, trained on Apple MPS with strict leakage-free group splitting and clean integration into the Edge AI stack.

## 1. Classes

1. `Broken Road Sign Issues`
2. `Damaged Road Issues`
3. `Illegal Parking Issues`
4. `Mixed Issues`
5. `Pothole Issues`

*(Excluded from `data/raw/`: `Littering Garbage on Public Places Issues` and `Vandalism Issues`.)*

---

## 2. Directory Layout

```text
models/classification/
├── artifacts/                 # Production checkpoint, state_dict, class map, config, reports
├── checkpoints/               # Best & rolling checkpoints per experiment (git-ignored)
├── data/
│   ├── raw/                   # Original Kaggle dataset (preserved untouched)
│   ├── processed/             # Verified RGB images organized by split/class
│   └── splits/                # Leakage-free train.csv, val.csv, test.csv, split_manifest.json
├── reports/                   # JSON reports + PNG training/evaluation charts
├── src/
│   ├── dataset.py             # Validation, pHash/dHash + prefix dedup, splitting, transforms
│   ├── model.py               # MobileNetV3-Large & MobileNetV3-Small builders
│   ├── train.py               # Controlled Experiments A, B, C with MPS/CUDA/CPU fallback
│   ├── evaluate.py            # Held-out test evaluation, charts & artifact export
│   ├── inference.py           # RoadIssueClassifier (single & batch, MPS/CPU)
│   └── utils.py               # Seed, device selection, YAML/JSON helpers
├── config.yaml                # Hyperparameters, paths, class mapping
├── train.py                   # CLI training entrypoint
├── evaluate.py                # CLI evaluation entrypoint
├── predict.py                 # CLI single/batch prediction entrypoint
├── requirements.txt           # Locked .venv dependencies
├── PROJECT_AUDIT.md           # Repository, hardware & raw dataset audit
└── TRAINING_REPORT.md         # Measured experiment comparison, test metrics & limitations
```

---

## 3. Setup & Reproduction Commands

Run commands from the repository root (`~/Desktop/SIH/`) using the classification virtual environment:

### Step 1 — Preprocess, Deduplicate & Generate Splits
```bash
models/classification/.venv/bin/python -m models.classification.src.dataset
```

### Step 2 — Run Controlled Training Experiments (A, B, C)
```bash
# Run all 3 experiments and automatically select the best model on validation Macro-F1
models/classification/.venv/bin/python models/classification/train.py --experiment all

# Or run a single experiment (A, B, or C)
models/classification/.venv/bin/python models/classification/train.py --experiment B
```

### Step 3 — Evaluate on Held-Out Test Set & Export Artifacts
```bash
models/classification/.venv/bin/python models/classification/evaluate.py
```

### Step 4 — Run Inference (`predict.py`)
```bash
# Single image (human-readable output)
models/classification/.venv/bin/python models/classification/predict.py --image path/to/image.jpg

# Batch prediction over multiple images or a directory (with JSON output)
models/classification/.venv/bin/python models/classification/predict.py --dir models/classification/data/processed/test/"Pothole Issues" --json
```

---

## 4. UrbanSense AI Edge Integration (Auxiliary Validation)

An integration adapter is provided at [`edge/inference/issue_classifier.py`](../../edge/inference/issue_classifier.py) (`EdgeIssueClassifierAdapter`).

- **Separation of Concerns:** It does **not** replace `FrameInferenceEngine` (YOLOv8 vehicle/road-damage object detection), ByteTrack tracking, GPS providers, or backend API schemas.
- **Usage as an Auxiliary Image-Level Validator:**
  ```python
  from edge.inference.issue_classifier import EdgeIssueClassifierAdapter

  aux_clf = EdgeIssueClassifierAdapter()
  aux_res = aux_clf.classify_bgr_frame(frame_bgr, detector_class="pothole")
  if aux_res.valid:
      metadata = aux_res.to_metadata()  # Attach to Event/Evidence metadata if desired
  ```

---

## 5. Results Summary

- **Selected Model:** `exp_b_mobilenetv3_large_balanced` (`MobileNetV3-Large`, `IMAGENET1K_V2` backbone, `16.25 MB` checkpoint, `1.81 ms` MPS / `4.19 ms` CPU single-image benchmark).
- **Validation Metrics:** `86.44%` accuracy, `0.7692` Macro-F1, `0.7857` Macro-Recall.
- **Held-Out Test Metrics (`n=929`):** `84.93%` Top-1 accuracy, `0.7151` Macro-F1, `0.8605` Weighted-F1.
- See [`TRAINING_REPORT.md`](./TRAINING_REPORT.md) for per-class breakdown, confusion matrix, and honest production limitations.
