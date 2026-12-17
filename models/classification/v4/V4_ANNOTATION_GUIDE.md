# UrbanSense AI — V4 5-Class Annotation & Labeling Guide

> **Taxonomy (`5_class_v4` + `OUT_OF_SCOPE`):**  
> 1. `POTHOLE`  
> 2. `DAMAGED_ROAD`  
> 3. `BROKEN_ROAD_SIGN`  
> 4. `ILLEGAL_PARKING`  
> 5. `CLEAN_ROAD` *(Mandatory hard-negative class)*  
> + Separate Inference Reject Outcome: `OUT_OF_SCOPE` / `UNKNOWN`

---

## 1. Visual Boundary Definitions

### 1.1 `POTHOLE` vs `DAMAGED_ROAD` vs `CLEAN_ROAD`
| Criterion | `POTHOLE` | `DAMAGED_ROAD` | `CLEAN_ROAD` (Hard Negative) |
| :--- | :--- | :--- | :--- |
| **Core Geometry** | Discrete bowl-shaped cavity, deep spalled depression, exposed sub-base aggregate, or water-filled pit with sharp broken pavement edges. | Longitudinal cracks, transverse cracks, alligator/fatigue cracking, shallow surface raveling, rutting, edge breaks, failed patches, or exposed broken utility covers without a distinct deep circular crater. | Structurally intact asphalt/concrete surface, **intact speed breakers / speed humps**, intact painted lane/zebra markings, smooth intact repaired patches, bridge shadows, tree shadows, wet reflective asphalt without surface collapse. |
| **Speed Breaker Rule** | Never `POTHOLE`. | Never `DAMAGED_ROAD` unless cracked/crumbled. | **ALWAYS `CLEAN_ROAD`** when structurally intact (even with yellow/white rumble paint or high camera vibration). |
| **Shadow / Water Rule** | Only `POTHOLE` if depression cavity rim & textured aggregate are clearly visible inside the water/shadow. | Only `DAMAGED_ROAD` if crack geometry traverses the surface. | Pure shadows, puddles on intact smooth asphalt, and sun glare belong to **`CLEAN_ROAD`**. |

### 1.2 `BROKEN_ROAD_SIGN` vs `CLEAN_ROAD`
- **`BROKEN_ROAD_SIGN`:** Physically bent, knocked down, twisted, rusted beyond legibility, shattered, bullet/impact-holed, heavily vandalized, or dangling street/regulatory traffic signs.
- **`CLEAN_ROAD` (or `OUT_OF_SCOPE` if tightly cropped intact sign):** Structurally upright, intact, legible Indian speed-limit / hump / pedestrian-crossing / directional signs are **`CLEAN_ROAD`**, never `BROKEN_ROAD_SIGN`.

### 1.3 `ILLEGAL_PARKING` vs `CLEAN_ROAD`
- **`ILLEGAL_PARKING`:** Stationary vehicles clearly obstructing **cycle lanes, sidewalks/footpaths, pedestrian crosswalks, double-parked travel lanes, fire lanes, or explicitly signed "No Parking" / red-curb / yellow-curb restricted zones**.
- **`CLEAN_ROAD`:** Moving urban traffic, legally parked curb vehicles in designated bays, buses/autos stopped momentarily in traffic queues, and vehicles driving normally in frame. Never label moving cars as `ILLEGAL_PARKING`.

---

## 2. Ambiguous Frames & `OUT_OF_SCOPE` Policy
- Frames with motion blur obscuring surface structure, extreme over/under-exposure (`mean_luma <= 20` or `>= 235`), non-road scenes, or unverified coarse defects are either excluded during extraction (`rejected/`) or routed to **`OUT_OF_SCOPE`** at inference (`conf < conf_threshold` or `margin < margin_threshold`) for human review.
- No ambiguous sample may be forced into `DAMAGED_ROAD` or `ILLEGAL_PARKING`.
