"""Runs fade plans: timing, RF throttling, ownership and manual-override release.

No Home Assistant imports: the integration injects `send`, `clock` and
`sleep`, which keeps this testable with a fake clock.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable, Coroutine, Iterable
from dataclasses import dataclass, field
import itertools
import logging
from typing import Any

from .planner import Step

_LOGGER = logging.getLogger(__name__)
_ids = itertools.count(1)

SendFn = Callable[[Step, float, Any], Awaitable[None]]


@dataclass(eq=False)
class FadeJob:
    label: str
    duration: float
    steps: list[Step]
    start_levels: dict[str, int]
    context: Any = None
    job_id: int = field(default_factory=lambda: next(_ids))
    entities: set[str] = field(default_factory=set)  # entities this job still owns
    expected: dict[str, deque[int]] = field(default_factory=dict)
    started_at: float | None = None
    task: asyncio.Task | None = None

    def __post_init__(self) -> None:
        self.steps = sorted(self.steps, key=lambda s: (s.at, s.entity_id))
        self.entities = {s.entity_id for s in self.steps}
        for eid in self.entities:
            self.expected[eid] = deque([self.start_levels.get(eid, 0)], maxlen=3)

    def note_sent(self, entity_id: str, brightness: int) -> None:
        self.expected[entity_id].append(brightness)

    def summary(self, now: float | None = None) -> dict[str, Any]:
        elapsed = None if self.started_at is None or now is None else round(now - self.started_at, 1)
        return {
            "job_id": self.job_id,
            "label": self.label,
            "duration": self.duration,
            "elapsed": elapsed,
            "entities": sorted(self.entities),
        }


class FadeManager:
    def __init__(
        self,
        send: SendFn,
        *,
        clock: Callable[[], float],
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        spacing: float = 0.2,
        tolerance: int = 3,
        on_release: Callable[[FadeJob, str, str], None] | None = None,
        on_finish: Callable[[FadeJob], None] | None = None,
        on_job_end: Callable[[FadeJob], None] | None = None,
    ) -> None:
        self._send = send
        self._clock = clock
        self._sleep = sleep
        self._spacing = spacing
        self._tolerance = tolerance
        self._on_release = on_release
        self._on_finish = on_finish
        self._on_job_end = on_job_end
        self._owner: dict[str, FadeJob] = {}
        self._jobs: set[FadeJob] = set()
        self._send_lock = asyncio.Lock()
        self._last_send = float("-inf")

    # -- public ----------------------------------------------------------

    @property
    def jobs(self) -> list[FadeJob]:
        return list(self._jobs)

    def owner(self, entity_id: str) -> FadeJob | None:
        return self._owner.get(entity_id)

    def start(self, job: FadeJob, create_task: Callable[[Coroutine], asyncio.Task]) -> FadeJob:
        """Take ownership of the job's entities (superseding older fades) and run it."""
        for eid in job.entities:
            old = self._owner.get(eid)
            if old is not None and old is not job:
                self._drop(old, eid, "superseded")
            self._owner[eid] = job
        self._jobs.add(job)
        job.task = create_task(self._run(job))
        return job

    def handle_state(
        self,
        entity_id: str,
        brightness: int | None,
        context_id: str | None,
        parent_id: str | None = None,
    ) -> None:
        """Feed every state change of a managed entity here.

        Our own optimistic writes carry the job's context and are ignored.
        Lutron's ~OUTPUT echo arrives with a fresh context but reports the
        level we just sent, so it matches `expected`. Anything else (keypad
        press, app, another automation) means someone took over the light.
        """
        job = self._owner.get(entity_id)
        if job is None or brightness is None:
            return
        ctx_id = getattr(job.context, "id", None)
        if ctx_id is not None and ctx_id in (context_id, parent_id):
            return
        if any(abs(brightness - e) <= self._tolerance for e in job.expected[entity_id]):
            return
        _LOGGER.info(
            "%s changed outside the fade (now %s, expected %s); releasing it",
            entity_id, brightness, list(job.expected[entity_id]),
        )
        self.release(entity_id, "override")

    def release(self, entity_id: str, reason: str) -> None:
        job = self._owner.get(entity_id)
        if job is not None:
            self._drop(job, entity_id, reason)

    def stop(self, entity_ids: Iterable[str] | None = None) -> list[str]:
        targets = list(self._owner) if entity_ids is None else [e for e in entity_ids if e in self._owner]
        for eid in targets:
            self.release(eid, "stopped")
        return targets

    def stop_all(self) -> None:
        self.stop()
        for job in list(self._jobs):
            if job.task and not job.task.done():
                job.task.cancel()

    # -- internals -------------------------------------------------------

    def _drop(self, job: FadeJob, entity_id: str, reason: str) -> None:
        if self._owner.get(entity_id) is job:
            del self._owner[entity_id]
        job.entities.discard(entity_id)
        if self._on_release:
            self._on_release(job, entity_id, reason)
        if not job.entities and job.task and not job.task.done() and job.task is not asyncio.current_task():
            job.task.cancel()

    async def _throttle(self) -> None:
        async with self._send_lock:
            wait = self._last_send + self._spacing - self._clock()
            if wait > 0:
                await self._sleep(wait)
            self._last_send = self._clock()

    async def _run(self, job: FadeJob) -> None:
        job.started_at = self._clock()
        finished = False
        try:
            for step in job.steps:
                if self._owner.get(step.entity_id) is not job:
                    continue
                delay = job.started_at + step.at - self._clock()
                if delay > 0:
                    await self._sleep(delay)
                if self._owner.get(step.entity_id) is not job:
                    continue
                await self._throttle()
                if self._owner.get(step.entity_id) is not job:
                    continue
                if step.transition > 0:
                    # Arrive on schedule even if this command was delayed.
                    transition = float(max(1, round(job.started_at + step.end - self._clock())))
                else:
                    transition = 0.0
                job.note_sent(step.entity_id, step.brightness)
                try:
                    await self._send(step, transition, job.context)
                except Exception:  # noqa: BLE001 - keep the other lights going
                    _LOGGER.exception("Sending %s failed; releasing it", step)
                    self._drop(job, step.entity_id, "error")
            finished = True
        finally:
            for eid in list(job.entities):
                if self._owner.get(eid) is job:
                    del self._owner[eid]
            self._jobs.discard(job)
            if finished and job.entities and self._on_finish:
                self._on_finish(job)
            if self._on_job_end:
                self._on_job_end(job)
