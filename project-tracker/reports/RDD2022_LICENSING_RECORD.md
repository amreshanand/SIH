# RDD2022 Licensing & Attribution Record

**Recorded:** `2026-12-24T04:45:57Z`
**Dataset:** RDD2022 — The multi-national Road Damage Dataset released through CRDDC'2022
**Figshare DOI:** `https://doi.org/10.6084/m9.figshare.21431547.v1` (Article ID `21431547`, Version `1`)
**Source Archive:** `RDD2022_released_through_CRDDC2022.zip` (`13,264,172,619` bytes, MD5 `b62bd51d2ffcfaa76c60f234f0cc2bb3`)

## Critical Upstream License Finding

| Source | Reported License | Notes |
|---|---|---|
| **User Approval (`2026-12-23`)** | **CC BY 4.0** | Full 12.36 GB Figshare download approved |
| **Figshare API v2 (`articles/21431547`)** | `null` *(unset in API JSON metadata)* | Returned `"license": {"value": null, "name": null, "url": null}` on `2026-12-24` |
| **Figshare / Secondary Mirrors** | **CC BY 4.0** | Cited across Figshare dataset references & HuggingFace summaries |
| **Official `sekilab/RoadDamageDetector` README** | **CC BY-SA 4.0** | Explicitly applies Creative Commons Attribution-ShareAlike 4.0 International to Road Damage Dataset images |
| **`sekilab/RoadDamageDetector` GitHub Code** | **MIT License** | Applies to repository scripts only (not images) |

## Conservative Compliance Policy Adopted

Because upstream records list **both `CC BY 4.0` and `CC BY-SA 4.0`** (with Figshare API v2 returning `null`), this project adopts the **stricter `CC BY-SA 4.0` attribution + share-alike obligations** for any redistributed dataset derivatives:
1. Give full credit to the original authors and link to the dataset DOI.
2. Indicate all modifications made (India-only subset extraction, Pascal VOC → YOLO format conversion, clipping of minor out-of-bounds boxes if any, cluster-grouped 70/15/15 split).
3. Do NOT commit raw images or derivative dataset zips to Git.
4. If derivative annotations/datasets are publicly redistributed, distribute under `CC BY-SA 4.0` compatibility.

## Required Attribution & Citations

> Arya, D., Maeda, H., Sekimoto, Y., Omata, H., Ghosh, S. K., Toshniwal, D., et al. (2022). *RDD2022 - The multi-national Road Damage Dataset released through CRDDC'2022*. figshare. Dataset. https://doi.org/10.6084/m9.figshare.21431547.v1

> Arya, D., Maeda, H., Ghosh, S. K., Toshniwal, D., & Sekimoto, Y. (2024). *RDD2022: A multi-national image dataset for automatic road damage detection*. Geoscience Data Journal, 11(4), 846–862. Wiley Online Library.

## Privacy Note (from upstream `sekilab/RoadDamageDetector`)
Upstream documentation states that identifiable human faces and vehicle license plates were blurred out based on visual inspection before release.

## Approved Restrictions
- **Raw archive & extracted images remain local & out of Git.**
- **No model training executed under this licensing check.**
