"""Dataset inspection, deduplication, leakage-safe splitting, and PyTorch Datasets."""

from __future__ import annotations

import hashlib
import shutil
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import imagehash
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
import yaml
from PIL import Image, ImageOps
from torch.utils.data import Dataset, WeightedRandomSampler
from torchvision import transforms
from tqdm import tqdm

from .utils import load_config, resolve_repo_path, save_json


IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


@dataclass(frozen=True)
class ImageRecord:
    raw_path: Path
    rel_path: str
    class_name: str
    class_idx: int
    source_prefix: str
    file_sha256: str
    phash: str
    dhash: str
    width: int
    height: int
    orig_mode: str


class UnionFind:
    """Disjoint-set structure for grouping exact/near-duplicate images."""

    def __init__(self, n: int) -> None:
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1


def extract_source_prefix(filename: str) -> str:
    """Extract original source image identifier before Roboflow '.rf.<hash>'."""
    if ".rf." in filename:
        return filename.split(".rf.")[0]
    return Path(filename).stem


def build_transforms(image_size: int = 224) -> tuple[transforms.Compose, transforms.Compose]:
    """Return (train_transform, eval_transform).

    Training augmentations preserve road-sign and road-surface semantics
    (no vertical flip, moderate rotation, moderate color jitter).
    """
    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(image_size, scale=(0.75, 1.0), ratio=(0.85, 1.15)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomRotation(degrees=12),
        transforms.ColorJitter(brightness=0.2, contrast=0.2, saturation=0.2, hue=0.04),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])
    eval_tf = transforms.Compose([
        transforms.Resize(int(round(image_size * 256 / 224))),
        transforms.CenterCrop(image_size),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])
    return train_tf, eval_tf


class RoadIssueDataset(Dataset):
    """PyTorch Dataset backed by a split manifest DataFrame."""

    def __init__(
        self,
        df: pd.DataFrame,
        transform: transforms.Compose | None = None,
        path_col: str = "processed_path",
    ) -> None:
        self.df = df.reset_index(drop=True)
        self.transform = transform
        self.path_col = path_col

    def __len__(self) -> int:
        return len(self.df)

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, int]:
        row = self.df.iloc[idx]
        img_path = resolve_repo_path(str(row[self.path_col]))
        if not img_path.exists():
            img_path = resolve_repo_path(str(row["raw_path"]))
        with Image.open(img_path) as im:
            img = ImageOps.exif_transpose(im).convert("RGB")
        if self.transform is not None:
            tensor = self.transform(img)
        else:
            tensor = transforms.ToTensor()(img)
        return tensor, int(row["class_idx"])


def compute_class_weights(df: pd.DataFrame, num_classes: int, power: float = 0.75) -> torch.Tensor:
    """Compute smoothed inverse-frequency class weights normalized to mean 1.0."""
    counts = np.zeros(num_classes, dtype=np.float64)
    for idx, cnt in df["class_idx"].value_counts().items():
        counts[int(idx)] = float(cnt)
    counts = np.maximum(counts, 1.0)
    raw_weights = (counts.sum() / (num_classes * counts)) ** power
    norm_weights = raw_weights / raw_weights.mean()
    return torch.tensor(norm_weights, dtype=torch.float32)


def build_weighted_sampler(df: pd.DataFrame, power: float = 0.75) -> WeightedRandomSampler:
    """Create a WeightedRandomSampler for balanced mini-batch sampling."""
    counts = df["class_idx"].value_counts().to_dict()
    class_weight = {cls_idx: (1.0 / max(1, cnt)) ** power for cls_idx, cnt in counts.items()}
    sample_weights = [class_weight[int(idx)] for idx in df["class_idx"].tolist()]
    return WeightedRandomSampler(
        weights=torch.DoubleTensor(sample_weights),
        num_samples=len(sample_weights),
        replacement=True,
    )


