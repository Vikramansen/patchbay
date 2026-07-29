"""Retrieval-quality evaluation against real Git history, without model calls."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
from typing import Any

from .planner import CutlinePlanner
from .scanner import RepositoryScanner


def evaluate_history(
    repository: str | Path,
    *,
    max_commits: int = 25,
    max_changed_files: int = 5,
    token_budget: int = 2_000,
    include_path_prefixes: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Replay commit subjects as tasks and score retrieval against changed files.

    This evaluates the *context router*, not an LLM's coding quality. Each
    commit subject is treated as a task, and its changed source files form a
    transparent relevance oracle. Use a separate agent-and-tests evaluation to
    make claims about patch resolution.
    """
    root = Path(repository).resolve()
    _git(root, "rev-parse", "--is-inside-work-tree")
    original = _git(root, "rev-parse", "HEAD").strip()
    commits = _history(root, max_commits)
    rows: list[dict[str, Any]] = []
    try:
        for commit, subject, parent in commits:
            changed = _changed_paths(root, parent, commit)
            if include_path_prefixes:
                changed = {path for path in changed if path.startswith(include_path_prefixes)}
            if not changed or len(changed) > max_changed_files:
                continue
            _git(root, "checkout", "--quiet", commit)
            chunks = RepositoryScanner(root).chunks()
            expected = {path for path in changed if any(chunk.source_path == path for chunk in chunks)}
            if not expected:
                continue
            plan = CutlinePlanner(token_budget=token_budget).plan(subject, chunks)
            selected_paths = {chunk.source_path for chunk in plan.selected}
            hits = expected & selected_paths
            rows.append({
                "commit": commit,
                "task": subject,
                "expected_paths": sorted(expected),
                "selected_paths": sorted(selected_paths),
                "strategy": plan.strategy,
                "changed_file_recall": round(len(hits) / len(expected), 4),
                "all_changed_files_retrieved": hits == expected,
                "baseline_input_tokens": sum(chunk.token_estimate for chunk in chunks),
                "planned_input_tokens": plan.estimated_tokens,
                "token_savings_ratio": round(plan.token_savings_ratio, 4),
            })
    finally:
        _git(root, "checkout", "--quiet", original)
    routed = [row for row in rows if row["strategy"] == "bandage"]
    return {
        "method": "commit-subject changed-file retrieval replay",
        "warning": "This measures retrieval, not model patch correctness. Do not report it as a task-resolution rate.",
        "repository": str(root),
        "include_path_prefixes": list(include_path_prefixes),
        "candidate_commits": len(commits),
        "evaluated_cases": len(rows),
        "bandage_rate": _mean([1.0 if row["strategy"] == "bandage" else 0.0 for row in rows]),
        "mean_changed_file_recall": _mean([float(row["changed_file_recall"]) for row in rows]),
        "mean_changed_file_recall_when_routed": _mean([float(row["changed_file_recall"]) for row in routed]),
        "median_token_savings_ratio_when_routed": _median([float(row["token_savings_ratio"]) for row in routed]),
        "cases": rows,
    }


def _history(root: Path, max_commits: int) -> list[tuple[str, str, str]]:
    if max_commits < 1:
        raise ValueError("max_commits must be positive")
    output = _git(root, "log", f"--max-count={max_commits}", "--format=%H%x09%P%x09%s")
    history: list[tuple[str, str, str]] = []
    for line in output.splitlines():
        commit, parents, subject = line.split("\t", maxsplit=2)
        parent = parents.split()[0] if parents else ""
        if parent:
            history.append((commit, subject, parent))
    return history


def _changed_paths(root: Path, parent: str, commit: str) -> set[str]:
    return {line for line in _git(root, "diff", "--name-only", parent, commit).splitlines() if line}


def _git(root: Path, *arguments: str) -> str:
    result = subprocess.run(["git", *arguments], cwd=root, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(arguments)} failed")
    return result.stdout


def _mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 4) if values else 0.0


def _median(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    midpoint = len(ordered) // 2
    return ordered[midpoint] if len(ordered) % 2 else round((ordered[midpoint - 1] + ordered[midpoint]) / 2, 4)
