"""PyTorch Datasets & Domain-Balanced Samplers for Classifier V3."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
from PIL import Image, ImageOps
from torch.utils.data import Dataset, Sampler, WeightedRandomSampler

from models.classification.src.utils import resolve_repo_path

V3_CLASSES = [
    "Broken Road Sign Issues",  # 0
    "Damaged Road Issues",      # 1
    "Illegal Parking Issues",   # 2
    "Pothole Issues",           # 3
]
CLASS_TO_IDX = {c: i for i, c in enumerate(V3_CLASSES)}

# Special targets for verified RAD non-4-class annotations
TARGET_RAD_PAVEMENT_SUPERCLASS = -1  # Verified RoadDamages in {Damaged Road, Pothole}
TARGET_RAD_OUT_OF_SCOPE = -2         # Verified SpeedBump / Clean Moving Traffic


class V3ClassificationDataset(Dataset):
    """Unified V3 Dataset supporting exact 4-class Kaggle labels & verified RAD superclass targets."""

    def __init__(self, df: pd.DataFrame, transform: Any = None, crop_rad_bbox_prob: float = 0.0) -> None:
        self.df = df.reset_index(drop=True)
        self.transform = transform
        self.crop_rad_bbox_prob = crop_rad_bbox_prob
        self.paths = [resolve_repo_path(str(p)) for p in self.df["image_path"]]
        self.targets = [int(t) for t in self.df["target_id"]]
        self.domains = [str(d) for d in self.df["domain"]]

    def __len__(self) -> int:
        return len(self.df)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, int]:
        p = self.paths[index]
        target = self.targets[index]
        with Image.open(p) as im:
            rgb = ImageOps.exif_transpose(im).convert("RGB")

        # For wide 1920x1080 RAD images during training, optionally focus crop on lower road band
        # (never used during eval — eval always applies standard Resize(256)+CenterCrop(224)).
        if self.crop_rad_bbox_prob > 0.0 and self.domains[index] == "rad_indian_dashcam_rgb":
            if np.random.random() < self.crop_rad_bbox_prob:
                w, h = rgb.size
                # Keep bottom 75% and central 80% horizontal road view with slight jitter
                left = int(w * np.random.uniform(0.05, 0.20))
                right = int(w * np.random.uniform(0.80, 0.95))
                top = int(h * np.random.uniform(0.22, 0.42))
                rgb = rgb.crop((left, top, right, h))

        tensor = self.transform(rgb) if self.transform is not None else rgb
        return tensor, target


def load_v3_split_df(split_name: str, subset_filter: str | None = None) -> pd.DataFrame:
    csv_path = resolve_repo_path(f"models/classification/v3/splits/{split_name}.csv")
    df = pd.read_csv(csv_path)
    if subset_filter == "pavement_only":
        df = df[df["label"] == "RAD_RoadDamages"].copy()
    elif subset_filter == "oos_only":
        df = df[df["label"].isin(["OUT_OF_SCOPE_SPEED_BUMP", "OUT_OF_SCOPE_CLEAN_TRAFFIC", "OUT_OF_SCOPE_UNSURFACED"])].copy()

    targets: list[int] = []
    for lbl in df["label"]:
        if lbl in CLASS_TO_IDX:
            targets.append(CLASS_TO_IDX[lbl])
        elif lbl == "RAD_RoadDamages":
            targets.append(TARGET_RAD_PAVEMENT_SUPERCLASS)
        else:
            targets.append(TARGET_RAD_OUT_OF_SCOPE)
    df["target_id"] = targets
    return df.reset_index(drop=True)


def build_domain_balanced_kaggle_sampler(df: pd.DataFrame, seed: int = 42) -> WeightedRandomSampler:
    """Inverse-sqrt weighting over (class_idx, is_grayscale) to balance rare classes & domains."""
    keys = list(zip(df["target_id"].tolist(), df["is_grayscale"].tolist()))
    counts = Counter(keys)
    weights = np.array([1.0 / np.sqrt(counts[k]) for k in keys], dtype=np.float64)
    weights = weights / weights.mean()
    gen = torch.Generator()
    gen.manual_seed(seed)
    return WeightedRandomSampler(weights=torch.from_numpy(weights), num_samples=len(df), replacement=True, generator=gen)


class MixedDomainBatchSampler(Sampler[list[int]]):
    """Domain-balanced minibatch sampler mixing Kaggle (exact 4-class) + RAD RoadDamages + RAD OOS."""

    def __init__(
        self,
        kaggle_df: pd.DataFrame,
        rad_rd_indices: list[int],
        rad_oos_indices: list[int],
        batch_size: int = 32,
        n_rad_rd_per_batch: int = 8,
        n_rad_oos_per_batch: int = 3,
        seed: int = 42,
    ) -> None:
        self.batch_size = batch_size
        self.n_rd = min(n_rad_rd_per_batch, len(rad_rd_indices))
        self.n_oos = min(n_rad_oos_per_batch, len(rad_oos_indices))
        self.n_kaggle = batch_size - self.n_rd - self.n_oos

        self.kaggle_indices = np.arange(len(kaggle_df))
        k_targets = kaggle_df["target_id"].tolist()
        counts = Counter(k_targets)
        kw = np.array([1.0 / np.sqrt(counts[t]) for t in k_targets], dtype=np.float64)
        self.kaggle_probs = kw / kw.sum()

        self.rad_rd_indices = np.array(rad_rd_indices)
        self.rad_oos_indices = np.array(rad_oos_indices)
        self.n_batches = max(1, len(kaggle_df) // self.n_kaggle)
        self.rng = np.random.default_rng(seed)

    def __len__(self) -> int:
        return self.n_batches

    def __iter__(self):
        for _ in range(self.n_batches):
            k_pick = self.rng.choice(self.kaggle_indices, size=self.n_kaggle, replace=True, p=self.kaggle_probs)
            rd_pick = self.rng.choice(self.rad_rd_indices, size=self.n_rd, replace=len(self.rad_rd_indices) < self.n_rd)
            oos_pick = self.rng.choice(self.rad_oos_indices, size=self.n_oos, replace=len(self.rad_oos_indices) < self.n_oos)
            batch = np.concatenate([k_pick, rd_pick, oos_pick])
            self.rng.shuffle(batch)
            yield batch.tolist()
