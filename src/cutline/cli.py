"""CLI for planning and running bounded coding-agent requests."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from .benchmark import load_cases, run_cases
from .ci import write_receipt
from .evaluate import evaluate_history
from .cache import SQLiteCache
from .harness import CutlineHarness
from .planner import ContextPlan, CutlinePlanner
from .providers import OpenAICompatibleClient, ProviderError
from .scanner import RepositoryScanner
from .telemetry import JsonlTelemetry
from .verify import run_verification


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cutline", description="Route the minimum credible context to a coding agent.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    _add_plan_arguments(subparsers.add_parser("plan", help="emit a context plan as JSON"))
    run_parser = subparsers.add_parser("run", help="call an OpenAI-compatible provider with a bounded plan")
    _add_plan_arguments(run_parser)
    run_parser.add_argument("--endpoint", required=True, help="provider base URL, without /chat/completions")
    run_parser.add_argument("--model", required=True)
    run_parser.add_argument("--api-key-env", default="OPENAI_API_KEY")
    run_parser.add_argument("--cache-db", type=Path, default=Path(".cutline/cache.sqlite"))
    run_parser.add_argument("--telemetry", type=Path, default=Path(".cutline/events.jsonl"))
    mcp_parser = subparsers.add_parser("mcp", help="serve Cutline tools over stdio using MCP JSON-RPC")
    mcp_parser.add_argument("--path", type=Path, default=Path("."))
    benchmark_parser = subparsers.add_parser("benchmark", help="measure planning savings from a JSON manifest")
    benchmark_parser.add_argument("--manifest", type=Path, required=True)
    benchmark_parser.add_argument("--budget", type=int, default=2_000)
    history_parser = subparsers.add_parser("evaluate-history", help="measure changed-file retrieval against real Git history")
    history_parser.add_argument("--repo", type=Path, required=True)
    history_parser.add_argument("--max-commits", type=int, default=25)
    history_parser.add_argument("--max-changed-files", type=int, default=5)
    history_parser.add_argument("--budget", type=int, default=2_000)
    history_parser.add_argument("--include-path-prefix", action="append", default=[], help="evaluate changed files only under this prefix; repeatable")
    ci_parser = subparsers.add_parser("ci", help="write a GitHub Actions context receipt")
    _add_plan_arguments(ci_parser)
    ci_parser.add_argument("--summary-file", type=Path, default=None)
    ci_parser.add_argument("--github-output", type=Path, default=None)
    ci_parser.add_argument("--test-command-json", default=None, help="safe argv JSON, e.g. [\"python\",\"-m\",\"pytest\"]")
    ci_parser.add_argument("--test-timeout", type=float, default=300)
    arguments = parser.parse_args(argv)

    if arguments.command == "mcp":
        from .mcp import serve
        serve(arguments.path)
        return 0
    if arguments.command == "benchmark":
        _print_json(run_cases(load_cases(arguments.manifest), default_budget=arguments.budget))
        return 0
    if arguments.command == "evaluate-history":
        _print_json(evaluate_history(
            arguments.repo, max_commits=arguments.max_commits,
            max_changed_files=arguments.max_changed_files, token_budget=arguments.budget,
            include_path_prefixes=tuple(arguments.include_path_prefix),
        ))
        return 0

    scanner = RepositoryScanner(arguments.path, max_file_bytes=arguments.max_file_bytes)
    chunks = scanner.chunks(git_base=arguments.git_base)
    planner = CutlinePlanner(token_budget=arguments.budget)
    if arguments.command == "plan":
        _print_json(_plan_payload(planner.plan(arguments.task, chunks)))
        return 0
    if arguments.command == "ci":
        plan = planner.plan(arguments.task, chunks)
        verification = None
        if arguments.test_command_json:
            try:
                command = json.loads(arguments.test_command_json)
            except json.JSONDecodeError as error:
                raise ValueError("test-command-json must be valid JSON") from error
            if not isinstance(command, list) or not all(isinstance(item, str) for item in command):
                raise ValueError("test-command-json must be a JSON string array")
            verification = run_verification(command, root=arguments.path, timeout_seconds=arguments.test_timeout)
        write_receipt(plan, summary_file=arguments.summary_file, github_output=arguments.github_output, verification=verification)
        payload = _plan_payload(plan)
        if verification:
            payload["verification"] = verification.as_dict()
        _print_json(payload)
        return 0 if verification is None or verification.passed else 1

    cache = SQLiteCache(arguments.cache_db)
    try:
        client = OpenAICompatibleClient(endpoint=arguments.endpoint, model=arguments.model, api_key_env=arguments.api_key_env)
        receipt = CutlineHarness(planner, cache=cache, telemetry=JsonlTelemetry(arguments.telemetry)).run(
            arguments.task, chunks, client.complete
        )
    except ProviderError as error:
        _print_json({"error": str(error)})
        return 3
    finally:
        cache.close()
    payload = _plan_payload(receipt.plan)
    payload.update({"model_called": receipt.model_called, "cache_hit": receipt.cache_hit, "result": receipt.result})
    _print_json(payload)
    return 0 if receipt.result is not None else 2


def _add_plan_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--task", required=True, help="coding task to investigate")
    parser.add_argument("--path", default=".", type=Path, help="repository root")
    parser.add_argument("--budget", default=2_000, type=int, help="maximum estimated input tokens")
    parser.add_argument("--max-file-bytes", default=80_000, type=int, help="skip files larger than this limit")
    parser.add_argument("--git-base", default=None, help="prioritize files changed from this Git revision")


def _plan_payload(plan: ContextPlan, *, include_text: bool = False) -> dict[str, object]:
    return {
        "strategy": plan.strategy,
        "fingerprint": plan.cache_key,
        "estimated_input_tokens": plan.estimated_tokens,
        "token_budget": plan.token_budget,
        "token_savings_ratio": round(plan.token_savings_ratio, 4),
        "candidate_count": plan.candidate_count,
        "max_relevance": round(plan.max_relevance, 4),
        "selected": [_chunk_payload(chunk, include_text) for chunk in plan.selected],
        "excluded_ids": list(plan.excluded_ids),
        "rationale": plan.rationale,
    }


def _chunk_payload(chunk: object, include_text: bool) -> dict[str, object]:
    from .planner import ContextChunk
    assert isinstance(chunk, ContextChunk)
    payload: dict[str, object] = {
        "id": chunk.id, "path": chunk.source_path, "kind": chunk.kind,
        "start_line": chunk.start_line, "end_line": chunk.end_line,
        "changed": chunk.changed, "token_estimate": chunk.token_estimate,
    }
    if include_text:
        payload["text"] = chunk.text
    return payload


def _print_json(payload: dict[str, object]) -> None:
    print(json.dumps(payload, indent=2))
