"""Fade engine with a fake clock: timing, throttling, override and supersede."""

import asyncio
from types import SimpleNamespace

from custom_components.lutron_scene_fade.fader import FadeJob, FadeManager
from custom_components.lutron_scene_fade.planner import plan_dimmed


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    async def sleep(self, seconds):
        self.t += seconds
        await asyncio.sleep(0)


def make_manager(clock, sent, released, finished):
    async def send(step, transition, context):
        sent.append((round(clock.t, 2), step.entity_id, step.brightness, transition))

    return FadeManager(
        send,
        clock=clock,
        sleep=clock.sleep,
        spacing=0.2,
        on_release=lambda job, eid, reason: released.append((eid, reason)),
        on_finish=lambda job: finished.append(job.label),
    )


async def test_runs_schedule_with_throttle():
    clock, sent, released, finished = FakeClock(), [], [], []
    mgr = make_manager(clock, sent, released, finished)
    steps = plan_dimmed("light.a", 0, 255, 60, min_interval=15) + plan_dimmed("light.b", 255, 0, 60, min_interval=15)
    job = FadeJob("scene", 60, steps, {"light.a": 0, "light.b": 255}, context=SimpleNamespace(id="ctx"))
    mgr.start(job, asyncio.ensure_future)
    await job.task

    assert finished == ["scene"]
    assert sent[-1][2] in (0, 255) and len(sent) == 8
    # b's first command waited 0.2 s behind a's, and its glide was shortened to land on time
    first_a, first_b = sent[0], sent[1]
    assert first_a[0] == 0 and first_b[0] == 0.2
    assert first_a[3] == 15 and first_b[3] == 15  # round(15 - 0.2) == 15
    assert mgr.owner("light.a") is None


async def test_override_releases_only_that_light():
    clock, sent, released, finished = FakeClock(), [], [], []
    mgr = make_manager(clock, sent, released, finished)
    steps = plan_dimmed("light.a", 0, 255, 120, min_interval=15) + plan_dimmed("light.b", 0, 255, 120, min_interval=15)
    job = FadeJob("scene", 120, steps, {"light.a": 0, "light.b": 0}, context=SimpleNamespace(id="ctx"))
    mgr.start(job, asyncio.ensure_future)
    for _ in range(5):
        await asyncio.sleep(0)

    last_a = job.expected["light.a"][-1]
    mgr.handle_state("light.a", last_a, "other")  # Lutron echo of our command: ignored
    mgr.handle_state("light.a", 200, "ctx")  # our own optimistic write: ignored
    assert mgr.owner("light.a") is job
    mgr.handle_state("light.a", 250, "keypad")  # somebody pressed a keypad
    assert released == [("light.a", "override")]
    released_at = clock.t

    await job.task
    assert not [s for s in sent if s[1] == "light.a" and s[0] > released_at]
    assert any(s[1] == "light.b" and s[0] > released_at for s in sent)
    assert finished == ["scene"]


async def test_new_fade_supersedes_old_for_shared_lights():
    clock, sent, released, finished = FakeClock(), [], [], []
    mgr = make_manager(clock, sent, released, finished)
    ctx = SimpleNamespace(id="c1")
    job1 = FadeJob("one", 600, plan_dimmed("light.a", 0, 255, 600), {"light.a": 0}, context=ctx)
    mgr.start(job1, asyncio.ensure_future)
    await asyncio.sleep(0)
    job2 = FadeJob("two", 60, plan_dimmed("light.a", 10, 0, 60), {"light.a": 10}, context=SimpleNamespace(id="c2"))
    mgr.start(job2, asyncio.ensure_future)
    assert ("light.a", "superseded") in released
    await asyncio.gather(job2.task, return_exceptions=True)
    await asyncio.gather(job1.task, return_exceptions=True)
    assert job1.task.cancelled()
    assert finished == ["two"]


async def test_stop_all():
    clock, sent, released, finished = FakeClock(), [], [], []
    mgr = make_manager(clock, sent, released, finished)
    job = FadeJob("s", 600, plan_dimmed("light.a", 0, 255, 600), {"light.a": 0}, context=SimpleNamespace(id="c"))
    mgr.start(job, asyncio.ensure_future)
    await asyncio.sleep(0)
    assert mgr.stop() == ["light.a"]
    await asyncio.gather(job.task, return_exceptions=True)
    assert job.task.cancelled() and finished == [] and mgr.jobs == []
