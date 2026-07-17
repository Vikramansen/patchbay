# Patchbay build plan

## Design principle

Treat an LLM request as an expensive investigation. The default should be the
smallest reversible intervention that can plausibly solve the task. A full
context replay is an escalation, not a starting point.

## Iteration 0 — deterministic safety rail (current)

`PatchbayPlanner` consumes a task plus independently selectable context chunks.
It fingerprints exact work, ranks chunks by explainable lexical overlap, and
packs only relevant evidence inside a caller-provided token budget.

| Outcome | When it happens | Caller action |
| --- | --- | --- |
| `memoize` | Exact request/source fingerprint has a cached answer | Return cached result; send zero model tokens. |
| `bandage` | Local evidence is credible and fits the budget | Send only selected chunks. |
| `escalate` | Evidence is weak or scope is cross-cutting | Retrieve wider context or ask for scope. |

This prevents the dangerous failure mode of confident but context-starved
automation: a narrow answer is only allowed when there is narrow evidence.

## Iteration 1 — repository-aware context

Add symbol extraction, Git-diff awareness, model-specific output reservations,
and request telemetry. Measure tokens sent, cache-hit rate, escalation rate,
and task success—not only apparent savings.

## Iteration 2 — code-aware patches

Build a Git-diff adapter that creates chunks at file/symbol/test granularity.
Prefer changed symbols, their direct callers, and the tests that exercise them.
This is the “lazy engineer” layer: inspect the cut before reopening the entire
codebase.

## Iteration 3 — bounded semantic reuse

Introduce opt-in semantic caching with TTLs, namespace isolation, similarity
thresholds, and a verification hook. Semantic hits must be observable and easy
to disable; an incorrect reuse costs more than the tokens it saves.

## Iteration 4 — provider middleware

Offer adapters for OpenAI-compatible clients, LangChain, and LiteLLM. The
middleware should expose the plan and receipts, never hide policy decisions
inside a black box.

## Success criteria

- Reduce input tokens per successful task by at least 30% against a full-context baseline.
- Preserve task success within 2 percentage points of that baseline.
- Surface every escalation and cache decision in logs or traces.
- Never mutate user prompts; only choose which external context accompanies them.