def _group_stratified_split(
    records_df: pd.DataFrame,
    train_ratio: float = 0.70,
    val_ratio: float = 0.15,
    seed: int = 42,
) -> pd.DataFrame:
    """Split records by leakage_group while matching target image ratios per class."""
    rng = np.random.default_rng(seed)
    df = records_df.copy()
    group_to_split: dict[str, str] = {}

    # Identify groups spanning multiple classes (cross-class near-dups); assign
    # them strictly to train so they never contaminate val/test evaluation.
    group_classes = df.groupby("leakage_group")["class_name"].nunique()
    cross_class_groups = set(group_classes[group_classes > 1].index.tolist())
    for g in cross_class_groups:
        group_to_split[g] = "train"

    for cls_name, cls_df in df.groupby("class_name", sort=True):
        groups = (
            cls_df[~cls_df["leakage_group"].isin(cross_class_groups)]
            .groupby("leakage_group")
            .size()
            .reset_index(name="n_imgs")
        )
        # Deterministic shuffle before greedy balanced assignment
        perm = rng.permutation(len(groups))
        groups = groups.iloc[perm].reset_index(drop=True)

        total_imgs = int(groups["n_imgs"].sum())
        targets = {
            "train": total_imgs * train_ratio,
            "val": total_imgs * val_ratio,
            "test": total_imgs * (1.0 - train_ratio - val_ratio),
        }
        current = {"train": 0, "val": 0, "test": 0}
        group_counts = {"train": 0, "val": 0, "test": 0}

        # Sort largest groups first after shuffle? No: keep shuffled order so
        # group sizes are representative across all three splits.
        for _, row in groups.iterrows():
            g_id = str(row["leakage_group"])
            n_imgs = int(row["n_imgs"])
            # Ensure val and test each get at least 1 group before train fills
            if len(groups) >= 3:
                empty_eval = [s for s in ("val", "test") if group_counts[s] == 0]
                if empty_eval:
                    chosen = empty_eval[0]
                    group_to_split[g_id] = chosen
                    current[chosen] += n_imgs
                    group_counts[chosen] += 1
                    continue

            # Pick split with largest relative deficit (target - current) / max(target, 1)
            deficits = {
                s: (targets[s] - current[s]) / max(targets[s], 1.0)
                for s in ("train", "val", "test")
            }
            chosen = max(deficits, key=lambda s: deficits[s])
            group_to_split[g_id] = chosen
            current[chosen] += n_imgs
            group_counts[chosen] += 1

    df["split"] = df["leakage_group"].map(group_to_split)
    return df


