"""Step math for long scene fades.

Each output gets its own list of steps. A step is sent at `at` seconds into
the fade and asks the dimmer to glide to `brightness` over `transition`
seconds, arriving exactly when the next step is due. The result is a
continuous piecewise-linear ramp: the dimmer is always moving, there are no
visible jumps, and no single command relies on Lutron's long-fade support
(every glide is capped at `max_interval`).

How the interval is chosen, per output:
  - ideal interval = time it takes the ramp to move `min_step` percent
  - clamped to [min_interval, max_interval]
  - waypoints are quantized to Home Assistant's 0-255 brightness grid and a
    segment that would not change the quantized level is skipped (the light
    simply holds), so slow, small changes don't spam the RF link.

Everything here is pure and has no Home Assistant imports.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import math

CURVES: dict[str, Callable[[float], float]] = {
    "linear": lambda x: x,
    "ease_in_out": lambda x: x * x * (3 - 2 * x),  # smoothstep
}


@dataclass(frozen=True)
class Step:
    at: float  # seconds after fade start to send
    entity_id: str
    domain: str  # "light" or "switch"
    brightness: int  # 0-255 (switched loads: 0 or 255)
    transition: float  # seconds; 0 for switched loads

    @property
    def end(self) -> float:
        return self.at + self.transition


def pct_to_brightness(pct: float) -> int:
    return max(0, min(255, round(pct * 255 / 100)))


def brightness_to_pct(brightness: int) -> float:
    return brightness * 100 / 255


def plan_dimmed(
    entity_id: str,
    start: int,
    target: int,
    duration: float,
    *,
    curve: str = "linear",
    min_step: float = 1.0,
    min_interval: float = 15.0,
    max_interval: float = 120.0,
) -> list[Step]:
    """Steps that ramp one dimmer from `start` to `target` (0-255) over `duration` s."""
    if start == target:
        return []
    if duration <= 0:
        return [Step(0.0, entity_id, "light", target, 0.0)]

    shape = CURVES[curve]
    delta_pct = abs(target - start) * 100 / 255
    interval = duration * min_step / delta_pct
    interval = min(max(interval, min_interval), max_interval)

    segments = max(1, math.ceil(duration / interval - 1e-9))
    # Never let a segment drop below min_interval (short fades -> one glide).
    segments = min(segments, max(1, math.floor(duration / min_interval + 1e-9)))

    times = [duration * j / segments for j in range(segments + 1)]
    levels = [start]
    for t in times[1:-1]:
        levels.append(round(start + (target - start) * shape(t / duration)))
    levels.append(target)

    steps: list[Step] = []
    for j in range(1, segments + 1):
        if levels[j] != levels[j - 1]:
            steps.append(
                Step(times[j - 1], entity_id, "light", levels[j], times[j] - times[j - 1])
            )
    return steps


def plan_switched(entity_id: str, domain: str, is_on: bool, target_on: bool, duration: float) -> list[Step]:
    """Non-dim loads can't fade: switch on at the start, off at the end."""
    if is_on == target_on:
        return []
    if target_on:
        return [Step(0.0, entity_id, domain, 255, 0.0)]
    return [Step(max(0.0, duration), entity_id, domain, 0, 0.0)]
