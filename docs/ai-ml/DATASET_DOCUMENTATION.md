# Dataset Documentation

> **Purpose:** Inventory of local datasets, disk footprint, integrity verification, and licensing obligations.  
> **Last Verified:** `2026-12-24`  
> **Source Reports:** [`../../project-tracker/reports/RDD2022_PREPARATION_REPORT.md`](../../project-tracker/reports/RDD2022_PREPARATION_REPORT.md) · [`../../project-tracker/reports/RDD2022_LICENSING_RECORD.md`](../../project-tracker/reports/RDD2022_LICENSING_RECORD.md) *(path referenced by `scripts/prepare_rdd2022_india.py:827` — do not move)*

| Directory | Size | Dataset & Splits | License / Policy | Integrity Notes |
|---|---:|---|---|---|
| `data/rdd2022_raw/` | `13 GB` | Figshare `10.6084/m9.figshare.21431547.v1` (`RDD2022_released_through_CRDDC2022.zip`, MD5 `b62bd51d...`) | **Strict `CC BY-SA 4.0` policy** adopted (Figshare API returned `license: null`; upstream GitHub `CC BY-SA 4.0`) | Exact byte/MD5 match; gitignored (NOT yet `.dockerignore`d — `AUD-001`!) |
| `data/rdd2022_processed/` | `145 MB` | India 4-class (`D00/D10/D20/D40`), `5,392` tr / `1,157` val / `1,157` te (`720×720`) + `1,959` unlabeled official test | Same `CC BY-SA 4.0` attribution/share-alike policy | `6,831` valid boxes (`D00=1,555`, `D10=68`, `D20=2,021`, `D40=3,187`); `0` corrupt, `0` cross-split SHA-256/cluster leaks (`dHash<=4 + MAE<=8.0`) |
| `data/rdd2022_exp_full_3cls/` | `526 MB` | Derived 3-class (`D00/D20/D40`, `D10` excl.) | Same | Used for Exp A |
| `data/rdd2022_exp_roi50_3cls/` | `436 MB` | Bottom-50% ROI (`720×360`) derived 3-class | Same | Used for Exp B (`1` test GT box above `y=360` counted as miss) |
| `data/rad_dataset/` | `673 MB` | RAD (`rohitsuresh15`), `1,965` tr / `533` val / `380` te (`1920×1080`, 6 classes) | Check upstream repo terms | `0` cross-split leaks; `90%+` `RoadDamages` in bottom 30% (`yc med=0.87`) |
| `data/evidence/` | `29 MB` | Captured Edge evidence JPEGs (`1,702` files) | Runtime data (may contain plates/faces) | Unauthenticated static mount (`AUD-004`) |
| `data/videos/` & `frontend/public/videos/` | `99 MB`+ | Unlabeled local dashcam MP4s | Local demo clips | Qualitative eval only (no GT labels) |

## Preservation & Licensing Rules
- Never commit raw images, archives, or derivative dataset zips to Git.
- Always attribute `Arya et al. (2022, 2024)` for `RDD2022` derivatives and honor `CC BY-SA 4.0` share-alike if publicly redistributed.
- Full training runs on datasets require **separate explicit approval**.
