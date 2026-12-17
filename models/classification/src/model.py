"""Model definitions for UrbanSense AI road-issue classification."""

from __future__ import annotations

from typing import Any

import torch
import torch.nn as nn
from torchvision import models


SUPPORTED_ARCHITECTURES = ("mobilenet_v3_large", "mobilenet_v3_small")


def build_model(
    arch: str = "mobilenet_v3_large",
    num_classes: int = 5,
    pretrained: bool = True,
    dropout: float = 0.2,
) -> tuple[nn.Module, dict[str, Any]]:
    """Construct MobileNetV3-Large or MobileNetV3-Small with a 5-class head."""
    arch_key = arch.strip().lower()
    if arch_key not in SUPPORTED_ARCHITECTURES:
        raise ValueError(f"Unsupported architecture '{arch}'. Choose from {SUPPORTED_ARCHITECTURES}.")

    if arch_key == "mobilenet_v3_large":
        weights = models.MobileNet_V3_Large_Weights.IMAGENET1K_V2 if pretrained else None
        try:
            model = models.mobilenet_v3_large(weights=weights)
        except Exception as exc:
            raise RuntimeError(
                f"Failed to load pretrained IMAGENET1K_V2 weights for {arch_key}: {exc}"
            ) from exc
        weights_name = "IMAGENET1K_V2" if pretrained else "NONE"
    else:
        weights = models.MobileNet_V3_Small_Weights.IMAGENET1K_V1 if pretrained else None
        try:
            model = models.mobilenet_v3_small(weights=weights)
        except Exception as exc:
            raise RuntimeError(
                f"Failed to load pretrained IMAGENET1K_V1 weights for {arch_key}: {exc}"
            ) from exc
        weights_name = "IMAGENET1K_V1" if pretrained else "NONE"

    # Replace final classifier Linear layer (and optionally adjust dropout)
    # MobileNetV3 classifier: [Linear(last_conv, hidden), Hardswish, Dropout, Linear(hidden, 1000)]
    if isinstance(model.classifier[2], nn.Dropout):
        model.classifier[2] = nn.Dropout(p=dropout, inplace=True)
    in_features = model.classifier[-1].in_features
    model.classifier[-1] = nn.Linear(in_features, num_classes)

    total_params = sum(p.numel() for p in model.parameters())
    trainable_params = sum(p.numel() for p in model.parameters() if p.requires_grad)

    meta = {
        "architecture": arch_key,
        "num_classes": num_classes,
        "pretrained": pretrained,
        "weights": weights_name,
        "dropout": dropout,
        "total_params": total_params,
        "trainable_params": trainable_params,
    }
    return model, meta


def get_parameter_groups(
    model: nn.Module,
    lr_backbone: float = 1e-4,
    lr_head: float = 5e-4,
) -> list[dict[str, Any]]:
    """Separate pretrained backbone parameters from the new classification head."""
    backbone_params = []
    head_params = []
    for name, param in model.named_parameters():
        if not param.requires_grad:
            continue
        if name.startswith("classifier."):
            head_params.append(param)
        else:
            backbone_params.append(param)
    return [
        {"params": backbone_params, "lr": lr_backbone},
        {"params": head_params, "lr": lr_head},
    ]
