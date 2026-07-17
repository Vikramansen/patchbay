"""Command-line interface for emitting machine-readable Patchbay plans."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from .planner import PatchbayPlanner
from .scanner import RepositoryScanner


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="patchbay", description="Plan minimal context for a coding-agent task.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    plan_parser = subparsers.add_parser("plan", help="emit a context plan as JSON")
    plan_parser.add_argument("--task", required=True, help="the coding task to investigate")
    plan_parser.add_argument("--path", default=".", type=Path, help="repository root (default: current directory)")
    plan_parser.add_argument("--budget", default=2_000, type=int, help="maximum estimated input tokens")
    plan_parser.add_argument("--max-file-bytes", default=80_000, type=int, help="skip files larger than this limit")
    arguments = parser.parse_args(argv)

    if arguments.command == "plan":
        chunks = RepositoryScanner(arguments.path, max_file_bytes=arguments.max_file_bytes).chunks()
        plan = PatchbayPlanner(token_budget=arguments.budget).plan(arguments.task, chunks)
        print(json.dumps({
            "strategy": plan.strategy,
            "cache_key": plan.cache_key,
            "estimated_tokens": plan.estimated_tokens,
            "selected": list(plan.selected_ids),
            "excluded": list(plan.excluded_ids),
            "rationale": plan.rationale,
        }, indent=2))
    return 0
