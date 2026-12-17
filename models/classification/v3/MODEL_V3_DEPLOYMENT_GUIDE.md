# UrbanSense AI — V3 Experimental Deployment & Reproduction Guide

> **WARNING:** `v3.0.0-experimental` (`road_issue_classifier_v3_exp.pt`) is an **EXPERIMENTAL** model intended for shadow evaluation and human-verified research testing ONLY. Do **NOT** replace [road_issue_classifier_v2.pt](file:///Users/amresh/Desktop/SIH/models/classification/artifacts/v2/road_issue_classifier_v2.pt) in production until the distractor pavement false-positive limitation in [V2_VS_V3_COMPARISON.md](file:///Users/amresh/Desktop/SIH/models/classification/v3/V2_VS_V3_COMPARISON.md) is resolved.

---

## 1. Reproducing V3 Pipeline End-to-End

Run from `/Users/amresh/Desktop/SIH`:

```bash
# Step 1: Build leakage-resistant multi-domain manifest
models/classification/.venv/bin/python -m models.classification.v3.build_v3_dataset

# Step 2: Run Experiments A–E (Apple MPS / explicit CPU fallback)
models/classification/.venv/bin/python -m models.classification.v3.train_v3

# Step 3: Domain-separated evaluation, galleries & experimental artifact export
models/classification/.venv/bin/python -m models.classification.v3.evaluate_v3

# Step 4: Experimental V3 CLI inference (preserves V2 default unless --checkpoint passed)
models/classification/.venv/bin/python models/classification/predict.py \
  --checkpoint models/classification/v3/artifacts/road_issue_classifier_v3_exp.pt \
  --image path/to/dashcam_frame.jpg
```

---

## 2. Using the Versioned V3 Edge Adapter

V2 (`EdgeIssueClassifierAdapter`) remains completely isolated from V3 (`ExperimentalV3IssueClassifierAdapter` in [edge/inference/issue_classifier_v3.py](file:///Users/amresh/Desktop/SIH/edge/inference/issue_classifier_v3.py)):

```python
from edge.inference.issue_classifier_v3 import ExperimentalV3IssueClassifierAdapter

adapter_v3 = ExperimentalV3IssueClassifierAdapter(device="cpu")  # ~6.92 ms E2E on 1920x1080
res = adapter_v3.classify_bgr_frame(frame_bgr, detector_class="longitudinal_crack")
payload = res.to_classification_evidence()
# payload["model_version"] == "v3.0.0-experimental"
# payload["deployment_status"] == "EXPERIMENTAL"
# payload["human_review_status"] == "PENDING_REVIEW"
```

---

## 3. Backend & Frontend Visibility

- `GET /api/system/models` reports `issue_classifier_v2` (`deployment_status: "PRODUCTION_BASELINE"`) separately from `issue_classifier_v3_experimental` (`deployment_status: "EXPERIMENTAL"`).
- `GET /api/analytics/classification-summary` returns `experimental_v3_count` and `by_model_version`.
- `/issues/[id]` renders a prominent amber `EXPERIMENTAL V3 — NOT PRODUCTION APPROVED` badge for any V3 record and keeps `human_review_status = "PENDING_REVIEW"`.
