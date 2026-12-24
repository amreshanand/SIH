"""Regression tests for FPS-aware TemporalValidator and IoS ContainmentSuppressor."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from edge.config.settings import settings
from edge.inference.result import InferenceResult
from edge.tracking.bytetrack_engine import ByteTrackEngine
from edge.validation import (
    ContainmentSuppressor,
    TemporalValidator,
    compute_iou_ios,
)


def _det(
    cls: str,
    bbox: tuple[int, int, int, int],
    conf: float = 0.70,
    track_id: int | None = 1,
) -> InferenceResult:
    return InferenceResult(
        class_name=cls,
        confidence=conf,
        bbox=bbox,
        track_id=track_id,
        source_model="road_damage",
    )


# ---------------------------------------------------------------------------
# 1. FPS-aware TemporalValidator across 12 / 25 / 29.97 FPS
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("fps,expected_frames", [(12.0, 6), (25.0, 11), (29.97, 13)])
def test_time_aware_confirms_at_consistent_physical_elapsed_time(fps: float, expected_frames: int):
    tv = TemporalValidator(
        min_consecutive_frames=5,
        min_track_age_frames=15,  # Ignored in time_aware mode
        window_seconds=3.0,
        mode="time_aware",
        min_track_age_seconds=0.40,
    )
    dt = 1.0 / fps
    t0 = 100.0
    confirmed_at = None
    for i in range(25):
        dets = [_det("pothole", (100, 300, 220, 380), conf=0.65, track_id=1)]
        out = tv.update_frame(dets, {1: 0.95}, timestamp=t0 + i * dt)
        if out:
            confirmed_at = i + 1
            assert out[0].mode == "time_aware"
            assert out[0].track_age_seconds >= 0.40
            break
    assert confirmed_at == expected_frames


def test_short_lived_12fps_pothole_rejected_by_legacy_but_retained_by_time_aware():
    # Visible for 7 frames at 12 FPS = 0.50 s elapsed
    legacy = TemporalValidator(min_consecutive_frames=5, min_track_age_frames=15, window_seconds=3.0)
    time_aware = TemporalValidator(
        min_consecutive_frames=5,
        min_track_age_frames=15,
        window_seconds=3.0,
        mode="time_aware",
        min_track_age_seconds=0.40,
    )
    t0 = 50.0
    leg_conf, ta_conf = [], []
    ta_confirmed_at_frame = None
    for i in range(7):
        ts = t0 + i * (1.0 / 12.0)
        d = [_det("pothole", (200, 400, 350, 480), conf=0.55, track_id=7)]
        leg_conf.extend(legacy.update_frame(d, {7: 1.0}, timestamp=ts))
        out_ta = time_aware.update_frame(d, {7: 1.0}, timestamp=ts)
        if out_ta:
            ta_confirmed_at_frame = i + 1
            assert out_ta[0].consecutive_frames == 6
            assert out_ta[0].track_age_seconds >= 0.40
        ta_conf.extend(out_ta)

    assert len(leg_conf) == 0
    assert len(ta_conf) == 1
    assert ta_confirmed_at_frame == 6  # confirmed on frame 6 (0.417 s >= 0.40 s)


def test_persistent_detection_confirms_once_only():
    tv = TemporalValidator(
        min_consecutive_frames=5,
        window_seconds=3.0,
        mode="time_aware",
        min_track_age_seconds=0.40,
    )
    confirmed = []
    for i in range(40):
        d = [_det("pothole", (100, 300, 220, 380), conf=0.72, track_id=3)]
        confirmed.extend(tv.update_frame(d, {3: 1.0}, timestamp=10.0 + i * 0.04))
    assert len(confirmed) == 1


def test_single_frame_false_positive_rejected_in_both_modes():
    for mode in ("legacy_frames", "time_aware"):
        tv = TemporalValidator(min_consecutive_frames=5, min_track_age_frames=15, mode=mode, min_track_age_seconds=0.40)
        assert tv.update_frame([_det("pothole", (10, 10, 50, 50), conf=0.90, track_id=1)], {}, timestamp=10.0) == []
        for i in range(1, 20):
            assert tv.update_frame([], {}, timestamp=10.0 + i * 0.05) == []


def test_irregular_frame_intervals_reset_streak_on_large_gap():
    tv = TemporalValidator(
        min_consecutive_frames=4,
        window_seconds=3.0,
        mode="time_aware",
        min_track_age_seconds=0.35,
        max_frame_gap_seconds=0.30,
    )
    # 3 fast hits, then a 0.6s stall -> consecutive streak resets to 1
    timestamps = [0.0, 0.1, 0.2, 0.8, 0.9, 1.0]
    confirmed = []
    for ts in timestamps:
        confirmed.extend(tv.update_frame([_det("pothole", (10, 10, 90, 90), track_id=2)], {}, timestamp=ts))
    assert confirmed == []
    cand = tv.get_candidate(2)
    assert cand is not None
    assert cand.consecutive_frames == 3  # 0.8, 0.9, 1.0

    # One more hit at 1.1 confirms (4 consecutive, age 1.1s >= 0.35s)
    confirmed = tv.update_frame([_det("pothole", (10, 10, 90, 90), track_id=2)], {}, timestamp=1.1)
    assert len(confirmed) == 1


def test_track_disappearance_and_reappearance_records_gap_and_resets_streak():
    tv = TemporalValidator(
        min_consecutive_frames=4,
        window_seconds=3.0,
        mode="time_aware",
        min_track_age_seconds=0.30,
    )
    # 3 frames present -> 1 frame missing -> 3 frames present
    seq = [True, True, True, False, True, True, True]
    confirmed = []
    for i, present in enumerate(seq):
        dets = [_det("pothole", (10, 10, 90, 90), track_id=5)] if present else []
        confirmed.extend(tv.update_frame(dets, {}, timestamp=1.0 + i * 0.1))
    assert confirmed == []
    cand = tv.get_candidate(5)
    assert cand is not None
    assert cand.disappearance_gaps == 1
    assert cand.consecutive_frames == 3  # reset across missed frame in time_aware mode


def test_timestamp_discontinuities_and_zero_timestamp_handled_safely():
    tv = TemporalValidator(
        min_consecutive_frames=3,
        window_seconds=3.0,
        mode="time_aware",
        min_track_age_seconds=0.20,
    )
    # Falsy timestamp=0.0 must NOT fall back to wall-clock time.time()
    assert tv.update_frame([_det("pothole", (10, 10, 90, 90), track_id=1)], {}, timestamp=0.0) == []
    assert tv.get_candidate(1).first_seen == 0.0
    tv.update_frame([_det("pothole", (10, 10, 90, 90), track_id=1)], {}, timestamp=0.1)

    # Backwards clock jump must reset safely instead of incrementing streak
    assert tv.update_frame([_det("pothole", (10, 10, 90, 90), track_id=1)], {}, timestamp=0.05) == []
    assert tv.last_discontinuity_detected is True
    assert tv.get_candidate(1).consecutive_frames == 1

    # Huge forward jump (> max_timestamp_jump_seconds) clears stale state safely
    assert tv.update_frame([_det("pothole", (10, 10, 90, 90), track_id=1)], {}, timestamp=500.0) == []
    assert tv.last_discontinuity_detected is True
    assert tv.get_candidate(1).frame_count == 1

    # NaN / Inf timestamps ignored cleanly without throwing
    assert tv.update_frame([_det("pothole", (10, 10, 90, 90), track_id=1)], {}, timestamp=math.nan) == []
    assert tv.last_discontinuity_detected is True


def test_empty_and_invalid_detections_do_not_crash_validator():
    tv = TemporalValidator(mode="time_aware")
    bad_nan = _det("pothole", (10, 10, 50, 50), conf=float("nan"), track_id=1)
    no_track = _det("pothole", (10, 10, 50, 50), conf=0.8, track_id=None)
    assert tv.update_frame([], {}, timestamp=1.0) == []
    assert tv.update_frame([bad_nan, no_track], {}, timestamp=1.1) == []
    assert tv.get_candidate(1) is None


# ---------------------------------------------------------------------------
# 2. Validation config guard & backward-compatible defaults
# ---------------------------------------------------------------------------


def test_settings_defaults_preserve_legacy_production_behavior():
    assert settings.temporal_validator_mode == "legacy_frames"
    assert settings.temporal_min_consecutive_frames == 5
    assert settings.temporal_min_track_age_frames == 15
    assert settings.nested_suppression_enabled is False


def test_invalid_validator_args_raise_value_error():
    with pytest.raises(ValueError):
        TemporalValidator(mode="unknown")
    with pytest.raises(ValueError):
        TemporalValidator(min_consecutive_frames=0)
    with pytest.raises(ValueError):
        TemporalValidator(min_track_age_seconds=-0.1)


# ---------------------------------------------------------------------------
# 3. IoS ContainmentSuppressor tests
# ---------------------------------------------------------------------------


def test_nested_same_class_box_suppressed_deterministically():
    sup = ContainmentSuppressor(ios_threshold=0.70, iou_dup_threshold=0.65)
    # Mirrors real rad_pothole_dashcam f=6: large D40 0.52 containing smaller D40 0.26 (IoU < 0.50)
    outer = _det("pothole", (1080, 820, 1460, 1080), conf=0.52, track_id=1)
    inner = _det("pothole", (1210, 835, 1450, 1030), conf=0.26, track_id=2)
    iou, ios = compute_iou_ios(outer.bbox, inner.bbox)
    assert iou < 0.50
    assert ios >= 0.90

    kept, stats = sup.suppress_with_stats([inner, outer])  # reversed input order
    assert len(kept) == 1
    assert kept[0].confidence == 0.52
    assert stats.nested_ios_suppressed == 1
    assert stats.duplicate_iou_suppressed == 0


def test_same_class_iou_duplicate_suppressed_keeping_highest_confidence():
    sup = ContainmentSuppressor(ios_threshold=0.85, iou_dup_threshold=0.65)
    a = _det("pothole", (100, 100, 200, 200), conf=0.61)
    b = _det("pothole", (108, 104, 208, 204), conf=0.78)
    kept, stats = sup.suppress_with_stats([a, b])
    assert len(kept) == 1
    assert kept[0].confidence == 0.78
    assert stats.duplicate_iou_suppressed == 1


def test_different_classes_overlapping_are_both_preserved():
    sup = ContainmentSuppressor(ios_threshold=0.70, iou_dup_threshold=0.65, same_class_only=True)
    pothole = _det("pothole", (100, 100, 300, 300), conf=0.80)
    crack = _det("alligator_crack", (120, 120, 280, 280), conf=0.45)
    kept, stats = sup.suppress_with_stats([pothole, crack])
    assert len(kept) == 2
    assert stats.total_suppressed == 0


def test_adjacent_independent_same_class_defects_both_preserved():
    sup = ContainmentSuppressor(ios_threshold=0.70, iou_dup_threshold=0.65)
    left = _det("pothole", (100, 300, 220, 400), conf=0.70)
    # Slight corner touch (IoU/IoS << 0.70)
    right = _det("pothole", (205, 300, 325, 400), conf=0.68)
    kept, stats = sup.suppress_with_stats([left, right])
    assert len(kept) == 2
    assert stats.total_suppressed == 0


def test_containment_drops_invalid_and_handles_empty():
    sup = ContainmentSuppressor()
    kept_empty, stats_empty = sup.suppress_with_stats([])
    assert kept_empty == []
    assert stats_empty.input_count == 0

    valid = _det("pothole", (10, 10, 100, 100), conf=0.5)
    inverted = _det("pothole", (100, 10, 50, 100), conf=0.9)
    zero_area = _det("pothole", (10, 10, 10, 50), conf=0.9)
    nan_conf = _det("pothole", (10, 10, 100, 100), conf=float("nan"))
    kept, stats = sup.suppress_with_stats([valid, inverted, zero_area, nan_conf])
    assert len(kept) == 1
    assert kept[0].confidence == 0.5
    assert stats.invalid_dropped == 3


def test_suppressor_plus_tracker_plus_time_aware_validator_pipeline():
    sup = ContainmentSuppressor(ios_threshold=0.70, iou_dup_threshold=0.65)
    tracker = ByteTrackEngine(iou_threshold=0.3, max_lost_frames=10)
    tracker._bytetrack_failed = True
    tv = TemporalValidator(min_consecutive_frames=5, mode="time_aware", min_track_age_seconds=0.40)

    confirmed = []
    for i in range(8):
        outer = _det("pothole", (200, 300, 420, 450), conf=0.55, track_id=None)
        inner = _det("pothole", (250, 320, 410, 430), conf=0.28, track_id=None)
        clean = sup.suppress([outer, inner])
        assert len(clean) == 1
        tracked = tracker.process(clean)
        confirmed.extend(tv.update_frame(tracked, {}, timestamp=10.0 + i * (1.0 / 12.0)))

    assert len(confirmed) == 1
    assert confirmed[0].track_id == 1
    assert len(tracker.active_tracks) == 1
