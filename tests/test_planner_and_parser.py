"""Pure tests: XML parsing and step math."""

import pytest

from custom_components.lutron_scene_fade.dbxml import lutron_time_to_seconds, parse_dbxml
from custom_components.lutron_scene_fade.planner import pct_to_brightness, plan_dimmed, plan_switched

from .fixture_dbxml import FIXTURE, GUID


def test_parser_reads_real_shapes():
    db = parse_dbxml(FIXTURE.encode())
    assert db.guid == GUID
    assert {o.integration_id: o.uuid for o in db.outputs.values()} == {53: "1903", 58: "1904", 84: "1905"}
    assert not db.outputs[84].dimmable

    assert [s.key for s in db.scenes] == ["1:100", "101:1", "110:2", "110:2:release"]
    bright = db.scene_by_button_uuid("7679")
    assert bright.label == "Store / KP_STORE_PHANTOM / Bright"
    assert bright.levels() == {53: 60.0, 58: 50.0, 84: 100.0}
    full = db.scene(1, 100)
    assert full.levels() == {} and full.levels(include_trim=True) == {84: 100.0}
    assert full.area == "Home"
    assert lutron_time_to_seconds("00:00:02.00") == 2.0


def _check_contiguous(steps, start, target, duration):
    """Each glide starts where the previous one ended; the last lands on target at `duration`."""
    assert steps, "expected steps"
    assert steps[-1].brightness == target
    assert steps[-1].end == pytest.approx(duration)
    prev_end = 0.0
    for s in steps:
        assert s.at >= prev_end - 1e-9
        prev_end = s.end


def test_full_range_30_min():
    steps = plan_dimmed("light.a", 0, 255, 1800)  # 100% over 30 min, 1% steps -> 18 s
    _check_contiguous(steps, 0, 255, 1800)
    assert len(steps) == 100
    assert all(s.transition == pytest.approx(18.0) for s in steps)
    levels = [s.brightness for s in steps]
    assert levels == sorted(levels)  # monotonic
    assert max(b - a for a, b in zip([0, *levels], levels, strict=False)) <= 3  # <= ~1.2% per glide


def test_small_change_uses_max_interval():
    start, target = pct_to_brightness(60), pct_to_brightness(50)
    steps = plan_dimmed("light.a", start, target, 1800)
    _check_contiguous(steps, start, target, 1800)
    assert all(s.transition == pytest.approx(120.0) for s in steps)
    assert len(steps) <= 15


def test_tiny_change_sends_once():
    steps = plan_dimmed("light.a", 100, 101, 1800)
    assert len(steps) == 1 and steps[0].brightness == 101 and steps[0].transition == pytest.approx(120.0)


def test_short_fade_is_one_glide():
    steps = plan_dimmed("light.a", 0, 255, 10)
    assert len(steps) == 1 and steps[0].transition == pytest.approx(10.0)


def test_min_interval_respected():
    steps = plan_dimmed("light.a", 0, 255, 600, min_step=0.5, min_interval=20)
    assert all(s.transition >= 20 - 1e-9 for s in steps)
    _check_contiguous(steps, 0, 255, 600)


def test_ease_in_out_is_monotonic_and_gentle_at_ends():
    steps = plan_dimmed("light.a", 0, 255, 1800, curve="ease_in_out")
    # The curve flattens near the end, so the last quantized change can land a bit early.
    assert steps[-1].brightness == 255 and steps[-1].end <= 1800
    levels = [s.brightness for s in steps]
    assert levels == sorted(levels)
    assert steps[0].at > 0  # first segment(s) round to 0 change, so it holds briefly


def test_fade_down_to_off():
    steps = plan_dimmed("light.a", 200, 0, 900)
    _check_contiguous(steps, 200, 0, 900)
    assert steps[-1].brightness == 0


def test_switched_loads():
    assert plan_switched("switch.s", "switch", False, True, 900)[0].at == 0
    assert plan_switched("switch.s", "switch", True, False, 900)[0].at == 900
    assert plan_switched("switch.s", "switch", True, True, 900) == []
