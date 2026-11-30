"""Thin, non-invasive adapter contract for Absolute Flight.

The AF maintainer must wire this adapter into the in-process worker at the
integration points described in docs/ABSOLUTE_FLIGHT_INTEGRATION.md. This file
never patches executable memory and never attaches to another process.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Callable, Optional, Sequence

from .core import TurbulenceConfig, TurbulenceEngine, TurbulenceFrame


@dataclass(frozen=True)
class AdapterConfig:
    # AF's air_terms pitch/yaw are angular-rate terms, not mailbox axis units.
    # These conversions are deliberately configurable and require in-game tuning.
    pitch_rate_scale: float = 0.08
    yaw_rate_scale: float = 0.05
    # MAILBOX_ORDER from AF is yaw, pitch, roll, throttle, strafe-lateral, strafe-vertical.
    mailbox_yaw_index: int = 0
    mailbox_pitch_index: int = 1
    mailbox_roll_index: int = 2
    planetary_stale_ms: int = 250


class AbsoluteFlightAdapter:
    """Consumes AF's already-published planetary telemetry and returns deltas.

    `storm_reader` is intentionally injectable: current AF source exposes fresh
    planetary altitude/density to this adapter, but this adapter does not invent
    a storm-state reader or duplicate AF's version-pinned memory access.
    Without a reader the model uses calm state 0 (baseline turbulence remains on).
    """
    def __init__(self, config: TurbulenceConfig | None = None,
                 adapter_config: AdapterConfig | None = None,
                 storm_reader: Optional[Callable[[object], int]] = None,
                 *, seed: int | None = None) -> None:
        self.engine = TurbulenceEngine(config, seed=seed)
        self.adapter_config = adapter_config or AdapterConfig()
        self.storm_reader = storm_reader
        self.last_frame = TurbulenceFrame()

    def sample_runtime(self, runtime: object, *, now_ms: int, now_seconds: float,
                       active: bool) -> TurbulenceFrame:
        consumer = getattr(runtime, "flight_consumer", None)
        latest = getattr(consumer, "latest", None) or {}
        planetary = latest.get("planetary") if latest.get("admitted") else None
        if not active or not isinstance(planetary, dict):
            self.last_frame = self.engine.update(now=now_seconds, altitude=None, active=False)
            return self.last_frame
        tick = planetary.get("tick")
        if isinstance(tick, bool) or not isinstance(tick, int):
            self.last_frame = self.engine.update(now=now_seconds, altitude=None, active=False)
            return self.last_frame
        age = now_ms - tick
        if not 0 <= age < self.adapter_config.planetary_stale_ms:
            self.last_frame = self.engine.update(now=now_seconds, altitude=None, active=False)
            return self.last_frame
        altitude = planetary.get("altitude")
        if isinstance(altitude, bool) or not isinstance(altitude, (int, float)) or not math.isfinite(altitude):
            self.last_frame = self.engine.update(now=now_seconds, altitude=None, active=False)
            return self.last_frame
        try:
            storm_state = self.storm_reader(runtime) if self.storm_reader else 0
        except Exception:
            # A weather-reader failure must not stop Absolute Flight. Fail closed
            # for the storm contribution while retaining the calm baseline.
            storm_state = 0
        if isinstance(storm_state, bool) or not isinstance(storm_state, int) or storm_state not in range(5):
            storm_state = 0
        self.last_frame = self.engine.update(now=now_seconds, altitude=float(altitude),
                                             storm_state=storm_state, active=True)
        return self.last_frame

    def apply_mailbox(self, values: Sequence[float], frame: TurbulenceFrame | None = None) -> tuple[float, ...]:
        """Add roll and fallback yaw/pitch deltas to AF's six-value mailbox tuple.

        In the current AF release, when AdditiveRotation owns pitch/yaw, those
        two axes are supplied through `apply_air_terms` instead; this mailbox
        method still supplies roll and supports the native/non-owned path.
        """
        frame = frame or self.last_frame
        if len(values) != 6:
            raise ValueError("Absolute Flight mailbox must contain six values")
        out = [float(v) for v in values]
        if not all(math.isfinite(v) for v in out):
            raise ValueError("mailbox values must be finite")
        c = self.adapter_config
        for index, delta in ((c.mailbox_yaw_index, frame.yaw),
                             (c.mailbox_pitch_index, frame.pitch),
                             (c.mailbox_roll_index, frame.roll)):
            out[index] = max(-1.0, min(1.0, out[index] + delta))
        return tuple(out)

    def apply_air_terms(self, base_terms: Sequence[float], frame: TurbulenceFrame | None = None) -> tuple[float, ...]:
        """Add pitch/yaw disturbances to AF additive_rotation.air_state output.

        AF's tuple is (nose_authority_scale, damping, pitch_rate, yaw_rate).
        The two rate scales are calibration knobs, not yet live-flight validated.
        """
        frame = frame or self.last_frame
        if len(base_terms) != 4:
            raise ValueError("Absolute Flight air terms must contain four values")
        out = [float(v) for v in base_terms]
        if not all(math.isfinite(v) for v in out):
            raise ValueError("air terms must be finite")
        c = self.adapter_config
        out[2] += frame.pitch * c.pitch_rate_scale
        out[3] += frame.yaw * c.yaw_rate_scale
        return tuple(out)

    def status(self) -> dict:
        f = self.last_frame
        return {
            "state": "active" if f.active else "waiting for fresh planetary telemetry",
            "altitude": f.altitude,
            "storm_state": f.storm_state,
            "storm_level": round(f.storm_level, 4),
            "planet_strength": round(f.planet_strength, 4),
            "total_strength": round(f.total_strength, 4),
            "axes": {"roll": round(f.roll, 5), "pitch": round(f.pitch, 5), "yaw": round(f.yaw, 5)},
        }
