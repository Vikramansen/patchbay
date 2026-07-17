"""Deterministic, local-first planning for coding-agent context."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import re
from typing import Iterable, Literal


Strategy = Literal["memoize", "bandage", "escalate"]

_STOP_WORDS = frozenset(
    {
        "a", "an", "and", "are", "at", "be", "by", "for", "from", "in", "is",
        "it", "of", "on", "or", "that", "the", "this", "to", "with", "your",
    }
)
_BROAD_SIGNALS = frozenset(
    {
        "all", "architecture", "every", "global", "migration", "refactor",
        "rewrite", "system-wide", "whole", "entire",
    }
)
_REPAIR_SIGNALS = frozenset({"bug", "debug", "fix", "patch", "repair", "test"})
_DOCUMENTATION_SUFFIXES = (".md", ".rst", ".txt")
_WORD = re.compile(r"[a-zA-Z_][a-zA-Z0-9_/-]*")


@dataclass(frozen=True)
class ContextChunk:
    """A separately selectable unit of context.

    ``token_estimate`` should come from the calling application's tokenizer when
    available. It remains explicit so planning never hides a tokenization guess.
    """

    id: str
    text: str
    token_estimate: int

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("ContextChunk.id cannot be empty")
        if self.token_estimate < 0:
            raise ValueError("ContextChunk.token_estimate cannot be negative")


@dataclass(frozen=True)
class ContextPlan:
    """A decision receipt for the context passed to a model."""

    strategy: Strategy
    cache_key: str
    selected: tuple[ContextChunk, ...]
    excluded: tuple[ContextChunk, ...]
    estimated_tokens: int
    rationale: str

    @property
    def selected_ids(self) -> tuple[str, ...]:
        return tuple(chunk.id for chunk in self.selected)

    @property
    def excluded_ids(self) -> tuple[str, ...]:
        return tuple(chunk.id for chunk in self.excluded)


class PatchbayPlanner:
    """Choose the smallest credible context patch for a coding-agent task.

    The planner is deliberately deterministic. It will not silently compress
    instructions or claim a semantic match it cannot explain.
    """

    def __init__(self, token_budget: int = 2_000, min_overlap: float = 0.12) -> None:
        if token_budget < 1:
            raise ValueError("token_budget must be positive")
        if not 0 <= min_overlap <= 1:
            raise ValueError("min_overlap must be between 0 and 1")
        self.token_budget = token_budget
        self.min_overlap = min_overlap

    def cache_key(self, task: str, chunks: Iterable[ContextChunk] = ()) -> str:
        """Return a stable key for an exact task plus selected source state."""
        normalized_task = " ".join(task.lower().split())
        digest_input = [normalized_task]
        digest_input.extend(f"{chunk.id}:{chunk.text}" for chunk in chunks)
        return sha256("\n".join(digest_input).encode()).hexdigest()

    def plan(
        self,
        task: str,
        chunks: Iterable[ContextChunk],
        *,
        cache_hit: bool = False,
    ) -> ContextPlan:
        """Build a transparent context plan.

        ``cache_hit`` is supplied by the caller's exact-response cache. A cache
        hit avoids a model call entirely; otherwise only relevant chunks are packed.
        """
        if not task.strip():
            raise ValueError("task cannot be empty")

        available = tuple(chunks)
        key = self.cache_key(task, available)
        if cache_hit:
            return ContextPlan(
                strategy="memoize",
                cache_key=key,
                selected=(),
                excluded=available,
                estimated_tokens=0,
                rationale="An exact request fingerprint is already cached; skip the model call.",
            )

        task_terms = _terms(task)
        ranked = sorted(
            ((self._score(task_terms, chunk), index, chunk) for index, chunk in enumerate(available)),
            key=lambda item: (-item[0], item[1]),
        )
        selected: list[ContextChunk] = []
        spent = 0
        for score, _, chunk in ranked:
            if score < self.min_overlap:
                continue
            if spent + chunk.token_estimate <= self.token_budget:
                selected.append(chunk)
                spent += chunk.token_estimate

        selected_ids = {chunk.id for chunk in selected}
        excluded = tuple(chunk for chunk in available if chunk.id not in selected_ids)
        broad = bool(task_terms & _BROAD_SIGNALS)
        repair_without_code = bool(task_terms & _REPAIR_SIGNALS) and selected and all(
            chunk.id.endswith(_DOCUMENTATION_SUFFIXES) for chunk in selected
        )
        if broad or not selected or repair_without_code:
            reason = (
                "The task signals cross-cutting scope. Retrieve broader evidence before calling a model."
                if broad
                else (
                    "Only documentation matched a repair task. Retrieve implementation or test evidence before calling a model."
                    if repair_without_code
                    else "No chunk cleared the local-evidence threshold. Retrieve targeted context before calling a model."
                )
            )
            return ContextPlan("escalate", key, tuple(selected), excluded, spent, reason)

        return ContextPlan(
            strategy="bandage",
            cache_key=key,
            selected=tuple(selected),
            excluded=excluded,
            estimated_tokens=spent,
            rationale=(
                f"Selected {len(selected)} locally relevant chunk(s) within the "
                f"{self.token_budget}-token budget; excluded {len(excluded)} lower-signal chunk(s)."
            ),
        )

    @staticmethod
    def _score(task_terms: frozenset[str], chunk: ContextChunk) -> float:
        chunk_terms = _terms(f"{chunk.id} {chunk.text}")
        if not task_terms or not chunk_terms:
            return 0.0
        return len(task_terms & chunk_terms) / len(task_terms)


def _terms(text: str) -> frozenset[str]:
    return frozenset(
        token.lower()
        for token in _WORD.findall(text)
        if len(token) > 1 and token.lower() not in _STOP_WORDS
    )
