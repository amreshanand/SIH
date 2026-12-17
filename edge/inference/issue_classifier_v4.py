"""UrbanSense AI Edge Integration Adapter for Classifier V4 (5-Class + ROI Pipeline).

Implements:
    Traffic frame -> YOLO detection -> Detection filtering -> Road-relevant ROI extraction
    -> ROI preprocessing -> V4 classifier -> Confidence & margin gating (UNKNOWN/OUT_OF_SCOPE)

Strictly preserves:
    - Existing 9-class YOLOv8 road-damage & COCO detectors
    - Frozen V2 production classifier (`edge/inference/issue_classifier.py`)
    - Experimental V3 classifier (`edge/inference/issue_classifier_v3.py`)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import time
from typing import Any

import cv2
import numpy as np
from PIL import Image
import torch
from torchvision import transforms

from edge.inference.roi_extractor import ExtractedROI, extract_road_roi
from models.classification.v4.models_v4 import V4_CLASSES, build_v4_model

DEFAULT_V4_ARTIFACT_PATH = Path("models/classification/v4/artifacts/road_issue_classifier_v4.pt")
CLASSIFIER_V4_VERSION = "v4.0.0"
CLASSIFIER_V4_TAXONOMY = "5_class_domain_generalized_v4"

V4_TO_URBANSENSE_LABEL: dict[str, str] = {
    "POTHOLE": "pothole",
    "DAMAGED_ROAD": "damaged_road",
    "BROKEN_ROAD_SIGN": "broken_road_sign",
    "ILLEGAL_PARKING": "illegal_parking",
    "CLEAN_ROAD": "clean_road",
    "OUT_OF_SCOPE": "out_of_scope",
    "UNKNOWN": "unknown",
}

V4_TO_YOLO_COMPATIBILITY: dict[str, list[str]] = {
    "POTHOLE": ["pothole"],
    "DAMAGED_ROAD": [
        "longitudinal_crack",
        "transverse_crack",
        "alligator_crack",
        "edge_break",
        "rutting",
        "surface_wear",
        "patch_failure",
    ],
    "BROKEN_ROAD_SIGN": [],
    "ILLEGAL_PARKING": [],
    "CLEAN_ROAD": [],
    "OUT_OF_SCOPE": [],
    "UNKNOWN": [],
}

V4_COMPATIBILITY_NOTES: dict[str, str] = {
    "POTHOLE": "Compatible with 9-class YOLO defect 'pothole'.",
    "DAMAGED_ROAD": "Compatible with 9-class YOLO surface/crack defect family (non-pothole).",
    "BROKEN_ROAD_SIGN": "Auxiliary signage defect class; no 9-class YOLO pavement-defect equivalent.",
    "ILLEGAL_PARKING": "Auxiliary traffic/curb violation class; no 9-class YOLO pavement-defect equivalent.",
    "CLEAN_ROAD": "Intact normal road / hard-negative condition; suppresses false road-defect alerts.",
    "OUT_OF_SCOPE": "Below calibrated confidence/margin threshold; routed for human verification.",
    "UNKNOWN": "Uncertain or missing road ROI; routed for human verification.",
}


def resolve_v4_yolo_compatibility(predicted_class: str) -> tuple[list[str], str]:
    classes = list(V4_TO_YOLO_COMPATIBILITY.get(predicted_class, []))
    note = V4_COMPATIBILITY_NOTES.get(
        predicted_class,
        "Unrecognized V4 classification label; treated as UNKNOWN.",
    )
    return classes, note


def _select_device(requested: str = "auto") -> tuple[torch.device, str | None]:
    req = requested.strip().lower()
    if req == "auto":
        if torch.backends.mps.is_available():
            return torch.device("mps"), None
        if torch.cuda.is_available():
            return torch.device("cuda"), None
        return torch.device("cpu"), "MPS/CUDA unavailable; running V4 on CPU."
    if req == "mps":
        if torch.backends.mps.is_available():
            return torch.device("mps"), None
        return torch.device("cpu"), "Requested MPS unavailable; fell back to CPU."
    if req == "cuda":
        if torch.cuda.is_available():
            return torch.device("cuda"), None
        return torch.device("cpu"), "Requested CUDA unavailable; fell back to CPU."
    return torch.device("cpu"), None


@dataclass(frozen=True)
class V4ClassificationResult:
    valid: bool
    predicted_class: str
    raw_top_class: str | None
    urbansense_label: str
    confidence: float
    margin: float
    temperature: float
    probabilities: dict[str, float]
    inference_time_ms: float
    inference_mode: str
    roi_bbox: list[int] | None = None
    yolo_detection: dict[str, Any] | None = None
    source_video_id: str | None = None
    frame_index: int | None = None
    model_name: str = "UrbanSense Road-Issue Classifier V4"
    model_version: str = CLASSIFIER_V4_VERSION
    model_architecture: str = "mobilenet_v3_small"
    taxonomy: str = CLASSIFIER_V4_TAXONOMY
    deployment_status: str = "EXPERIMENTAL"
    domain_evaluation_status: str = "FRESH_MULTI_SOURCE_V4"
    out_of_scope: bool = False
    out_of_scope_reason: str | None = None
    human_review_status: str = "PENDING_REVIEW"
    compatible_yolo_classes: list[str] = field(default_factory=list)
    compatibility_note: str | None = None
    agrees_with_detector: bool | None = None
    error: str | None = None

    def to_classification_evidence(self) -> dict[str, Any]:
        sorted_preds = [
            {"class_name": k, "probability": round(float(v), 6)}
            for k, v in sorted(self.probabilities.items(), key=lambda kv: kv[1], reverse=True)
        ]
        return {
            "model_name": self.model_name,
            "model_version": self.model_version,
            "original_model_version": self.model_version,
            "model_architecture": self.model_architecture,
            "taxonomy": self.taxonomy,
            "deployment_status": self.deployment_status,
            "domain_evaluation_status": self.domain_evaluation_status,
            "predicted_class": self.predicted_class,
            "raw_top_class": self.raw_top_class,
            "confidence": round(float(self.confidence), 6),
            "margin": round(float(self.margin), 6),
            "temperature": round(float(self.temperature), 4),
            "predictions": sorted_preds,
            "out_of_scope": self.out_of_scope,
            "out_of_scope_reason": self.out_of_scope_reason,
            "human_review_status": self.human_review_status,
            "inference_mode": self.inference_mode,
            "roi_bbox": [int(round(v)) for v in self.roi_bbox] if self.roi_bbox is not None else None,
            "yolo_detection": dict(self.yolo_detection) if self.yolo_detection is not None else None,
            "source_video_id": self.source_video_id,
            "frame_index": self.frame_index,
            "compatible_yolo_classes": list(self.compatible_yolo_classes),
            "compatibility_note": self.compatibility_note,
            "inference_time_ms": round(float(self.inference_time_ms), 2),
        }

    def to_metadata(self) -> dict[str, Any]:
        return {
            "aux_classifier_version": self.model_version,
            "aux_classifier_class": self.predicted_class,
            "aux_raw_top_class": self.raw_top_class,
            "aux_urbansense_label": self.urbansense_label,
            "aux_confidence": round(self.confidence, 4),
            "aux_margin": round(self.margin, 4),
            "aux_out_of_scope": self.out_of_scope,
            "aux_inference_mode": self.inference_mode,
            "aux_roi_bbox": self.roi_bbox,
            "aux_deployment_status": self.deployment_status,
            "aux_probabilities": self.probabilities,
            "aux_inference_ms": self.inference_time_ms,
            "aux_agrees_with_detector": self.agrees_with_detector,
            "classification": self.to_classification_evidence(),
        }


class V4IssueClassifierAdapter:
    """Production-safe ROI + V4 Classifier inference adapter."""

    def __init__(
        self,
        checkpoint_path: str | Path = DEFAULT_V4_ARTIFACT_PATH,
        device: str = "auto",
        min_confidence: float | None = None,
        min_margin: float | None = None,
        roi_padding_ratio: float = 0.25,
        allow_road_band_roi: bool = True,
        allow_full_frame_fallback: bool = False,
    ) -> None:
        self.checkpoint_path = Path(checkpoint_path)
        self.device_req = device
        self.override_conf = min_confidence
        self.override_margin = min_margin
        self.roi_padding_ratio = roi_padding_ratio
        self.allow_road_band_roi = allow_road_band_roi
        self.allow_full_frame_fallback = allow_full_frame_fallback

        self._model: torch.nn.Module | None = None
        self._transform: transforms.Compose | None = None
        self._device: torch.device = torch.device("cpu")
        self._fallback_notice: str | None = None
        self._meta: dict[str, Any] = {}
        self._load_error: str | None = None

    @property
    def is_available(self) -> bool:
        return self._ensure_loaded()

    @property
    def deployment_status(self) -> str:
        return str(self._meta.get("deployment_status", "EXPERIMENTAL"))

    def _ensure_loaded(self) -> bool:
        if self._model is not None:
            return True
        if self._load_error is not None:
            return False
        if not self.checkpoint_path.exists():
            self._load_error = f"V4 checkpoint not found: {self.checkpoint_path}"
            return False
        try:
            ckpt = torch.load(self.checkpoint_path, map_location="cpu", weights_only=False)
            arch = str(ckpt.get("architecture", "mobilenet_v3_small"))
            class_names = list(ckpt.get("class_names", V4_CLASSES))
            model, _ = build_v4_model(arch=arch, num_classes=len(class_names), pretrained=False)
            model.load_state_dict(ckpt["model_state_dict"])
            device, notice = _select_device(self.device_req)
            if notice:
                print(f"[V4ClassifierAdapter] {notice}")
            self._device = device
            self._fallback_notice = notice
            model.to(device)
            model.eval()
            self._model = model

            img_sz = int(ckpt.get("image_size", 224))
            mean = list(ckpt.get("normalize_mean", [0.485, 0.456, 0.406]))
            std = list(ckpt.get("normalize_std", [0.229, 0.224, 0.225]))
            self._transform = transforms.Compose([
                transforms.Resize((img_sz, img_sz)),
                transforms.ToTensor(),
                transforms.Normalize(mean=mean, std=std),
            ])
            self._meta = {
                "model_name": str(ckpt.get("model_name", "UrbanSense Road-Issue Classifier V4")),
                "model_version": str(ckpt.get("model_version", CLASSIFIER_V4_VERSION)),
                "model_architecture": arch,
                "taxonomy": str(ckpt.get("taxonomy", CLASSIFIER_V4_TAXONOMY)),
                "class_names": class_names,
                "temperature": float(ckpt.get("temperature", 1.0)),
                "conf_threshold": float(
                    self.override_conf if self.override_conf is not None else ckpt.get("conf_threshold", 0.55)
                ),
                "margin_threshold": float(
                    self.override_margin if self.override_margin is not None else ckpt.get("margin_threshold", 0.15)
                ),
                "deployment_status": str(ckpt.get("deployment_status", "EXPERIMENTAL")),
                "domain_evaluation_status": str(ckpt.get("domain_evaluation_status", "FRESH_MULTI_SOURCE_V4")),
            }
            return True
        except Exception as exc:
            self._load_error = str(exc)
            return False

    def _infer_tensor_batch(self, tensors: torch.Tensor) -> tuple[np.ndarray, float]:
        assert self._model is not None
        t0 = time.perf_counter()
        try:
            with torch.inference_mode():
                logits = self._model(tensors.to(self._device))
                temp = max(0.05, float(self._meta.get("temperature", 1.0)))
                probs = torch.softmax(logits / temp, dim=1).detach().cpu().numpy()
        except RuntimeError as exc:
            # Explicit MPS fallback to CPU if an op fails
            if self._device.type == "mps":
                print(f"[V4ClassifierAdapter] MPS inference failed ({exc}); falling back to CPU.")
                self._device = torch.device("cpu")
                self._model.to(self._device)
                with torch.inference_mode():
                    logits = self._model(tensors.to(self._device))
                    temp = max(0.05, float(self._meta.get("temperature", 1.0)))
                    probs = torch.softmax(logits / temp, dim=1).detach().cpu().numpy()
            else:
                raise
        dt_ms = (time.perf_counter() - t0) * 1000.0
        return probs, dt_ms

    def _build_result_from_probs(
        self,
        prob_vec: np.ndarray,
        dt_ms: float,
        roi: ExtractedROI,
        detector_class: str | None = None,
        source_video_id: str | None = None,
        frame_index: int | None = None,
    ) -> V4ClassificationResult:
        class_names: list[str] = self._meta["class_names"]
        probs = {cls: float(prob_vec[i]) for i, cls in enumerate(class_names)}
        sorted_vals = sorted(probs.items(), key=lambda kv: kv[1], reverse=True)
        top_cls, top_conf = sorted_vals[0]
        second_conf = sorted_vals[1][1] if len(sorted_vals) > 1 else 0.0
        margin = max(0.0, top_conf - second_conf)

        conf_thr = self._meta["conf_threshold"]
        margin_thr = self._meta["margin_threshold"]
        reasons: list[str] = []
        if top_conf < conf_thr:
            reasons.append(f"confidence {top_conf:.3f} < {conf_thr:.3f}")
        if margin < margin_thr:
            reasons.append(f"margin {margin:.3f} < {margin_thr:.3f}")

        is_oos = len(reasons) > 0
        final_cls = "OUT_OF_SCOPE" if is_oos else top_cls
        review_status = "PENDING_REVIEW" if is_oos else "AUTO_CONFIRMED"
        compat, compat_note = resolve_v4_yolo_compatibility(final_cls)

        agrees: bool | None = None
        if not is_oos and detector_class:
            det_norm = detector_class.strip().lower()
            if final_cls == "CLEAN_ROAD":
                agrees = False
            elif compat:
                agrees = det_norm in compat

        return V4ClassificationResult(
            valid=True,
            predicted_class=final_cls,
            raw_top_class=top_cls,
            urbansense_label=V4_TO_URBANSENSE_LABEL.get(final_cls, "unknown"),
            confidence=top_conf,
            margin=margin,
            temperature=self._meta["temperature"],
            probabilities=probs,
            inference_time_ms=dt_ms,
            inference_mode=roi.inference_mode,
            roi_bbox=roi.roi_bbox,
            yolo_detection=roi.yolo_detection,
            source_video_id=source_video_id,
            frame_index=frame_index,
            model_name=self._meta["model_name"],
            model_version=self._meta["model_version"],
            model_architecture=self._meta["model_architecture"],
            taxonomy=self._meta["taxonomy"],
            deployment_status=self._meta["deployment_status"],
            domain_evaluation_status=self._meta["domain_evaluation_status"],
            out_of_scope=is_oos,
            out_of_scope_reason="; ".join(reasons) if reasons else None,
            human_review_status=review_status,
            compatible_yolo_classes=compat,
            compatibility_note=compat_note,
            agrees_with_detector=agrees,
        )

    def classify_bgr_frame(
        self,
        frame_bgr: np.ndarray,
        detections: list[dict[str, Any]] | None = None,
        detector_class: str | None = None,
        source_video_id: str | None = None,
        frame_index: int | None = None,
        allow_full_frame_fallback: bool | None = None,
    ) -> V4ClassificationResult:
        """Extract road-relevant ROI from BGR frame & classify via V4."""
        if frame_bgr is None or not isinstance(frame_bgr, np.ndarray) or frame_bgr.size == 0:
            return V4ClassificationResult(
                valid=False,
                predicted_class="UNKNOWN",
                raw_top_class=None,
                urbansense_label="unknown",
                confidence=0.0,
                margin=0.0,
                temperature=1.0,
                probabilities={},
                inference_time_ms=0.0,
                inference_mode="NO_ROI",
                source_video_id=source_video_id,
                frame_index=frame_index,
                out_of_scope=True,
                out_of_scope_reason="Invalid or empty input frame",
                human_review_status="PENDING_REVIEW",
                error="Invalid or empty input frame",
            )

        if not self._ensure_loaded() or self._transform is None:
            return V4ClassificationResult(
                valid=False,
                predicted_class="UNKNOWN",
                raw_top_class=None,
                urbansense_label="unknown",
                confidence=0.0,
                margin=0.0,
                temperature=1.0,
                probabilities={},
                inference_time_ms=0.0,
                inference_mode="NO_ROI",
                source_video_id=source_video_id,
                frame_index=frame_index,
                out_of_scope=True,
                out_of_scope_reason=self._load_error or "V4 model unavailable",
                human_review_status="PENDING_REVIEW",
                error=self._load_error or "V4 model unavailable",
            )

        use_ff = self.allow_full_frame_fallback if allow_full_frame_fallback is None else allow_full_frame_fallback
        roi = extract_road_roi(
            frame_bgr,
            detections=detections,
            padding_ratio=self.roi_padding_ratio,
            allow_road_band_roi=self.allow_road_band_roi,
            allow_full_frame_fallback=use_ff,
        )
        if not roi.valid or roi.crop_bgr is None:
            compat, note = resolve_v4_yolo_compatibility("UNKNOWN")
            return V4ClassificationResult(
                valid=True,
                predicted_class="UNKNOWN",
                raw_top_class=None,
                urbansense_label="unknown",
                confidence=0.0,
                margin=0.0,
                temperature=self._meta["temperature"],
                probabilities={c: 0.0 for c in self._meta["class_names"]},
                inference_time_ms=0.0,
                inference_mode=roi.inference_mode,
                roi_bbox=roi.roi_bbox,
                yolo_detection=roi.yolo_detection,
                source_video_id=source_video_id,
                frame_index=frame_index,
                model_name=self._meta["model_name"],
                model_version=self._meta["model_version"],
                model_architecture=self._meta["model_architecture"],
                taxonomy=self._meta["taxonomy"],
                deployment_status=self._meta["deployment_status"],
                domain_evaluation_status=self._meta["domain_evaluation_status"],
                out_of_scope=True,
                out_of_scope_reason=roi.reason,
                human_review_status="PENDING_REVIEW",
                compatible_yolo_classes=compat,
                compatibility_note=note,
                agrees_with_detector=None,
            )

        rgb = cv2.cvtColor(roi.crop_bgr, cv2.COLOR_BGR2RGB)
        tensor = self._transform(Image.fromarray(rgb)).unsqueeze(0)
        probs, dt_ms = self._infer_tensor_batch(tensor)
        det_cls = detector_class or (roi.yolo_detection.get("class_name") if roi.yolo_detection else None)
        return self._build_result_from_probs(
            probs[0],
            dt_ms=dt_ms,
            roi=roi,
            detector_class=det_cls,
            source_video_id=source_video_id,
            frame_index=frame_index,
        )

    def classify_bgr_batch(
        self,
        items: list[dict[str, Any]],
    ) -> list[V4ClassificationResult]:
        """Batch inference over [{'frame_bgr': np.ndarray, 'detections': ..., 'source_video_id': ..., 'frame_index': ...}]."""
        if not items:
            return []
        if not self._ensure_loaded() or self._transform is None:
            return [
                self.classify_bgr_frame(
                    it.get("frame_bgr"),
                    detections=it.get("detections"),
                    source_video_id=it.get("source_video_id"),
                    frame_index=it.get("frame_index"),
                )
                for it in items
            ]

        results: list[V4ClassificationResult | None] = [None] * len(items)
        batch_indices: list[int] = []
        batch_tensors: list[torch.Tensor] = []
        batch_rois: list[ExtractedROI] = []

        for idx, it in enumerate(items):
            frame = it.get("frame_bgr")
            dets = it.get("detections")
            vid = it.get("source_video_id")
            fidx = it.get("frame_index")
            use_ff = it.get("allow_full_frame_fallback", self.allow_full_frame_fallback)
            if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
                results[idx] = self.classify_bgr_frame(frame, source_video_id=vid, frame_index=fidx)
                continue
            roi = extract_road_roi(
                frame,
                detections=dets,
                padding_ratio=self.roi_padding_ratio,
                allow_road_band_roi=self.allow_road_band_roi,
                allow_full_frame_fallback=use_ff,
            )
            if not roi.valid or roi.crop_bgr is None:
                results[idx] = self.classify_bgr_frame(
                    frame, detections=dets, source_video_id=vid, frame_index=fidx, allow_full_frame_fallback=use_ff
                )
                continue
            rgb = cv2.cvtColor(roi.crop_bgr, cv2.COLOR_BGR2RGB)
            batch_indices.append(idx)
            batch_tensors.append(self._transform(Image.fromarray(rgb)))
            batch_rois.append(roi)

        if batch_tensors:
            stacked = torch.stack(batch_tensors, dim=0)
            probs, total_ms = self._infer_tensor_batch(stacked)
            per_item_ms = total_ms / max(1, len(batch_indices))
            for k, orig_idx in enumerate(batch_indices):
                it = items[orig_idx]
                roi = batch_rois[k]
                det_cls = it.get("detector_class") or (roi.yolo_detection.get("class_name") if roi.yolo_detection else None)
                results[orig_idx] = self._build_result_from_probs(
                    probs[k],
                    dt_ms=per_item_ms,
                    roi=roi,
                    detector_class=det_cls,
                    source_video_id=it.get("source_video_id"),
                    frame_index=it.get("frame_index"),
                )

        return [r for r in results if r is not None]
