"""Repeatable planning benchmarks for Cutline policy changes."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from .planner import CutlinePlanner
from .scanner import RepositoryScanner


@dataclass(frozen=True)
class BenchmarkCase:
    id: str
    task: str
    repository: Path
    git_base: str | None = None
    token_budget: int | None = None


def load_cases(manifest: str | Path) -> tuple[BenchmarkCase, ...]:
    """Load a JSON list of cases relative to the manifest directory."""
    manifest_path = Path(manifest).resolve()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("benchmark manifest must be a JSON list")
    cases: list[BenchmarkCase] = []
    for entry in data:
        if not isinstance(entry, dict) or not all(isinstance(entry.get(key), str) for key in ("id", "task", "repository")):
            raise ValueError("each benchmark case needs string id, task, and repository fields")
        budget = entry.get("token_budget")
        if budget is not None and (not isinstance(budget, int) or budget < 1):
            raise ValueError("token_budget must be a positive integer")
        cases.append(BenchmarkCase(
            id=entry["id"], task=entry["task"], repository=(manifest_path.parent / entry["repository"]).resolve(),
            git_base=entry.get("git_base"), token_budget=budget,
        ))
    return tuple(cases)


def run_cases(cases: tuple[BenchmarkCase, ...], *, default_budget: int = 2_000) -> dict[str, Any]:
    """Measure context-routing behavior without calling a model.

    This is intentionally a planning benchmark. Pair its receipts with external
    test-pass results before claiming end-to-end agent quality.
    """
    rows: list[dict[str, Any]] = []
    for case in cases:
        chunks = RepositoryScanner(case.repository).chunks(git_base=case.git_base)
        plan = CutlinePlanner(token_budget=case.token_budget or default_budget).plan(case.task, chunks)
        baseline_tokens = sum(chunk.token_estimate for chunk in chunks)
        rows.append({
            "id": case.id,
            "strategy": plan.strategy,
            "candidate_count": plan.candidate_count,
            "selected_count": len(plan.selected),
            "baseline_input_tokens": baseline_tokens,
            "planned_input_tokens": plan.estimated_tokens,
            "token_savings_ratio": round(plan.token_savings_ratio, 4),
            "rationale": plan.rationale,
        })
    successful = [row for row in rows if row["strategy"] == "bandage"]
    return {
        "case_count": len(rows),
        "bandage_rate": round(len(successful) / len(rows), 4) if rows else 0.0,
        "median_token_savings_ratio": _median([float(row["token_savings_ratio"]) for row in successful]),
        "cases": rows,
    }


def _median(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else round((ordered[middle - 1] + ordered[middle]) / 2, 4)
