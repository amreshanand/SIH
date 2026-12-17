"""Model builders for UrbanSense AI Classifier V3 (MobileNetV3-Large/Small & EfficientNet-B0)."""

from __future__ import annotations

from typing import Any

import torch.nn as nn
from torchvision import models

V3_SUPPORTED_ARCHITECTURES = ("mobilenet_v3_large", "mobilenet_v3_small", "efficientnet_b0")


def build_v3_model(
    arch: str = "mobilenet_v3_large",
    num_classes: int = 4,
    pretrained: bool = True,
    dropout: float = 0.35,
) -> tuple[nn.Module, dict[str, Any]]:
    arch_key = arch.strip().lower()
    if arch_key not in V3_SUPPORTED_ARCHITECTURES:
        raise ValueError(f"Unsupported architecture '{arch}'. Choose from {V3_SUPPORTED_ARCHITECTURES}.")

    if arch_key == "mobilenet_v3_large":
        weights = models.MobileNet_V3_Large_Weights.IMAGENET1K_V2 if pretrained else None
        model = models.mobilenet_v3_large(weights=weights)
        weights_name = "IMAGENET1K_V2" if pretrained else "NONE"
        if isinstance(model.classifier[2], nn.Dropout):
            model.classifier[2] = nn.Dropout(p=dropout, inplace=True)
        in_features = model.classifier[-1].in_features
        model.classifier[-1] = nn.Linear(in_features, num_classes)
    elif arch_key == "mobilenet_v3_small":
        weights = models.MobileNet_V3_Small_Weights.IMAGENET1K_V1 if pretrained else None
        model = models.mobilenet_v3_small(weights=weights)
        weights_name = "IMAGENET1K_V1" if pretrained else "NONE"
        if isinstance(model.classifier[2], nn.Dropout):
            model.classifier[2] = nn.Dropout(p=dropout, inplace=True)
        in_features = model.classifier[-1].in_features
        model.classifier[-1] = nn.Linear(in_features, num_classes)
    else:
        weights = models.EfficientNet_B0_Weights.IMAGENET1K_V1 if pretrained else None
        model = models.efficientnet_b0(weights=weights)
        weights_name = "IMAGENET1K_V1" if pretrained else "NONE"
        if isinstance(model.classifier[0], nn.Dropout):
            model.classifier[0] = nn.Dropout(p=dropout, inplace=True)
        in_features = model.classifier[-1].in_features
        model.classifier[-1] = nn.Linear(in_features, num_classes)

    total_params = sum(p.numel() for p in model.parameters())
    meta = {
        "architecture": arch_key,
        "num_classes": num_classes,
        "pretrained": pretrained,
        "weights": weights_name,
        "dropout": dropout,
        "total_params": total_params,
    }
    return model, meta


def get_v3_parameter_groups(
    model: nn.Module,
    lr_backbone: float = 1e-4,
    lr_head: float = 5e-4,
) -> list[dict[str, Any]]:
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
