"""Shared utilities for UrbanSense AI road-issue classification."""

from __future__ import annotations

import json
import os
import random
from pathlib import Path
from typing import Any

import numpy as np
import torch
import yaml


REPO_ROOT = Path(__file__).resolve().parents[3]
WORKSPACE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = WORKSPACE_DIR / "config.yaml"


def load_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Load YAML configuration file."""
    path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def resolve_repo_path(relative_or_abs: str | Path) -> Path:
    """Resolve a path relative to the repository root if not already absolute."""
    p = Path(relative_or_abs)
    return p if p.is_absolute() else (REPO_ROOT / p)


def set_seed(seed: int = 42) -> None:
    """Set deterministic seeds across Python, NumPy, and PyTorch."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    if hasattr(torch, "mps") and torch.backends.mps.is_available():
        try:
            torch.mps.manual_seed(seed)
        except Exception:
            pass


def select_device(preferred: str = "auto") -> torch.device:
    """Automatically select Apple MPS -> CUDA -> CPU with fallback."""
    pref = (preferred or "auto").lower()
    if pref != "auto":
        if pref == "mps" and torch.backends.mps.is_available():
            return torch.device("mps")
        if pref == "cuda" and torch.cuda.is_available():
            return torch.device("cuda")
        return torch.device("cpu")

    if torch.backends.mps.is_available() and torch.backends.mps.is_built():
        try:
            _ = torch.zeros(1, device="mps")
            return torch.device("mps")
        except Exception:
            pass
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def get_file_size_mb(path: str | Path) -> float:
    """Return file size in megabytes rounded to 2 decimal places."""
    p = Path(path)
    if not p.exists():
        return 0.0
    return round(os.path.getsize(p) / (1024.0 * 1024.0), 2)


def save_json(data: Any, path: str | Path) -> None:
    """Write JSON with pretty formatting and automatic directory creation."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def load_json(path: str | Path) -> Any:
    """Load JSON file."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)
