"""Architecture factory for UrbanSense AI Classifier V4 (5 Classes).

Supports:
  - mobilenet_v3_small
  - mobilenet_v3_large
  - efficientnet_b0
  - resnet18
"""

from __future__ import annotations

from typing import Any

import torch.nn as nn
from torchvision import models

V4_CLASSES = [
    "POTHOLE",
    "DAMAGED_ROAD",
    "BROKEN_ROAD_SIGN",
    "ILLEGAL_PARKING",
    "CLEAN_ROAD",
]

V4_ARCHITECTURES = ("mobilenet_v3_small", "mobilenet_v3_large", "efficientnet_b0", "resnet18")


def build_v4_model(
    arch: str = "mobilenet_v3_small",
    num_classes: int = 5,
    pretrained: bool = True,
    dropout: float = 0.30,
) -> tuple[nn.Module, dict[str, Any]]:
    arch_key = arch.strip().lower()
    if arch_key not in V4_ARCHITECTURES:
        raise ValueError(f"Unsupported V4 architecture '{arch}'. Choose from {V4_ARCHITECTURES}.")

    if arch_key == "mobilenet_v3_small":
        weights = models.MobileNet_V3_Small_Weights.IMAGENET1K_V1 if pretrained else None
        model = models.mobilenet_v3_small(weights=weights)
        wname = "IMAGENET1K_V1" if pretrained else "NONE"
        if isinstance(model.classifier[2], nn.Dropout):
            model.classifier[2] = nn.Dropout(p=dropout, inplace=True)
        model.classifier[-1] = nn.Linear(model.classifier[-1].in_features, num_classes)
        head_prefix = "classifier."
    elif arch_key == "mobilenet_v3_large":
        weights = models.MobileNet_V3_Large_Weights.IMAGENET1K_V2 if pretrained else None
        model = models.mobilenet_v3_large(weights=weights)
        wname = "IMAGENET1K_V2" if pretrained else "NONE"
        if isinstance(model.classifier[2], nn.Dropout):
            model.classifier[2] = nn.Dropout(p=dropout, inplace=True)
        model.classifier[-1] = nn.Linear(model.classifier[-1].in_features, num_classes)
        head_prefix = "classifier."
    elif arch_key == "efficientnet_b0":
        weights = models.EfficientNet_B0_Weights.IMAGENET1K_V1 if pretrained else None
        model = models.efficientnet_b0(weights=weights)
        wname = "IMAGENET1K_V1" if pretrained else "NONE"
        if isinstance(model.classifier[0], nn.Dropout):
            model.classifier[0] = nn.Dropout(p=dropout, inplace=True)
        model.classifier[-1] = nn.Linear(model.classifier[-1].in_features, num_classes)
        head_prefix = "classifier."
    else:
        weights = models.ResNet18_Weights.IMAGENET1K_V1 if pretrained else None
        model = models.resnet18(weights=weights)
        wname = "IMAGENET1K_V1" if pretrained else "NONE"
        in_f = model.fc.in_features
        model.fc = nn.Sequential(nn.Dropout(p=dropout), nn.Linear(in_f, num_classes))
        head_prefix = "fc."

    total_params = sum(p.numel() for p in model.parameters())
    meta = {
        "architecture": arch_key,
        "num_classes": num_classes,
        "pretrained": pretrained,
        "weights": wname,
        "dropout": dropout,
        "total_params": total_params,
        "head_prefix": head_prefix,
    }
    return model, meta


def get_v4_parameter_groups(
    model: nn.Module,
    head_prefix: str = "classifier.",
    lr_backbone: float = 1.5e-4,
    lr_head: float = 6e-4,
) -> list[dict[str, Any]]:
    backbone_params, head_params = [], []
    for name, p in model.named_parameters():
        if not p.requires_grad:
            continue
        if name.startswith(head_prefix):
            head_params.append(p)
        else:
            backbone_params.append(p)
    return [
        {"params": backbone_params, "lr": lr_backbone},
        {"params": head_params, "lr": lr_head},
    ]
