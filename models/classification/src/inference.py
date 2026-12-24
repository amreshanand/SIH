"""Reusable inference engine for UrbanSense AI road-issue classifiers (V1 & V2)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Sequence, Union

import numpy as np
import torch
from PIL import Image, ImageOps
from torchvision import transforms

from .model import build_model
from .utils import resolve_repo_path, select_device

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]


DEFAULT_V1_ARTIFACT_PATH = Path("models/classification/artifacts/road_issue_classifier.pt")
DEFAULT_ARTIFACT_PATH = Path("models/classification/artifacts/v2/road_issue_classifier_v2.pt")


def build_inference_transform(
    image_size: int = 224,
    mean: Sequence[float] = IMAGENET_MEAN,
    std: Sequence[float] = IMAGENET_STD,
) -> transforms.Compose:
    """Exact validation/test preprocessing pipeline."""
    return transforms.Compose([
        transforms.Resize(int(round(image_size * 256 / 224))),
        transforms.CenterCrop(image_size),
        transforms.ToTensor(),
        transforms.Normalize(mean=list(mean), std=list(std)),
    ])


class RoadIssueClassifier:
    """Production-ready wrapper with temperature calibration & out-of-scope gating."""

    def __init__(
        self,
        checkpoint_path: str | Path = DEFAULT_ARTIFACT_PATH,
        device: str = "auto",
        conf_threshold: float | None = None,
        margin_threshold: float | None = None,
        apply_oos_gating: bool = True,
    ) -> None:
        self.checkpoint_path = resolve_repo_path(checkpoint_path)
        if not self.checkpoint_path.exists():
            raise FileNotFoundError(f"Classifier artifact not found: {self.checkpoint_path}")

        self.device = select_device(device)
        ckpt = torch.load(self.checkpoint_path, map_location="cpu", weights_only=False)

        self.model_version: str = str(ckpt.get("model_version", "v1.0.0"))
        self.architecture: str = ckpt.get("architecture") or ckpt["model_meta"]["architecture"]
        self.class_names: list[str] = list(ckpt["class_names"])
        self.image_size: int = int(ckpt.get("image_size", 224))
        self.temperature: float = max(1e-4, float(ckpt.get("temperature", 1.0)))
        self.conf_threshold: float = float(
            conf_threshold
            if conf_threshold is not None
            else ckpt.get("recommended_conf_threshold", 0.55)
        )
        self.margin_threshold: float = float(
            margin_threshold
            if margin_threshold is not None
            else ckpt.get("recommended_margin_threshold", 0.15)
        )
        self.apply_oos_gating = apply_oos_gating

        mean = ckpt.get("imagenet_mean", IMAGENET_MEAN)
        std = ckpt.get("imagenet_std", IMAGENET_STD)
        self.transform = build_inference_transform(self.image_size, mean=mean, std=std)

        if self.architecture == "efficientnet_b0":
            from models.classification.v3.models_v3 import build_v3_model
            self.model, _ = build_v3_model(
                arch=self.architecture,
                num_classes=len(self.class_names),
                pretrained=False,
            )
        else:
            self.model, _ = build_model(
                arch=self.architecture,
                num_classes=len(self.class_names),
                pretrained=False,
            )
        self.model.load_state_dict(ckpt["model_state_dict"])
        self.model.eval()
        try:
            self.model = self.model.to(self.device)
        except RuntimeError:
            self.device = torch.device("cpu")
            self.model = self.model.to(self.device)

    @staticmethod
    def _to_pil_rgb(source: Union[str, Path, Image.Image, np.ndarray]) -> Image.Image:
        if isinstance(source, (str, Path)):
            p = Path(source)
            if not p.exists() or not p.is_file():
                raise FileNotFoundError(f"Image file not found: {p}")
            with Image.open(p) as im:
                im.verify()
            with Image.open(p) as im2:
                return ImageOps.exif_transpose(im2).convert("RGB")
        if isinstance(source, Image.Image):
            return ImageOps.exif_transpose(source).convert("RGB")
        if isinstance(source, np.ndarray):
            if source.ndim != 3 or source.shape[2] not in (3, 4):
                raise ValueError(f"Expected HxWx3/4 numpy array, got shape {source.shape}")
            arr = source[:, :, :3]
            return Image.fromarray(arr.astype(np.uint8)).convert("RGB")
        raise TypeError(f"Unsupported image input type: {type(source)}")

    def _forward_batch(self, batch_tensor: torch.Tensor) -> np.ndarray:
        """Run forward pass with temperature scaling and MPS -> CPU fallback."""
        with torch.no_grad():
            try:
                x = batch_tensor.to(self.device)
                logits = self.model(x) / self.temperature
                if self.device.type == "mps":
                    torch.mps.synchronize()
                probs = torch.softmax(logits, dim=1).detach().cpu().numpy()
                return probs
            except RuntimeError as exc:
                if self.device.type == "mps":
                    self.device = torch.device("cpu")
                    self.model = self.model.to(self.device)
                    logits = self.model(batch_tensor.to(self.device)) / self.temperature
                    return torch.softmax(logits, dim=1).detach().cpu().numpy()
                raise exc

    def _format_prediction(self, probs_arr: np.ndarray, elapsed_ms: float) -> dict[str, Any]:
        sorted_vals = np.sort(probs_arr)[::-1]
        pred_idx = int(np.argmax(probs_arr))
        raw_top_class = self.class_names[pred_idx]
        conf = float(probs_arr[pred_idx])
        second = float(sorted_vals[1]) if len(sorted_vals) > 1 else 0.0
        margin = max(0.0, conf - second)

        reasons: list[str] = []
        if conf < self.conf_threshold:
            reasons.append(f"confidence {conf:.3f} < {self.conf_threshold:.2f}")
        if margin < self.margin_threshold:
            reasons.append(f"margin {margin:.3f} < {self.margin_threshold:.2f}")
        out_of_scope = len(reasons) > 0
        pred_class = "OUT_OF_SCOPE" if (self.apply_oos_gating and out_of_scope) else raw_top_class

        prob_map = {
            cls_name: round(float(probs_arr[i]), 6)
            for i, cls_name in enumerate(self.class_names)
        }
        return {
            "valid": True,
            "error": None,
            "model_version": self.model_version,
            "architecture": self.architecture,
            "temperature": round(self.temperature, 4),
            "predicted_class": pred_class,
            "raw_top_class": raw_top_class,
            "confidence": round(conf, 6),
            "confidence_pct": round(conf * 100.0, 2),
            "margin": round(margin, 6),
            "out_of_scope": out_of_scope,
            "out_of_scope_reason": "; ".join(reasons) if reasons else None,
            "probabilities": prob_map,
            "inference_time_ms": round(elapsed_ms, 2),
            "device": str(self.device),
        }

    def predict(self, image: Union[str, Path, Image.Image, np.ndarray]) -> dict[str, Any]:
        """Classify a single image and return class, calibrated probabilities, margin, and latency."""
        t0 = time.perf_counter()
        try:
            pil_img = self._to_pil_rgb(image)
            tensor = self.transform(pil_img).unsqueeze(0)
            probs_arr = self._forward_batch(tensor)[0]
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            return self._format_prediction(probs_arr, elapsed_ms)
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            return {
                "valid": False,
                "error": str(exc),
                "model_version": self.model_version,
                "architecture": self.architecture,
                "temperature": round(self.temperature, 4),
                "predicted_class": None,
                "raw_top_class": None,
                "confidence": 0.0,
                "confidence_pct": 0.0,
                "margin": 0.0,
                "out_of_scope": True,
                "out_of_scope_reason": f"invalid_input: {exc}",
                "probabilities": {},
                "inference_time_ms": round(elapsed_ms, 2),
                "device": str(self.device),
            }

    def predict_batch(
        self,
        images: Sequence[Union[str, Path, Image.Image, np.ndarray]],
        batch_size: int = 32,
    ) -> list[dict[str, Any]]:
        """Classify a sequence of images in batches while isolating invalid inputs."""
        results: list[dict[str, Any] | None] = [None] * len(images)
        valid_indices: list[int] = []
        tensors: list[torch.Tensor] = []

        for idx, item in enumerate(images):
            try:
                pil_img = self._to_pil_rgb(item)
                tensors.append(self.transform(pil_img))
                valid_indices.append(idx)
            except Exception as exc:
                results[idx] = {
                    "valid": False,
                    "error": str(exc),
                    "model_version": self.model_version,
                    "architecture": self.architecture,
                    "temperature": round(self.temperature, 4),
                    "predicted_class": None,
                    "raw_top_class": None,
                    "confidence": 0.0,
                    "confidence_pct": 0.0,
                    "margin": 0.0,
                    "out_of_scope": True,
                    "out_of_scope_reason": f"invalid_input: {exc}",
                    "probabilities": {},
                    "inference_time_ms": 0.0,
                    "device": str(self.device),
                }

        bs = max(1, batch_size)
        for start in range(0, len(tensors), bs):
            chunk_tensors = tensors[start : start + bs]
            chunk_indices = valid_indices[start : start + bs]
            batch = torch.stack(chunk_tensors, dim=0)
            t0 = time.perf_counter()
            probs_mat = self._forward_batch(batch)
            per_item_ms = (time.perf_counter() - t0) * 1000.0 / len(chunk_tensors)

            for row_i, orig_idx in enumerate(chunk_indices):
                results[orig_idx] = self._format_prediction(probs_mat[row_i], per_item_ms)

        return [r for r in results if r is not None]
