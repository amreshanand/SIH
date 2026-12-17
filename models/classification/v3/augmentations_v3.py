"""Domain-invariant image augmentations for UrbanSense AI Classifier V3.

Addresses the root cause of V2's domain collapse: torchvision ColorJitter scales
hue/saturation multiplicatively, which leaves R==G==B grayscale asphalt images at
zero chroma. RandomGrayscaleTint + RandomCastShadow + RandomMotionBlurOrJPEG
inject realistic RGB lighting, cast-shadow, and dashcam-compression variation
without distorting semantic road defects.
"""

from __future__ import annotations

import io
import random
from typing import Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from torchvision import transforms

from models.classification.src.dataset import IMAGENET_MEAN, IMAGENET_STD


class RandomGrayscaleTint:
    """Apply subtle ambient daylight/streetlamp RGB tint to grayscale or low-chroma images."""

    _TINTS: Tuple[Tuple[float, float, float], ...] = (
        (1.06, 1.00, 0.90),  # warm afternoon sunlight
        (0.92, 0.98, 1.07),  # cool overcast / blue skylight
        (1.04, 1.02, 0.94),  # dusty dry asphalt
        (0.96, 1.02, 0.97),  # tree-canopy green cast
        (1.08, 0.97, 0.85),  # warm late-day / sodium-light road
        (0.94, 0.96, 1.02),  # hazy cool morning
    )

    def __init__(self, p: float = 0.60, strength: float = 0.85) -> None:
        self.p = p
        self.strength = strength

    def __call__(self, img: Image.Image) -> Image.Image:
        if random.random() >= self.p:
            return img
        rgb = img.convert("RGB")
        arr = np.asarray(rgb, dtype=np.float32)
        base_tint = random.choice(self._TINTS)
        # Smoothly vary gain per channel and blend with a slight blue/warm vertical gradient
        r_g = 1.0 + (base_tint[0] - 1.0) * random.uniform(0.5, 1.3) * self.strength
        g_g = 1.0 + (base_tint[1] - 1.0) * random.uniform(0.5, 1.3) * self.strength
        b_g = 1.0 + (base_tint[2] - 1.0) * random.uniform(0.5, 1.3) * self.strength
        gains = np.array([r_g, g_g, b_g], dtype=np.float32).reshape(1, 1, 3)
        tinted = np.clip(arr * gains, 0.0, 255.0).astype(np.uint8)
        return Image.fromarray(tinted, mode="RGB")


class RandomCastShadow:
    """Overlay soft polygonal cast shadow (tree/building/overhead structure) without erasing texture."""

    def __init__(self, p: float = 0.35, alpha_range: Tuple[float, float] = (0.50, 0.78)) -> None:
        self.p = p
        self.alpha_range = alpha_range

    def __call__(self, img: Image.Image) -> Image.Image:
        if random.random() >= self.p:
            return img
        rgb = img.convert("RGB")
        w, h = rgb.size
        mask = Image.new("L", (w, h), 255)
        draw = ImageDraw.Draw(mask)
        # Draw a polygonal half-plane across the image
        if random.random() < 0.5:
            x_top = random.randint(-w // 4, w)
            x_bot = random.randint(-w // 4, w)
            poly = [(0, 0), (max(0, x_top), 0), (max(0, x_bot), h), (0, h)]
        else:
            y_left = random.randint(h // 4, h)
            y_right = random.randint(h // 4, h)
            poly = [(0, y_left), (w, y_right), (w, h), (0, h)]
        dark_val = int(round(random.uniform(*self.alpha_range) * 255))
        draw.polygon(poly, fill=dark_val)
        mask = mask.filter(ImageFilter.GaussianBlur(radius=max(3.0, min(w, h) * 0.04)))
        arr = np.asarray(rgb, dtype=np.float32)
        m_arr = (np.asarray(mask, dtype=np.float32) / 255.0)[..., None]
        out = np.clip(arr * m_arr, 0.0, 255.0).astype(np.uint8)
        return Image.fromarray(out, mode="RGB")


class RandomDashcamArtifacts:
    """Simulate mild dashcam motion blur and JPEG compression artifacts."""

    def __init__(self, p: float = 0.25) -> None:
        self.p = p

    def __call__(self, img: Image.Image) -> Image.Image:
        if random.random() >= self.p:
            return img
        rgb = img.convert("RGB")
        if random.random() < 0.5:
            rgb = rgb.filter(ImageFilter.GaussianBlur(radius=random.uniform(0.4, 1.1)))
        if random.random() < 0.7:
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=random.randint(55, 88))
            buf.seek(0)
            rgb = Image.open(buf).convert("RGB")
        return rgb


def build_v3_transforms(mode: str = "domain_robust", image_size: int = 224) -> tuple[transforms.Compose, transforms.Compose]:
    """Build train/eval transforms for V3 Experiments A–E."""
    eval_tf = transforms.Compose([
        transforms.Resize(int(round(image_size * 256 / 224))),
        transforms.CenterCrop(image_size),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])

    if mode == "v2_repro":
        train_tf = transforms.Compose([
            transforms.RandomResizedCrop(image_size, scale=(0.75, 1.0), ratio=(0.85, 1.15)),
            transforms.RandomHorizontalFlip(p=0.5),
            transforms.RandomRotation(degrees=8),
            transforms.RandomGrayscale(p=0.35),
            transforms.ColorJitter(brightness=0.20, contrast=0.20, saturation=0.20, hue=0.04),
            transforms.ToTensor(),
            transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
            transforms.RandomErasing(p=0.15, scale=(0.02, 0.08)),
        ])
    elif mode in ("color_aug", "domain_robust"):
        train_tf = transforms.Compose([
            transforms.RandomResizedCrop(image_size, scale=(0.65, 1.0), ratio=(0.80, 1.25)),
            transforms.RandomHorizontalFlip(p=0.5),
            transforms.RandomRotation(degrees=8),
            RandomGrayscaleTint(p=0.60, strength=0.95),
            transforms.RandomGrayscale(p=0.45),
            transforms.ColorJitter(brightness=0.30, contrast=0.30, saturation=0.30, hue=0.06),
            RandomCastShadow(p=0.35),
            RandomDashcamArtifacts(p=0.25),
            transforms.ToTensor(),
            transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
            transforms.RandomErasing(p=0.10, scale=(0.02, 0.06)),
        ])
    else:
        raise ValueError(f"Unknown V3 transform mode: {mode}")

    return train_tf, eval_tf
