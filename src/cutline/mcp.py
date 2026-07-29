"""Minimal stdio MCP server exposing Cutline as an agent tool."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

from .cli import _plan_payload
from .planner import CutlinePlanner
from .scanner import RepositoryScanner

_TOOLS = [
    {
        "name": "cutline_plan_context",
        "description": "Find the smallest credible repository evidence set for a coding task.",
        "inputSchema": {
            "type": "object",
            "required": ["task"],
            "properties": {
                "task": {"type": "string"},
                "path": {"type": "string", "description": "Path relative to the server root."},
                "token_budget": {"type": "integer", "minimum": 1},
                "git_base": {"type": "string"},
            },
        },
    },
    {
        "name": "cutline_inspect_repository",
        "description": "List local context artifacts without sending them to a model.",
        "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "git_base": {"type": "string"}}},
    },
]


def serve(root: str | Path = ".") -> None:
    """Serve one JSON-RPC request per line on stdin/stdout."""
    server_root = Path(root).resolve()
    for line in sys.stdin:
        try:
            request = json.loads(line)
            response = handle(request, server_root)
            if response is not None:
                print(json.dumps(response), flush=True)
        except Exception as error:  # Keep the MCP process alive for the next request.
            print(json.dumps({"jsonrpc": "2.0", "error": {"code": -32603, "message": str(error)}}), flush=True)


def handle(request: dict[str, Any], root: Path) -> dict[str, Any] | None:
    method = request.get("method")
    request_id = request.get("id")
    if method == "notifications/initialized":
        return None
    if method == "initialize":
        return _response(request_id, {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "cutline", "version": "0.2.0"}})
    if method == "tools/list":
        return _response(request_id, {"tools": _TOOLS})
    if method == "tools/call":
        params = request.get("params", {})
        result = _call_tool(str(params.get("name", "")), params.get("arguments", {}), root)
        return _response(request_id, {"content": [{"type": "text", "text": json.dumps(result)}]})
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": f"Unknown method: {method}"}}


def _call_tool(name: str, arguments: dict[str, Any], root: Path) -> dict[str, object]:
    target = _safe_target(root, str(arguments.get("path", ".")))
    scanner = RepositoryScanner(target)
    chunks = scanner.chunks(git_base=arguments.get("git_base"))
    if name == "cutline_inspect_repository":
        return {"artifact_count": len(chunks), "artifacts": [
            {"id": chunk.id, "path": chunk.source_path, "kind": chunk.kind, "changed": chunk.changed}
            for chunk in chunks
        ]}
    if name == "cutline_plan_context":
        task = arguments.get("task")
        if not isinstance(task, str) or not task.strip():
            raise ValueError("task must be a non-empty string")
        budget = int(arguments.get("token_budget", 2_000))
        plan = CutlinePlanner(token_budget=budget).plan(task, chunks)
        return _plan_payload(plan, include_text=True)
    raise ValueError(f"Unknown tool: {name}")


def _safe_target(root: Path, requested: str) -> Path:
    root = root.resolve()
    target = (root / requested).resolve()
    if target != root and root not in target.parents:
        raise ValueError("path must stay inside the configured server root")
    return target


def _response(request_id: object, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}