def _save_preprocessing_charts(
    df: pd.DataFrame,
    class_names: list[str],
    reports_dir: Path,
) -> None:
    """Generate class distribution, split distribution, and sample image grid."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    plt.style.use("seaborn-v0_8-whitegrid")

    # 1. Class distribution bar chart
    counts = [int((df["class_name"] == c).sum()) for c in class_names]
    groups = [int(df[df["class_name"] == c]["leakage_group"].nunique()) for c in class_names]
    fig, ax = plt.subplots(figsize=(10, 5.5))
    x = np.arange(len(class_names))
    w = 0.38
    b1 = ax.bar(x - w / 2, counts, width=w, label="Images", color="#2563eb")
    b2 = ax.bar(x + w / 2, groups, width=w, label="Unique Source Groups", color="#0ea5e9")
    ax.bar_label(b1, padding=3, fontsize=9)
    ax.bar_label(b2, padding=3, fontsize=9)
    ax.set_xticks(x)
    ax.set_xticklabels(class_names, rotation=18, ha="right")
    ax.set_ylabel("Count")
    ax.set_title("UrbanSense Road-Issue Dataset: Images vs. Unique Source Groups")
    ax.legend()
    plt.tight_layout()
    fig.savefig(reports_dir / "class_distribution.png", dpi=160)
    plt.close(fig)

    # 2. Split distribution stacked chart
    split_order = ["train", "val", "test"]
    split_colors = {"train": "#16a34a", "val": "#f59e0b", "test": "#ef4444"}
    fig, ax = plt.subplots(figsize=(10, 5.5))
    bottom = np.zeros(len(class_names))
    for sp in split_order:
        vals = np.array([int(((df["class_name"] == c) & (df["split"] == sp)).sum()) for c in class_names])
        bars = ax.bar(class_names, vals, bottom=bottom, label=sp.upper(), color=split_colors[sp])
        for bar, v in zip(bars, vals):
            if v > 40:
                ax.text(
                    bar.get_x() + bar.get_width() / 2,
                    bar.get_y() + bar.get_height() / 2,
                    str(v),
                    ha="center",
                    va="center",
                    color="white",
                    fontsize=8.5,
                    fontweight="bold",
                )
        bottom += vals
    ax.set_xticklabels(class_names, rotation=18, ha="right")
    ax.set_ylabel("Images")
    ax.set_title("Leakage-Free Group-Stratified Split Distribution (70% / 15% / 15%)")
    ax.legend()
    plt.tight_layout()
    fig.savefig(reports_dir / "split_distribution.png", dpi=160)
    plt.close(fig)

    # 3. Sample image visualization grid (5 classes x 4 samples from train)
    fig, axes = plt.subplots(len(class_names), 4, figsize=(12, 3.0 * len(class_names)))
    train_df = df[df["split"] == "train"]
    for row_idx, cls_name in enumerate(class_names):
        cls_rows = train_df[train_df["class_name"] == cls_name].drop_duplicates("leakage_group")
        sample_rows = cls_rows.head(4)
        for col_idx in range(4):
            ax = axes[row_idx, col_idx]
            ax.axis("off")
            if col_idx < len(sample_rows):
                p = resolve_repo_path(str(sample_rows.iloc[col_idx]["raw_path"]))
                with Image.open(p) as im:
                    ax.imshow(ImageOps.exif_transpose(im).convert("RGB"))
                if col_idx == 0:
                    ax.set_title(cls_name, loc="left", fontsize=10, fontweight="bold")
    fig.suptitle("Representative Training Samples per Class (Unique Source Groups)", fontsize=13, fontweight="bold")
    plt.tight_layout()
    fig.savefig(reports_dir / "sample_images_grid.png", dpi=150)
    plt.close(fig)


def run_preprocessing(config_path: str | Path | None = None, materialize_processed: bool = True) -> dict[str, Any]:
    """Execute full dataset validation, deduplication, splitting, and reporting."""
    cfg = load_config(config_path)
    seed = int(cfg["project"]["seed"])
    raw_root = resolve_repo_path(cfg["data"]["raw_root"])
    processed_dir = resolve_repo_path(cfg["data"]["processed_dir"])
    splits_dir = resolve_repo_path(cfg["data"]["splits_dir"])
    reports_dir = resolve_repo_path(cfg["data"]["reports_dir"])

    splits_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    classes_cfg = cfg["data"]["classes"]
    class_names = [c["name"] for c in classes_cfg]
    class_to_idx = {name: i for i, name in enumerate(class_names)}

    records: list[ImageRecord] = []
    corrupt_records: list[dict[str, str]] = []
    unsupported_records: list[dict[str, str]] = []
    exact_hash_seen: dict[str, str] = {}
    exact_byte_dups: list[dict[str, str]] = []

    print(f"[PREPROCESS] Scanning raw dataset at: {raw_root}")
    for cls_entry in classes_cfg:
        cls_name = cls_entry["name"]
        cls_idx = class_to_idx[cls_name]
        folder_path = raw_root / cls_entry["raw_folder"]
        if not folder_path.exists():
            raise FileNotFoundError(f"Expected class folder not found: {folder_path}")

        files = sorted(p for p in folder_path.rglob("*") if p.is_file() and not p.name.startswith("."))
        for fpath in tqdm(files, desc=f"Validating {cls_name}", leave=False):
            if fpath.suffix.lower() not in SUPPORTED_EXTENSIONS:
                unsupported_records.append({"path": str(fpath), "class_name": cls_name, "ext": fpath.suffix})
                continue
            try:
                raw_bytes = fpath.read_bytes()
                fhash = hashlib.sha256(raw_bytes).hexdigest()
                rel_p = str(fpath.relative_to(resolve_repo_path(".")))
                if cfg["data"]["dedup"].get("remove_exact_byte_duplicates", True) and fhash in exact_hash_seen:
                    exact_byte_dups.append({
                        "duplicate": rel_p,
                        "kept": exact_hash_seen[fhash],
                        "class_name": cls_name,
                        "sha256": fhash,
                    })
                    continue

                with Image.open(fpath) as im:
                    im.verify()
                with Image.open(fpath) as im2:
                    orig_mode = im2.mode
                    rgb = ImageOps.exif_transpose(im2).convert("RGB")
                    w, h = rgb.size
                    ph = str(imagehash.phash(rgb, hash_size=8))
                    dh = str(imagehash.dhash(rgb, hash_size=8))

                exact_hash_seen[fhash] = rel_p
                records.append(
                    ImageRecord(
                        raw_path=fpath,
                        rel_path=rel_p,
                        class_name=cls_name,
                        class_idx=cls_idx,
                        source_prefix=extract_source_prefix(fpath.name),
                        file_sha256=fhash,
                        phash=ph,
                        dhash=dh,
                        width=w,
                        height=h,
                        orig_mode=orig_mode,
                    )
                )
            except Exception as exc:
                corrupt_records.append({"path": str(fpath), "class_name": cls_name, "error": repr(exc)})

    print(f"[PREPROCESS] Valid images: {len(records)} | Corrupt: {len(corrupt_records)} | Exact dups removed: {len(exact_byte_dups)}")

    # Build leakage-safe clusters via Union-Find:
    # 1) Same (class_name, source_prefix) -> Roboflow augmentations of same original photo
    # 2) Same pHash or dHash within Hamming distance threshold (including cross-class near-dups)
    n = len(records)
    uf = UnionFind(n)

    prefix_buckets: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i, r in enumerate(records):
        prefix_buckets[(r.class_name, r.source_prefix)].append(i)
    for idxs in prefix_buckets.values():
        for j in idxs[1:]:
            uf.union(idxs[0], j)

    # Perceptual hash near-duplicate clustering (64-bit hashes via numpy bit-count)
    ph_bits = np.unpackbits(
        np.frombuffer(b"".join(bytes.fromhex(r.phash) for r in records), dtype=np.uint8).reshape(n, 8),
        axis=1,
    )
    dh_bits = np.unpackbits(
        np.frombuffer(b"".join(bytes.fromhex(r.dhash) for r in records), dtype=np.uint8).reshape(n, 8),
        axis=1,
    )
    ph_thresh = int(cfg["data"]["dedup"].get("phash_max_distance", 6))
    dh_thresh = int(cfg["data"]["dedup"].get("dhash_max_distance", 6))

    # Compare unique (class, prefix) representatives first for speed, then union clusters
    reps = [idxs[0] for idxs in prefix_buckets.values()]
    near_dup_pairs: list[dict[str, Any]] = []
    if len(reps) > 1:
        rep_ph = ph_bits[reps].astype(np.int16)
        rep_dh = dh_bits[reps].astype(np.int16)
        # Hamming distance matrix on reps (1426 x 1426 is tiny, ~2M ops)
        # d(a, b) = sum(a) + sum(b) - 2*(a @ b.T)
        ph_sum = rep_ph.sum(axis=1, keepdims=True)
        ph_dist = ph_sum + ph_sum.T - 2 * (rep_ph @ rep_ph.T)
        dh_sum = rep_dh.sum(axis=1, keepdims=True)
        dh_dist = dh_sum + dh_sum.T - 2 * (rep_dh @ rep_dh.T)

        match_i, match_j = np.where((ph_dist <= ph_thresh) & (dh_dist <= dh_thresh))
        for a_pos, b_pos in zip(match_i.tolist(), match_j.tolist()):
            if a_pos >= b_pos:
                continue
            ri, rj = reps[a_pos], reps[b_pos]
            uf.union(ri, rj)
            near_dup_pairs.append({
                "img_a": records[ri].rel_path,
                "class_a": records[ri].class_name,
                "img_b": records[rj].rel_path,
                "class_b": records[rj].class_name,
                "phash_dist": int(ph_dist[a_pos, b_pos]),
                "dhash_dist": int(dh_dist[a_pos, b_pos]),
                "cross_class": records[ri].class_name != records[rj].class_name,
            })

    root_to_gid: dict[int, str] = {}
    rows: list[dict[str, Any]] = []
    for i, r in enumerate(records):
        root = uf.find(i)
        if root not in root_to_gid:
            root_to_gid[root] = f"GRP-{len(root_to_gid):04d}"
        rows.append({
            "raw_path": r.rel_path,
            "class_name": r.class_name,
            "class_idx": r.class_idx,
            "source_prefix": r.source_prefix,
            "leakage_group": root_to_gid[root],
            "file_sha256": r.file_sha256,
            "phash": r.phash,
            "dhash": r.dhash,
            "width": r.width,
            "height": r.height,
            "orig_mode": r.orig_mode,
        })

    df = pd.DataFrame(rows)
    ratios = cfg["data"]["split_ratios"]
    df = _group_stratified_split(
        df,
        train_ratio=float(ratios["train"]),
        val_ratio=float(ratios["val"]),
        seed=seed,
    )

    # Materialize verified RGB images into data/processed/{split}/{class_name}/
    if materialize_processed:
        if processed_dir.exists():
            shutil.rmtree(processed_dir)
        processed_paths: list[str] = []
        repo_root = resolve_repo_path(".")
        for _, row in tqdm(df.iterrows(), total=len(df), desc="Writing processed RGB images", leave=False):
            src = resolve_repo_path(str(row["raw_path"]))
            dst_dir = processed_dir / str(row["split"]) / str(row["class_name"])
            dst_dir.mkdir(parents=True, exist_ok=True)
            dst = dst_dir / src.name
            with Image.open(src) as im:
                rgb = ImageOps.exif_transpose(im).convert("RGB")
                rgb.save(dst, format="JPEG", quality=95)
            processed_paths.append(str(dst.relative_to(repo_root)))
        df["processed_path"] = processed_paths
    else:
        df["processed_path"] = df["raw_path"]

    # Save split CSVs and manifest
    df.to_csv(splits_dir / "all_samples.csv", index=False)
    for sp in ("train", "val", "test"):
        df[df["split"] == sp].to_csv(splits_dir / f"{sp}.csv", index=False)

    # Leakage verification assertion
    split_groups = {sp: set(df[df["split"] == sp]["leakage_group"]) for sp in ("train", "val", "test")}
    tv_overlap = len(split_groups["train"] & split_groups["val"])
    tt_overlap = len(split_groups["train"] & split_groups["test"])
    vt_overlap = len(split_groups["val"] & split_groups["test"])
    assert tv_overlap == 0 and tt_overlap == 0 and vt_overlap == 0, "Leakage group overlap detected!"

    # Reports
    class_dist = {
        c: {
            "class_idx": class_to_idx[c],
            "total_images": int((df["class_name"] == c).sum()),
            "unique_groups": int(df[df["class_name"] == c]["leakage_group"].nunique()),
        }
        for c in class_names
    }
    split_summary: dict[str, Any] = {}
    for sp in ("train", "val", "test"):
        sub = df[df["split"] == sp]
        split_summary[sp] = {
            "total_images": int(len(sub)),
            "fraction": round(len(sub) / len(df), 4),
            "unique_groups": int(sub["leakage_group"].nunique()),
            "per_class": {c: int((sub["class_name"] == c).sum()) for c in class_names},
            "per_class_groups": {
                c: int(sub[sub["class_name"] == c]["leakage_group"].nunique()) for c in class_names
            },
        }

    save_json({"total_valid_images": len(df), "classes": class_dist}, reports_dir / "class_distribution_report.json")
    save_json(
        {
            "seed": seed,
            "target_ratios": ratios,
            "leakage_group_overlaps": {"train_val": tv_overlap, "train_test": tt_overlap, "val_test": vt_overlap},
            "splits": split_summary,
        },
        reports_dir / "dataset_split_report.json",
    )
    save_json(
        {
            "exact_byte_duplicates_removed": len(exact_byte_dups),
            "exact_byte_duplicate_details": exact_byte_dups,
            "unique_roboflow_prefix_groups": len(prefix_buckets),
            "merged_leakage_groups": len(root_to_gid),
            "near_duplicate_cluster_pairs_found": len(near_dup_pairs),
            "near_duplicate_pairs": near_dup_pairs,
        },
        reports_dir / "duplicate_report.json",
    )
    save_json(
        {
            "corrupt_count": len(corrupt_records),
            "corrupt_files": corrupt_records,
            "unsupported_count": len(unsupported_records),
            "unsupported_files": unsupported_records,
        },
        reports_dir / "corrupt_images_report.json",
    )
    save_json(
        {
            "classes": class_names,
            "class_to_idx": class_to_idx,
            "idx_to_class": {str(v): k for k, v in class_to_idx.items()},
            "total_images": len(df),
            "splits": {sp: len(df[df["split"] == sp]) for sp in ("train", "val", "test")},
        },
        splits_dir / "split_manifest.json",
    )

    with open(reports_dir / "dataset_config_snapshot.yaml", "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f, sort_keys=False)

    _save_preprocessing_charts(df, class_names, reports_dir)

    print("[PREPROCESS] Complete! Splits summary:")
    for sp, info in split_summary.items():
        print(f"  {sp.upper()}: {info['total_images']} images ({info['fraction']*100:.1f}%), {info['unique_groups']} groups | {info['per_class']}")
    return split_summary


if __name__ == "__main__":
    run_preprocessing()
