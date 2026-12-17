# UrbanSense AI — V4 Deployment Decision

## Decision: **`EXPERIMENTAL`**

V2 remains untouched (`road_issue_classifier_v2.pt`). V4 promotion requires passing ALL 5 automated safety & performance gates:

| Gate | Requirement | Measured | Status |
| :--- | :--- | :---: | :---: |
| Held-out Macro-F1 | >= 0.78 | `0.8695` | PASS |
| Worst Class Recall | >= 0.65 | `0.4909` | FAIL |
| Clean-Road False Positive | <= 0.12 | `0.0821` | PASS |
| Speed-Breaker False Positive | <= 0.15 | `0.0222` | PASS |
| CPU Edge Latency | <= 50.0 ms | `6.32 ms` | PASS |

V4 deployment metadata has been written to `models/classification/v4/artifacts/v4_model_status.json` and reflected dynamically by FastAPI `/api/system/models` and Next.js `/system`.
