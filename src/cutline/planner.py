"""Explainable, minimal-context planning for coding-agent tasks."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import re
from typing import Iterable, Literal


Strategy = Literal["memoize", "bandage", "escalate"]

_STOP_WORDS = frozenset({
    "a", "an", "and", "are", "at", "be", "by", "for", "from", "in", "is",
    "it", "of", "on", "or", "that", "the", "this", "to", "with", "your",
})
_BROAD_SIGNALS = frozenset({
    "all", "architecture", "every", "global", "migration", "refactor",
    "rewrite", "system-wide", "whole", "entire",
})
_REPAIR_SIGNALS = frozenset({"bug", "debug", "fix", "patch", "repair", "test"})
_TASK_NOISE = frozenset({
    "add", "align", "bump", "change", "constrain", "fix", "improve", "move", "port",
    "preserve", "refactor", "remove", "support", "update", "use",
})
_DOCUMENTATION_SUFFIXES = (".md", ".rst", ".txt")
_WORD = re.compile(r"[a-zA-Z_][a-zA-Z0-9_/-]*")


@dataclass(frozen=True)
class ContextChunk:
    """An independently selectable source artifact.

    Chunks are intentionally provider-agnostic. ``token_estimate`` should be
    replaced with a model tokenizer estimate by production integrations.
    """

    id: str
    text: str
    token_estimate: int
    path: str = ""
    kind: Literal["file", "module", "symbol", "test", "documentation"] = "file"
    start_line: int | None = None
    end_line: int | None = None
    changed: bool = False

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("ContextChunk.id cannot be empty")
        if self.token_estimate < 0:
            raise ValueError("ContextChunk.token_estimate cannot be negative")

    @property
    def source_path(self) -> str:
        return self.path or self.id.split("::", maxsplit=1)[0]


@dataclass(frozen=True)
class ContextPlan:
    """A complete receipt for a context-routing decision."""

    strategy: Strategy
    cache_key: str
    selected: tuple[ContextChunk, ...]
    excluded: tuple[ContextChunk, ...]
    estimated_tokens: int
    token_budget: int
    candidate_count: int
    max_relevance: float
    rationale: str

    @property
    def selected_ids(self) -> tuple[str, ...]:
        return tuple(chunk.id for chunk in self.selected)

    @property
    def excluded_ids(self) -> tuple[str, ...]:
        return tuple(chunk.id for chunk in self.excluded)

    @property
    def token_savings_ratio(self) -> float:
        total = self.estimated_tokens + sum(chunk.token_estimate for chunk in self.excluded)
        return 0.0 if total == 0 else 1 - (self.estimated_tokens / total)


class CutlinePlanner:
    """Prefer a credible local repair surface over a full repository replay."""

    def __init__(self, token_budget: int = 2_000, min_overlap: float = 0.12) -> None:
        if token_budget < 1:
            raise ValueError("token_budget must be positive")
        if not 0 <= min_overlap <= 1:
            raise ValueError("min_overlap must be between 0 and 1")
        self.token_budget = token_budget
        self.min_overlap = min_overlap

    def cache_key(self, task: str, chunks: Iterable[ContextChunk] = ()) -> str:
        """Fingerprint a task and exact source state; never a semantic guess."""
        normalized_task = " ".join(task.lower().split())
        digest_input = [normalized_task]
        digest_input.extend(f"{chunk.id}:{chunk.text}" for chunk in chunks)
        return sha256("\n".join(digest_input).encode()).hexdigest()

    def plan(self, task: str, chunks: Iterable[ContextChunk], *, cache_hit: bool = False) -> ContextPlan:
        if not task.strip():
            raise ValueError("task cannot be empty")

        available = tuple(chunks)
        key = self.cache_key(task, available)
        if cache_hit:
            return ContextPlan(
                "memoize", key, (), available, 0, self.token_budget, len(available), 1.0,
                "An exact task/source fingerprint is cached; skip the model call.",
            )

        raw_task_terms = _terms(task)
        task_terms = _terms(task, drop_task_noise=True)
        if not task_terms:
            task_terms = raw_task_terms
        chunk_terms = {chunk.id: _terms(f"{chunk.id} {chunk.text}") for chunk in available}
        ranked = sorted(
            (
                (self._score(task_terms, chunk, chunk_terms[chunk.id]), index, chunk)
                for index, chunk in enumerate(available)
            ),
            key=lambda item: (-item[0], item[1]),
        )
        selected: list[ContextChunk] = []
        spent = 0
        max_relevance = min(1.0, ranked[0][0]) if ranked else 0.0
        for score, _, chunk in ranked:
            if score < self.min_overlap:
                continue
            if spent + chunk.token_estimate <= self.token_budget:
                selected.append(chunk)
                spent += chunk.token_estimate

        selected_ids = {chunk.id for chunk in selected}
        excluded = tuple(chunk for chunk in available if chunk.id not in selected_ids)
        broad = bool(task_terms & _BROAD_SIGNALS)
        repair_without_code = bool(raw_task_terms & _REPAIR_SIGNALS) and selected and all(
            chunk.source_path.endswith(_DOCUMENTATION_SUFFIXES) for chunk in selected
        )
        requires_symbol_evidence = any("::" in chunk.id for chunk in available)
        identifier_evidence = any(task_terms & _symbol_terms(chunk) for chunk in selected)
        missing_symbol_evidence = requires_symbol_evidence and not identifier_evidence
        if broad or not selected or repair_without_code or missing_symbol_evidence:
            rationale = (
                "The task signals cross-cutting scope. Retrieve broader evidence before calling a model."
                if broad
                else (
                    "Only documentation matched a repair task. Retrieve implementation or test evidence before calling a model."
                    if repair_without_code
                    else (
                        "No selected artifact matched a task identifier. Retrieve stronger evidence before calling a model."
                        if missing_symbol_evidence and selected
                        else "No chunk cleared the local-evidence threshold. Retrieve targeted context before calling a model."
                    )
                )
            )
            return ContextPlan(
                "escalate", key, tuple(selected), excluded, spent, self.token_budget,
                len(available), max_relevance, rationale,
            )

        return ContextPlan(
            "bandage", key, tuple(selected), excluded, spent, self.token_budget,
            len(available), max_relevance,
            f"Selected {len(selected)} high-signal artifact(s) inside a {self.token_budget}-token budget; "
            f"excluded {len(excluded)} artifact(s).",
        )

    @staticmethod
    def _score(
        task_terms: frozenset[str],
        chunk: ContextChunk,
        chunk_terms: frozenset[str],
    ) -> float:
        if not task_terms or not chunk_terms:
            return 0.0
        shared = task_terms & chunk_terms
        lexical = len(shared) / len(task_terms)
        if not shared:
            return 0.0
        identifier_terms = _terms(chunk.id)
        identifier_overlap = len(task_terms & identifier_terms) / len(task_terms)
        repair_task = bool(task_terms & _REPAIR_SIGNALS)
        return (
            lexical
            + (0.25 * identifier_overlap)
            + (0.18 if chunk.changed else 0)
            + (0.08 if repair_task and chunk.kind == "test" else 0)
        )


def _terms(text: str, *, drop_task_noise: bool = False) -> frozenset[str]:
    terms: set[str] = set()
    for token in _WORD.findall(text):
        camel_split = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", token)
        for part in (token, *re.split(r"[_/\-\s]+", camel_split)):
            normalized = part.lower()
            if (
                len(normalized) > 1
                and normalized not in _STOP_WORDS
                and (not drop_task_noise or normalized not in _TASK_NOISE)
            ):
                terms.add(normalized)
    return frozenset(terms)


def _symbol_terms(chunk: ContextChunk) -> frozenset[str]:
    """Use a symbol name, not a repository path, as evidence of task specificity."""
    identifier = chunk.id.split("::", maxsplit=1)[-1]
    return _terms(identifier)
