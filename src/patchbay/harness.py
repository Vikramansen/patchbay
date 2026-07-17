"""Provider-neutral execution wrapper for context plans."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from .cache import ExactCache
from .planner import ContextChunk, ContextPlan, PatchbayPlanner

Completion = Callable[[str, tuple[ContextChunk, ...]], str]


@dataclass(frozen=True)
class RunReceipt:
    """The result and decision record from one bounded coding-agent call."""

    result: str | None
    plan: ContextPlan
    model_called: bool


class PatchbayHarness:
    """Run a completion only after Patchbay has bounded its context surface."""

    def __init__(self, planner: PatchbayPlanner, cache: ExactCache | None = None) -> None:
        self.planner = planner
        self.cache = cache or ExactCache()

    def run(self, task: str, chunks: Iterable[ContextChunk], complete: Completion) -> RunReceipt:
        available = tuple(chunks)
        key = self.planner.cache_key(task, available)
        cached = self.cache.get(key)
        plan = self.planner.plan(task, available, cache_hit=cached is not None)
        if cached is not None:
            return RunReceipt(cached, plan, model_called=False)
        if plan.strategy == "escalate":
            return RunReceipt(None, plan, model_called=False)

        result = complete(task, plan.selected)
        self.cache.put(key, result)
        return RunReceipt(result, plan, model_called=True)
