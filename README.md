# Patchbay

> A local-first harness that finds the smallest credible context and verification surface for a coding-agent task.

Patchbay applies a lazy engineer's instinct to AI coding: do not reopen the entire repository for a one-line repair. Route the changed symbol, its local evidence, and the tests most likely to falsify the fix. Widen the investigation only when the evidence says a bandage will not hold.

It is not a hosted agent and it does not rewrite a user's instruction. Patchbay is a deterministic policy layer for an existing LLM client: it plans the evidence to send, records why, and caches exact work only when the source state still matches.

## Install

```bash
pip install patchbay-ai
```

Until publication:

```bash
pip install -e .
```

## CLI

```bash
patchbay plan \
  --task "Fix the retry timeout in the HTTP client" \
  --path . \
  --budget 1200
```

The command emits JSON: a `bandage`, `escalate`, or `memoize` decision; the selected and excluded files; an input-token estimate; and a rationale suitable for logs or traces.

## Python API

```python
from patchbay import PatchbayPlanner, RepositoryScanner

chunks = RepositoryScanner(".").chunks()
plan = PatchbayPlanner(token_budget=1_200).plan(
    "Fix the retry timeout in the HTTP client", chunks
)

if plan.strategy == "bandage":
    # Pass plan.selected to your existing model client.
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

Prompt caching answers “have we seen this request?” Patchbay asks “what is the smallest investigation that can still produce a verified change?” The useful unit is a repository artifact—file, symbol, test, or diff—not an opaque prompt string.

## Roadmap

- [x] Explainable context budget planner and exact source/task fingerprints
- [x] Local repository scanner and JSON CLI
- [x] In-memory exact-response cache and execution receipt
- [ ] Symbol-level extraction for Python and TypeScript
- [ ] Git-diff and dependency-graph retrieval
- [ ] Test-command selection and bounded repair loop
- [ ] Reproducible benchmark against full-context agent baselines
- [ ] MCP server and OpenAI-compatible client middleware

## Development

```bash
python -m unittest discover -s tests -v
```

## License

MIT
