"""Pure atmospheric turbulence model ported from TURBULENCE X v3.9.

This module deliberately has no process-memory, Windows, pymem or pyMHF code.
It computes bounded disturbance signals only; a host integration decides how
and when those signals are applied to flight controls.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Optional


STORM_LEVELS = {0: 0.0, 1: 0.18, 2: 0.62, 3: 1.0, 4: 0.22}
PLANETARY_MIN_ALTITUDE = -1000.0
PLANETARY_MAX_ALTITUDE = 20000.0
FULL_STRENGTH_ALTITUDE = 12000.0


@dataclass(frozen=True)
class TurbulenceConfig:
    roll_amplitude: float = 0.16
    pitch_amplitude: float = 0.08
    yaw_amplitude: float = 0.05
    storm_roll_gain: float = 1.55
    storm_pitch_gain: float = 1.65
    storm_yaw_gain: float = 1.80
    storm_multiplier_gain: float = 1.20
    storm_ramp_seconds: float = 22.0
    output_limit: float = 0.95

    def __post_init__(self) -> None:
        limits = {
            "roll_amplitude": (0.001, 0.25),
            "pitch_amplitude": (0.001, 0.15),
            "yaw_amplitude": (0.001, 0.10),
            "storm_ramp_seconds": (1.5, 45.0),
            "output_limit": (0.1, 0.95),
        }
        for name, (low, high) in limits.items():
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{name} must be a finite number")
            if not low <= value <= high:
                raise ValueError(f"{name} must be in {low}..{high}")


@dataclass(frozen=True)
class TurbulenceFrame:
    roll: float = 0.0
    pitch: float = 0.0
    yaw: float = 0.0
    altitude: Optional[float] = None
    storm_state: int = 0
    storm_level: float = 0.0
    planet_strength: float = 0.0
    total_strength: float = 0.0
    active: bool = False


class _SmoothSignal:
    """Original v3.9 interpolated random signal with slow anti-drift bias."""
    def __init__(self, rng: random.Random, now: float) -> None:
        self.rng = rng
        self.value = self.start = self.target = 0.0
        self.began = now
        self.duration = 0.08
        self.next = now + self.duration
        self.bias = 0.0
        self.last_update = now

    def sample(self, amplitude: float, now: float) -> float:
        if now >= self.next:
            self.start = self.value
            self.target = self.rng.uniform(-1.0, 1.0)
            self.began = now
            self.duration = self.rng.uniform(0.06, 0.14)
            self.next = now + self.duration
        t = min(1.0, max(0.0, (now - self.began) / self.duration))
        t = t * t * (3.0 - 2.0 * t)
        self.value = self.start + (self.target - self.start) * t
        dt = max(0.0, min(0.1, now - self.last_update))
        self.last_update = now
        alpha = 1.0 - math.exp(-dt / 1.4) if dt > 0.0 else 0.0
        self.bias += alpha * (self.value - self.bias)
        stabilized = max(-0.65, min(0.65, self.value - 0.85 * self.bias))
        return amplitude * stabilized


class _StormGust:
    """Original v3.9 fast, irregular storm-gust signal."""
    def __init__(self, rng: random.Random, now: float) -> None:
        self.rng = rng
        self.value = self.start = self.target = 0.0
        self.began = now
        self.duration = 0.04
        self.next = now + self.duration

    def sample(self, amplitude: float, now: float) -> float:
        if now >= self.next:
            self.start = self.value
            target = self.rng.uniform(-1.0, 1.0)
            if self.rng.random() < 0.18:
                target *= self.rng.uniform(1.20, 1.55)
            self.target = max(-1.0, min(1.0, target))
            self.began = now
            self.duration = self.rng.uniform(0.025, 0.065)
            self.next = now + self.duration
        t = min(1.0, max(0.0, (now - self.began) / self.duration))
        self.value = self.start + (self.target - self.start) * t
        return amplitude * self.value


def strength_from_altitude(altitude: float) -> float:
    """100% through 12,000u, smooth fade to zero at 20,000u."""
    if not math.isfinite(altitude):
        return 0.0
    if altitude <= FULL_STRENGTH_ALTITUDE:
        return 1.0
    if altitude >= PLANETARY_MAX_ALTITUDE:
        return 0.0
    t = (altitude - FULL_STRENGTH_ALTITUDE) / (PLANETARY_MAX_ALTITUDE - FULL_STRENGTH_ALTITUDE)
    t = t * t * (3.0 - 2.0 * t)
    return 1.0 - t


class TurbulenceEngine:
    """Stateful 60 Hz turbulence generator. No game/process access is performed."""
    def __init__(self, config: TurbulenceConfig | None = None, *, seed: int | None = None) -> None:
        self.config = config or TurbulenceConfig()
        self.rng = random.Random(seed)
        self.last_now: float | None = None
        self.storm_state = 0
        self.storm_level = 0.0
        self.storm_start = 0.0
        self.storm_target = 0.0
        self.storm_began = 0.0
        self.storm_duration = self.config.storm_ramp_seconds
        self.signals: dict[str, _SmoothSignal] = {}
        self.gusts: dict[str, _StormGust] = {}
        self.last_frame = TurbulenceFrame()

    def reset(self) -> None:
        self.last_now = None
        self.storm_level = 0.0
        self.signals.clear()
        self.gusts.clear()
        self.last_frame = TurbulenceFrame()

    def _ensure_signals(self, now: float) -> None:
        if not self.signals:
            self.signals = {axis: _SmoothSignal(self.rng, now) for axis in ("roll", "pitch", "yaw")}
            self.gusts = {axis: _StormGust(self.rng, now) for axis in ("roll", "pitch", "yaw")}

    def _update_storm(self, state: int, now: float) -> None:
        if state not in STORM_LEVELS:
            raise ValueError("storm_state must be an integer from 0 to 4")
        if state != self.storm_state:
            self.storm_start = self.storm_level
            self.storm_target = STORM_LEVELS[state]
            self.storm_began = now
            self.storm_duration = (
                min(60.0, max(3.0, self.config.storm_ramp_seconds * 1.25))
                if state in (0, 4) else self.config.storm_ramp_seconds
            )
            self.storm_state = state
        duration = max(0.75, self.storm_duration)
        t = min(1.0, max(0.0, (now - self.storm_began) / duration))
        t = t * t * (3.0 - 2.0 * t)
        self.storm_level = self.storm_start + (self.storm_target - self.storm_start) * t

    def update(self, *, now: float, altitude: float | None, storm_state: int = 0,
               active: bool = True) -> TurbulenceFrame:
        if not math.isfinite(now):
            raise ValueError("now must be finite")
        if self.last_now is not None and now < self.last_now:
            # A monotonic-clock reset must not leave a stale signal or transition.
            self.reset()
        self.last_now = now
        if not active or altitude is None or not math.isfinite(altitude):
            self.last_frame = TurbulenceFrame(storm_state=storm_state if storm_state in STORM_LEVELS else 0)
            return self.last_frame
        if not PLANETARY_MIN_ALTITUDE <= altitude < PLANETARY_MAX_ALTITUDE:
            self.last_frame = TurbulenceFrame(altitude=altitude,
                                               storm_state=storm_state if storm_state in STORM_LEVELS else 0)
            return self.last_frame
        self._ensure_signals(now)
        self._update_storm(storm_state, now)
        planet_strength = strength_from_altitude(altitude)
        storm_multiplier = 1.0 + self.config.storm_multiplier_gain * self.storm_level
        total_strength = storm_multiplier * planet_strength
        c = self.config
        values = {}
        for axis, base_amp, gust_gain in (
            ("roll", c.roll_amplitude, c.storm_roll_gain),
            ("pitch", c.pitch_amplitude, c.storm_pitch_gain),
            ("yaw", c.yaw_amplitude, c.storm_yaw_gain),
        ):
            base = self.signals[axis].sample(base_amp * total_strength, now)
            gust = self.gusts[axis].sample(base_amp * gust_gain * self.storm_level, now)
            values[axis] = max(-c.output_limit, min(c.output_limit, base + gust))
        self.last_frame = TurbulenceFrame(
            roll=values["roll"], pitch=values["pitch"], yaw=values["yaw"],
            altitude=altitude, storm_state=storm_state, storm_level=self.storm_level,
            planet_strength=planet_strength, total_strength=total_strength, active=True,
        )
        return self.last_frame
