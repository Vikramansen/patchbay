# Cutline

> The local-first context router for coding agents that prefer a verified bandage to an expensive repository replay.

Cutline applies a lazy engineer's instinct to AI coding: do not reopen the entire repository for a one-line repair. It extracts symbols, prioritizes changed code, applies a hard context budget, and makes an agent earn a broader investigation with evidence.

It is not a hosted agent and it does not rewrite a user's instruction. Cutline is a deterministic policy layer for an existing LLM client: it plans the evidence to send, records why, persists exact source-state cache hits locally, and emits privacy-preserving measurements.

## Install

```bash
pip install cutline-ai
```

Until publication:

```bash
pip install -e .
```

## CLI

```bash
cutline plan \
  --task "Fix the retry timeout in the HTTP client" \
  --path . \
  --budget 1200 \
  --git-base main
```

The command emits JSON: selected symbols/files; changed-file status; input-token estimate; projected context reduction; and a decision rationale.

## Use with an OpenAI-compatible provider

```bash
export OPENAI_API_KEY=...
cutline run --task "Fix the retry timeout in the HTTP client" --path . --budget 1200 \
  --endpoint https://api.openai.com/v1 --model gpt-5
```

Only a `bandage` plan reaches the provider. Exact cache hits and aggregate run telemetry are stored in `.cutline/`, which is ignored by Git.

## Use with MCP clients

```bash
cutline mcp --path /absolute/path/to/repository
```

This serves `cutline_plan_context` and `cutline_inspect_repository` over stdio MCP. The plan tool returns selected source text only after Cutline applies its policy; the server refuses paths outside its configured root.

See [agent integrations](docs/integrations.md) for Claude Code, Codex, and GitHub Actions setup.

## Benchmark your own corpus

```json
[
  {"id": "retry-timeout", "task": "Fix retry timeout", "repository": "../my-repo", "git_base": "main"}
]
```

```bash
cutline benchmark --manifest benchmarks.json --budget 1200
```

The runner emits baseline vs. planned input tokens per case and never calls a model. Pair it with the repository test results described in the [benchmark protocol](docs/benchmark-protocol.md) before claiming task-quality gains.

## Evaluate retrieval on real Git history

```bash
cutline evaluate-history --repo /path/to/a/git/repository --max-commits 50 --budget 1200 \
  --include-path-prefix src/
```

This replays commit subjects as tasks and scores whether Cutline selected the files a real commit changed. `--include-path-prefix` lets you separate source-code work from configuration churn. It reports changed-file recall and input-token reduction without pretending that retrieval success is the same as a correct model patch.

The first public [history-replay baseline](benchmarks/results/2026-07-29-history-replay.md) shows why both metrics matter: Cutline now reaches 80%+ changed-file recall on tasks it elects to route across two small real-history samples, while reducing context by about 99%. It still needs model-and-test evaluation before it can claim better coding outcomes.

## Python API

```python
from cutline import CutlinePlanner, RepositoryScanner

chunks = RepositoryScanner(".").chunks()
plan = CutlinePlanner(token_budget=1_200).plan(
    "Fix the retry timeout in the HTTP client", chunks
)

if plan.strategy == "bandage":
    # Pass only plan.selected to your existing model client.
    print(plan.selected_ids)
elif plan.strategy == "escalate":
    # Retrieve another layer of evidence or ask for scope.
    print(plan.rationale)
```

## The escalation ladder

| Decision | Meaning | Model action |
| --- | --- | --- |
| `memoize` | Same task and source fingerprint already has a verified result. | Return the cached result. |
| `bandage` | Local evidence is credible and fits the hard context budget. | Send only the selected context. |
| `escalate` | Scope is cross-cutting, or local evidence is insufficient. | Retrieve wider evidence before calling the model. |

## Why this is different from a prompt cache

Prompt caching answers “have we seen this request?” Cutline asks “what is the smallest investigation that can still produce a verified change?” The useful unit is a repository artifact—file, symbol, test, or diff—not an opaque prompt string.

## What is production-shaped today

- Python AST symbol extraction; safe file exclusion; optional Git-diff prioritization
- Deterministic escalation policy and exact source/task cache keys
- In-memory and SQLite exact-response caches
- OpenAI-compatible execution client, local JSONL telemetry, and stdio MCP server
- Manifest-driven benchmark runner for reproducible planning savings
- GitHub Action and shell-safe verification receipts for CI policy enforcement
- GitHub Actions CI across Python 3.10–3.13

See [architecture](docs/architecture.md) for trust boundaries and [benchmark protocol](docs/benchmark-protocol.md) for proving impact honestly.
The [public-corpus guide](benchmarks/README.md) explains how to contribute real benchmark tasks without manufacturing results.

## Development

```bash
python -m unittest discover -s tests -v
```

## License

MIT
