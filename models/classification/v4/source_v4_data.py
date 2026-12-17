"""Download & register fresh, permitted open-licensed road videos and datasets for V4.

Strictly isolates all downloads inside models/classification/data/v4/raw_sources/
and NEVER reads data/rad_dataset or models/classification/data/raw.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import json
import re
import subprocess
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from models.classification.src.utils import resolve_repo_path, save_json

HEADERS = {"User-Agent": "UrbanSenseAI-Research/4.0 (https://github.com/amreshanand/SIH)"}


def _download_file(url: str, dst: Path, timeout: int = 180) -> bool:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and dst.stat().st_size > 10_000:
        return True
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp, "wb") as out:
            while True:
                chunk = resp.read(1024 * 512)
                if not chunk:
                    break
                out.write(chunk)
        tmp.rename(dst)
        return True
    except Exception as exc:
        print(f"  [WARN] Failed to download {url} -> {dst.name}: {exc}")
        if tmp.exists():
            tmp.unlink()
        return False


def _ffprobe_video(path: Path) -> dict[str, Any]:
    try:
        cmd = [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,r_frame_rate,nb_frames,codec_name:format=duration",
            "-of", "json", str(path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=20)
        info = json.loads(res.stdout)
        stream = (info.get("streams") or [{}])[0]
        fmt = info.get("format") or {}
        rate_str = stream.get("r_frame_rate", "0/1")
        num, den = (rate_str.split("/") + ["1"])[:2]
        fps = round(float(num) / max(1.0, float(den)), 2)
        return {
            "readable": True,
            "width": int(stream.get("width", 0)),
            "height": int(stream.get("height", 0)),
            "fps": fps,
            "codec": stream.get("codec_name", ""),
            "duration_sec": round(float(fmt.get("duration", 0.0) or 0.0), 2),
        }
    except Exception as exc:
        return {"readable": False, "width": 0, "height": 0, "fps": 0.0, "codec": "", "duration_sec": 0.0, "error": str(exc)}


def _fetch_json(url: str) -> Any:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read().decode())


def _download_mendeley_subset() -> list[dict[str, Any]]:
    registered: list[dict[str, Any]] = []
    v4_raw = resolve_repo_path("models/classification/data/v4/raw_sources")

    # 1. Bangalore 4K Indian Dashcam MP4 videos (Mendeley yj5gyjjwrs, CC BY 4.0)
    yj = _fetch_json("https://data.mendeley.com/public-api/datasets/yj5gyjjwrs")
    wanted_yj = {
        "hump 20kmph.MP4": ("Indian urban speed hump crossing 20km/h", "CLEAN_ROAD"),
        "hump 40kmph.MP4": ("Indian urban speed hump crossing 40km/h", "CLEAN_ROAD"),
        "pedestrian crossing 20kmph.MP4": ("Indian pedestrian crossing & traffic sign 20km/h", "CLEAN_ROAD"),
        "pedestrian crossing 60kmph.MP4": ("Indian pedestrian crossing & traffic sign 60km/h", "CLEAN_ROAD"),
    }
    yj_tasks = []
    for f in yj.get("files", []):
        fn = f.get("filename")
        if fn not in wanted_yj:
            continue
        url = f["content_details"]["download_url"]
        dst = v4_raw / "videos_india_bangalore" / fn.replace(" ", "_")
        yj_tasks.append((f, fn, url, dst))

    def _dl_yj(item):
        f, fn, url, dst = item
        print(f"Downloading Mendeley yj5gyjjwrs: {fn} ({round(f['size']/1e6, 1)} MB)...")
        if _download_file(url, dst, timeout=360):
            probe = _ffprobe_video(dst)
            desc, cls_hint = wanted_yj[fn]
            return {
                "source_id": f"MEND-YJ-{dst.stem}",
                "dataset_name": "Indian traffic sign videos (Mendeley yj5gyjjwrs)",
                "file_name": dst.name,
                "local_path": str(dst.relative_to(resolve_repo_path("."))),
                "source_url": "https://data.mendeley.com/datasets/yj5gyjjwrs/1",
                "license": "CC BY 4.0",
                "region": "Bangalore, India",
                "media_type": "video_mp4",
                "condition_notes": desc,
                "target_classes": cls_hint,
                **probe,
            }
        return None

    with ThreadPoolExecutor(max_workers=3) as pool:
        for res in pool.map(_dl_yj, yj_tasks):
            if res:
                registered.append(res)

    # 2. Front & Rear Dashcam Videos + Wet/Dry Potholes (Mendeley tp95cdvgm8, CC BY 4.0)
    tp = _fetch_json("https://data.mendeley.com/public-api/datasets/tp95cdvgm8")
    pothole_img_dir = v4_raw / "tp95cdvgm8_potholes"
    pothole_img_dir.mkdir(parents=True, exist_ok=True)
    tp_small_tasks = []
    tp_video_tasks = []
    for f in tp.get("files", []):
        fn = f.get("filename", "")
        url = f["content_details"]["download_url"]
        if fn in ("Dashcam-Front.mp4", "Dashcam-Rear.mp4"):
            dst = v4_raw / "videos_dashcam_pothole" / fn
            tp_video_tasks.append((f, fn, url, dst))
        elif fn.startswith("Pothole-") and fn.endswith((".jpg", ".txt")):
            stem_num = int(re.search(r"(\d+)", fn).group(1)) if re.search(r"(\d+)", fn) else 9999
            if stem_num <= 320:
                tp_small_tasks.append((url, pothole_img_dir / fn, fn))

    def _dl_tp_vid(item):
        f, fn, url, dst = item
        print(f"Downloading Mendeley tp95cdvgm8 video: {fn} ({round(f['size']/1e6, 1)} MB)...")
        if _download_file(url, dst, timeout=360):
            probe = _ffprobe_video(dst)
            return {
                "source_id": f"MEND-TP-{dst.stem}",
                "dataset_name": "Water-Filled & Dry Potholes Dashcam (Mendeley tp95cdvgm8)",
                "file_name": fn,
                "local_path": str(dst.relative_to(resolve_repo_path("."))),
                "source_url": "https://data.mendeley.com/datasets/tp95cdvgm8",
                "license": "CC BY 4.0",
                "region": "Public Roads (Dashcam Front/Rear)",
                "media_type": "video_mp4",
                "condition_notes": "Dashcam road driving containing wet/dry potholes and clean road segments",
                "target_classes": "POTHOLE;CLEAN_ROAD",
                **probe,
            }
        return None

    with ThreadPoolExecutor(max_workers=2) as vpool:
        for res in vpool.map(_dl_tp_vid, tp_video_tasks):
            if res:
                registered.append(res)

    img_dl_count = 0
    with ThreadPoolExecutor(max_workers=8) as ipool:
        futs = [ipool.submit(_download_file, u, p, 60) for u, p, _ in tp_small_tasks]
        for fut, (_, p, fn) in zip(futs, tp_small_tasks):
            if fut.result() and fn.endswith(".jpg"):
                img_dl_count += 1
    print(f"Downloaded Mendeley tp95cdvgm8 pothole frames: ~{img_dl_count}")

    # 3. BD-RoadDamage South Asian cracks & potholes (Mendeley rdmgxzcfsz, CC BY 4.0)
    bd = _fetch_json("https://data.mendeley.com/public-api/datasets/rdmgxzcfsz")
    bd_dir = v4_raw / "bd_roaddamage"
    bd_dir.mkdir(parents=True, exist_ok=True)
    for f in bd.get("files", []):
        fn = f.get("filename", "")
        if fn.endswith(".json"):
            _download_file(f["content_details"]["download_url"], bd_dir / fn, timeout=60)
    jpg_files = [f for f in bd.get("files", []) if f.get("filename", "").lower().endswith(".jpg")][:360]
    with ThreadPoolExecutor(max_workers=8) as bpool:
        list(bpool.map(lambda f: _download_file(f["content_details"]["download_url"], bd_dir / f["filename"], 60), jpg_files))
    print(f"Downloaded Mendeley BD-RoadDamage subset: {len(jpg_files)} images")

    return registered


def _download_zenodo_datasets() -> list[dict[str, Any]]:
    registered: list[dict[str, Any]] = []
    v4_raw = resolve_repo_path("models/classification/data/v4/raw_sources")

    z_specs = [
        (17194814, "RoadDefects-ISeg.zip", "roaddefects_iseg", "RoadDefects-ISeg (Crack/Pothole/Lane/SpeedBreaker)"),
        (15244085, "rdd2022.zip", "rdd2022", "RDD2022 Road Damage Dataset (Cracks & Potholes)"),
        (22052437, "object-centric-low-data-datasets-v0.2.0.zip", "traffic_signs_ocld", "Object-Centric Low-Data TrafficSigns (Damaged & Intact)"),
        (15869374, "unstructured road boundry detection dataset July 2025.rar", "indian_rural_dashcam_2025", "Custom Dash-Cam Unmarked Road Boundary Rural India July 2025"),
    ]
    for zid, fname, folder, title in z_specs:
        rec = _fetch_json(f"https://zenodo.org/api/records/{zid}")
        match = [f for f in rec.get("files", []) if f["key"] == fname]
        if not match:
            continue
        url = match[0]["links"]["self"]
        dst_dir = v4_raw / folder
        arc_path = dst_dir / fname.replace(" ", "_")
        print(f"Downloading Zenodo [{zid}] {fname} ({round(match[0]['size']/1e6, 1)} MB)...")
        if _download_file(url, arc_path, timeout=360):
            extract_flag = dst_dir / ".extracted_ok"
            if not extract_flag.exists():
                if arc_path.suffix == ".zip":
                    with zipfile.ZipFile(arc_path, "r") as zf:
                        zf.extractall(dst_dir)
                    extract_flag.write_text("ok")
                elif arc_path.suffix == ".rar":
                    res = subprocess.run(["bsdtar", "-xf", str(arc_path), "-C", str(dst_dir)], capture_output=True, text=True)
                    if res.returncode == 0:
                        extract_flag.write_text("ok")
                    else:
                        print(f"  [WARN] rar extraction failed for {arc_path.name}: {res.stderr[:200]}")
            registered.append({
                "source_id": f"ZEN-{zid}",
                "dataset_name": title,
                "file_name": arc_path.name,
                "local_path": str(dst_dir.relative_to(resolve_repo_path("."))),
                "source_url": f"https://zenodo.org/records/{zid}",
                "license": (rec.get("metadata", {}).get("license") or {}).get("id", "cc-by-4.0").upper(),
                "region": "India / Multi-Region",
                "media_type": "dataset_archive",
                "condition_notes": f"Extracted open dataset ({round(match[0]['size']/1e6, 1)} MB)",
                "target_classes": "POTHOLE;DAMAGED_ROAD;BROKEN_ROAD_SIGN;CLEAN_ROAD",
                "readable": extract_flag.exists(),
                "width": 0, "height": 0, "fps": 0.0, "codec": "", "duration_sec": 0.0,
            })
    return registered


def _download_wikimedia_sources() -> list[dict[str, Any]]:
    registered: list[dict[str, Any]] = []
    v4_raw = resolve_repo_path("models/classification/data/v4/raw_sources")

    # 1. Explicit street/infrastructure videos on Wikimedia
    wm_video_titles = [
        ("File:Street in Mumbai (video) 01.webm", "Mumbai urban road traffic video (CC0)", "CLEAN_ROAD"),
        ("File:Street in Mumbai (video) 02.webm", "Mumbai urban road traffic video 02", "CLEAN_ROAD"),
        ("File:Street in Mumbai (video) 03.webm", "Mumbai urban road traffic video 03", "CLEAN_ROAD"),
        ("File:Pothole.ogv", "Road pothole open video clip", "POTHOLE"),
    ]
    for title, note, cls_hint in wm_video_titles:
        u = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query", "titles": title, "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata", "format": "json"
        })
        try:
            data = _fetch_json(u)
            pages = data.get("query", {}).get("pages", {})
            for p in pages.values():
                ii = (p.get("imageinfo") or [{}])[0]
                vurl = ii.get("url")
                if not vurl:
                    continue
                lic = ii.get("extmetadata", {}).get("LicenseShortName", {}).get("value", "CC")
                safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", title.replace("File:", ""))
                dst = v4_raw / "videos_wikimedia" / safe_name
                if _download_file(vurl, dst, timeout=120):
                    probe = _ffprobe_video(dst)
                    registered.append({
                        "source_id": f"WM-VID-{dst.stem}",
                        "dataset_name": "Wikimedia Commons Open Street Videos",
                        "file_name": dst.name,
                        "local_path": str(dst.relative_to(resolve_repo_path("."))),
                        "source_url": f"https://commons.wikimedia.org/wiki/{urllib.parse.quote(title)}",
                        "license": lic,
                        "region": "India (Mumbai) / Global",
                        "media_type": "video_webm_ogv",
                        "condition_notes": note,
                        "target_classes": cls_hint,
                        **probe,
                    })
        except Exception as exc:
            print(f"  [WARN] WM video {title}: {exc}")
        time.sleep(0.5)

    # 2. Permissive Wikimedia photo categories for ILLEGAL_PARKING, BROKEN_ROAD_SIGN, POTHOLE_INDIA
    cat_specs = [
        ("Category:Illegal_parking", "wikimedia_illegal_parking", "ILLEGAL_PARKING", 220),
        ("Category:Damaged_road_signs", "wikimedia_damaged_signs", "BROKEN_ROAD_SIGN", 220),
        ("Category:Potholes_in_India", "wikimedia_potholes_india", "POTHOLE", 30),
    ]
    bad_title_kw = ("190", "191", "192", "193", "194", "195", "196", "197", "198", "museum", "sketch", "map", "diagram", "logo", "heron", "hurdler")

    for root_cat, folder, cls_lbl, limit_n in cat_specs:
        out_dir = v4_raw / folder
        out_dir.mkdir(parents=True, exist_ok=True)
        meta_csv = out_dir / "metadata.csv"

        # Gather file titles across root + 1st-level subcats
        titles: list[tuple[str, str]] = []
        u = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query", "list": "categorymembers", "cmtitle": root_cat, "cmlimit": 200, "format": "json"
        })
        cms = _fetch_json(u).get("query", {}).get("categorymembers", [])
        for c in cms:
            if c["ns"] == 6:
                titles.append((c["title"], root_cat))
        subcats = [c["title"] for c in cms if c["ns"] == 14][:12]
        for sc in subcats:
            time.sleep(0.25)
            u2 = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
                "action": "query", "list": "categorymembers", "cmtitle": sc, "cmlimit": 150, "format": "json"
            })
            cms2 = _fetch_json(u2).get("query", {}).get("categorymembers", [])
            for c in cms2:
                if c["ns"] == 6:
                    titles.append((c["title"], sc))
                elif c["ns"] == 14 and "india" in c["title"].lower():
                    time.sleep(0.2)
                    u3 = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
                        "action": "query", "list": "categorymembers", "cmtitle": c["title"], "cmlimit": 100, "format": "json"
                    })
                    for c3 in _fetch_json(u3).get("query", {}).get("categorymembers", []):
                        if c3["ns"] == 6:
                            titles.append((c3["title"], c["title"]))

        # Deduplicate titles & filter out irrelevant archival keywords
        seen = set()
        filtered: list[tuple[str, str]] = []
        for t, subcat in titles:
            tl = t.lower()
            if t in seen or not tl.endswith((".jpg", ".jpeg", ".png")):
                continue
            if any(k in tl for k in bad_title_kw):
                continue
            seen.add(t)
            filtered.append((t, subcat))
            if len(filtered) >= limit_n + 40:
                break

        # Query imageinfo in chunks of 25 (fetch 800px thumburl to keep disk & bandwidth fast)
        rows = []
        saved_cnt = 0
        for i in range(0, len(filtered), 25):
            if saved_cnt >= limit_n:
                break
            batch = filtered[i : i + 25]
            u_ii = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
                "action": "query",
                "titles": "|".join(t for t, _ in batch),
                "prop": "imageinfo",
                "iiprop": "url|size|mime|user|extmetadata",
                "iiurlwidth": 800,
                "format": "json",
            })
            pages = _fetch_json(u_ii).get("query", {}).get("pages", {})
            cat_lookup = dict(batch)
            for p in pages.values():
                if saved_cnt >= limit_n:
                    break
                ii = (p.get("imageinfo") or [{}])[0]
                lic = ii.get("extmetadata", {}).get("LicenseShortName", {}).get("value", "")
                if not any(ok in lic.upper() for ok in ("CC0", "CC BY", "CC-BY", "PUBLIC DOMAIN")):
                    continue
                turl = ii.get("thumburl") or ii.get("url")
                if not turl:
                    continue
                fname = re.sub(r"[^A-Za-z0-9._-]+", "_", p["title"].replace("File:", ""))
                if not fname.lower().endswith((".jpg", ".jpeg", ".png")):
                    fname += ".jpg"
                dst = out_dir / fname
                if _download_file(turl, dst, timeout=45):
                    saved_cnt += 1
                    rows.append({
                        "file_name": fname,
                        "title": p["title"],
                        "subcategory": cat_lookup.get(p["title"], root_cat),
                        "uploader": ii.get("user", "unknown"),
                        "license": lic,
                        "class_label": cls_lbl,
                        "source_url": ii.get("descriptionurl", ""),
                    })
            time.sleep(0.35)

        if rows:
            with open(meta_csv, "w", newline="", encoding="utf-8") as mf:
                writer = csv.DictWriter(mf, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
        print(f"Downloaded Wikimedia {root_cat}: {saved_cnt} CC-licensed images -> {cls_lbl}")
        registered.append({
            "source_id": f"WM-CAT-{folder}",
            "dataset_name": f"Wikimedia {root_cat}",
            "file_name": folder,
            "local_path": str(out_dir.relative_to(resolve_repo_path("."))),
            "source_url": f"https://commons.wikimedia.org/wiki/{root_cat}",
            "license": "CC0 / CC BY / CC BY-SA",
            "region": "India & International Streets",
            "media_type": "curated_cc_images",
            "condition_notes": f"{saved_cnt} real street photos ({cls_lbl})",
            "target_classes": cls_lbl,
            "readable": saved_cnt > 0,
            "width": 800, "height": 0, "fps": 0.0, "codec": "", "duration_sec": 0.0,
        })
    return registered


def run_sourcing() -> None:
    v4_dir = resolve_repo_path("models/classification/v4")
    v4_dir.mkdir(parents=True, exist_ok=True)
    all_reg: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_mend = pool.submit(_download_mendeley_subset)
        f_zen = pool.submit(_download_zenodo_datasets)
        f_wm = pool.submit(_download_wikimedia_sources)
        all_reg.extend(f_mend.result())
        all_reg.extend(f_zen.result())
        all_reg.extend(f_wm.result())

    reg_csv = v4_dir / "V4_VIDEO_SOURCE_REGISTER.csv"
    fields = [
        "source_id", "dataset_name", "file_name", "local_path", "source_url",
        "license", "region", "media_type", "condition_notes", "target_classes",
        "readable", "width", "height", "fps", "codec", "duration_sec",
    ]
    with open(reg_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in all_reg:
            w.writerow(r)
    print(f"Saved V4_VIDEO_SOURCE_REGISTER.csv with {len(all_reg)} verified entries.")


if __name__ == "__main__":
    run_sourcing()
