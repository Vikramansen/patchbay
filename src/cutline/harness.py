"""Execution wrapper that makes context decisions observable."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from .cache import ExactCache, ResponseCache
from .planner import ContextChunk, ContextPlan, CutlinePlanner
from .telemetry import TelemetrySink

Completion = Callable[[str, tuple[ContextChunk, ...]], str]


@dataclass(frozen=True)
class RunReceipt:
    result: str | None
    plan: ContextPlan
    model_called: bool
    cache_hit: bool


class CutlineHarness:
    """Call a provider only after a bounded plan has earned the right to run."""

    def __init__(
        self,
        planner: CutlinePlanner,
        cache: ResponseCache | None = None,
        telemetry: TelemetrySink | None = None,
    ) -> None:
        self.planner = planner
        self.cache = cache or ExactCache()
        self.telemetry = telemetry

    def run(self, task: str, chunks: Iterable[ContextChunk], complete: Completion) -> RunReceipt:
        available = tuple(chunks)
        key = self.planner.cache_key(task, available)
        cached = self.cache.get(key)
        plan = self.planner.plan(task, available, cache_hit=cached is not None)
        if cached is not None:
            receipt = RunReceipt(cached, plan, model_called=False, cache_hit=True)
        elif plan.strategy == "escalate":
            receipt = RunReceipt(None, plan, model_called=False, cache_hit=False)
        else:
            result = complete(task, plan.selected)
            self.cache.put(key, result)
            receipt = RunReceipt(result, plan, model_called=True, cache_hit=False)
        if self.telemetry:
            self.telemetry.record(receipt)
        return receipt
