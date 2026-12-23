"""Lightweight camera vibration stabilization for bus-mounted feeds."""

from __future__ import annotations

import cv2
import numpy as np


class FrameStabilizer:
    """Translational phase-correlation frame stabilizer with EMA smoothing.

    Designed for low-overhead edge use on bumpy transit buses without GPU deps.
    """

    def __init__(
        self,
        *,
        enabled: bool = True,
        smoothing_alpha: float = 0.7,
        max_shift_px: float = 28.0,
    ) -> None:
        self.enabled = enabled
        self.smoothing_alpha = max(0.0, min(0.95, float(smoothing_alpha)))
        self.max_shift_px = max(1.0, float(max_shift_px))
        self._prev_gray: np.ndarray | None = None
        self._dx_acc = 0.0
        self._dy_acc = 0.0

    def reset(self) -> None:
        self._prev_gray = None
        self._dx_acc = 0.0
        self._dy_acc = 0.0

    def stabilize(self, frame: np.ndarray) -> tuple[np.ndarray, tuple[float, float]]:
        """Return (stabilized_frame, (shift_x, shift_y)) preserving input shape."""
        if not self.enabled or frame is None or frame.size == 0:
            return frame, (0.0, 0.0)

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
        if self._prev_gray is None or self._prev_gray.shape != gray.shape:
            self._prev_gray = gray
            return frame, (0.0, 0.0)

        (dx, dy), response = cv2.phaseCorrelate(self._prev_gray, gray)
        self._prev_gray = gray

        # Ignore unreliable high-noise shifts or large scene cuts
        if response < 0.05 or abs(dx) > self.max_shift_px or abs(dy) > self.max_shift_px:
            return frame, (0.0, 0.0)

        self._dx_acc = self.smoothing_alpha * self._dx_acc + (1.0 - self.smoothing_alpha) * (-dx)
        self._dy_acc = self.smoothing_alpha * self._dy_acc + (1.0 - self.smoothing_alpha) * (-dy)

        h, w = frame.shape[:2]
        m = np.float32([[1.0, 0.0, self._dx_acc], [0.0, 1.0, self._dy_acc]])
        stabilized = cv2.warpAffine(frame, m, (w, h), borderMode=cv2.BORDER_REPLICATE)
        return stabilized, (round(float(self._dx_acc), 2), round(float(self._dy_acc), 2))
