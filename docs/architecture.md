# Architecture

Cutline is a policy layer, not another agent framework. It integrates in front
of an existing coding agent or OpenAI-compatible client.

```text
repository + task
       │
       ▼
Git-aware scanner ──► symbol/test/file artifacts
       │
       ▼
planner ──► memoize | bandage | escalate
       │                     │
       │                     ▼
exact cache          OpenAI-compatible client / MCP consumer
       │                     │
       └──── receipt + local aggregate telemetry ────► evaluation
```

## Trust boundaries

- Discovery happens locally. The scanner ignores VCS metadata, virtualenvs,
  common secret files, binary data, and files larger than its configured cap.
- Only `bandage` plans are sent by the built-in provider client.
- Cache lookup is exact task-plus-source fingerprinting. There is no invisible
  semantic cache that can return a stale “close enough” repair.
- Telemetry records aggregate counts and fingerprints, never prompt text,
  source text, or model output.
- The MCP server refuses a tool path outside the root it was started with.

## Evaluating impact

Compare Cutline to a full-context baseline on the same real bug-fix corpus.
Record: task pass rate, input tokens, output tokens, wall time, files exposed,
patch size, tests run, cache-hit rate, and escalation rate. A token reduction is
not a win if verified task success drops.
