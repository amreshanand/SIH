# UrbanSense AI — V4 Video Frame Extraction & Deduplication Report

- **Sampling Interval:** `0.85 s` | **Cap per Video:** `42` | **Near-Dup dHash Hamming:** `<= 4`
- **Quality Gates:** Sharpness (Laplacian var) `>= 35.0`, Mean Luma `[20.0, 235.0]`
- **Total Fresh Frames Extracted & Retained:** **`258`** across **`10`** source videos.

| Source ID | Sampled | Kept | Rejected Blur | Rejected Exposure | Rejected Near-Dup | Corrupt |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `MEND-YJ-hump_20kmph` | 30 | **26** | 0 | 0 | 4 | 0 |
| `MEND-YJ-hump_40kmph` | 26 | **25** | 0 | 0 | 1 | 0 |
| `MEND-YJ-pedestrian_crossing_20kmph` | 15 | **15** | 0 | 0 | 0 | 0 |
| `MEND-YJ-pedestrian_crossing_60kmph` | 5 | **5** | 0 | 0 | 0 | 0 |
| `MEND-TP-Dashcam-Front` | 40 | **40** | 0 | 0 | 0 | 0 |
| `MEND-TP-Dashcam-Rear` | 42 | **40** | 0 | 0 | 2 | 0 |
| `WM-VID-Street_in_Mumbai_video_01` | 27 | **6** | 0 | 0 | 21 | 0 |
| `WM-VID-Street_in_Mumbai_video_02` | 50 | **42** | 0 | 0 | 8 | 0 |
| `WM-VID-Street_in_Mumbai_video_03` | 42 | **42** | 0 | 0 | 0 | 0 |
| `WM-VID-Pothole` | 17 | **17** | 0 | 0 | 0 | 0 |
