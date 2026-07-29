"""Privacy-preserving local telemetry for cost and routing evaluation."""

from __future__ import annotations

import json
from pathlib import Path
from time import time
from typing import Protocol, TYPE_CHECKING

if TYPE_CHECKING:
    from .harness import RunReceipt


class TelemetrySink(Protocol):
    def record(self, receipt: "RunReceipt") -> None: ...


class JsonlTelemetry:
    """Append only aggregate routing events; prompts, source text, and outputs stay out."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, receipt: "RunReceipt") -> None:
        plan = receipt.plan
        event = {
            "timestamp": time(),
            "fingerprint": plan.cache_key,
            "strategy": plan.strategy,
            "model_called": receipt.model_called,
            "cache_hit": receipt.cache_hit,
            "candidate_count": plan.candidate_count,
            "selected_count": len(plan.selected),
            "estimated_input_tokens": plan.estimated_tokens,
            "token_budget": plan.token_budget,
            "token_savings_ratio": round(plan.token_savings_ratio, 4),
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, separators=(",", ":")) + "\n")
