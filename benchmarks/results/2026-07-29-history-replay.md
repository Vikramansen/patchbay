# History-replay baseline — 2026-07-29

This is a retrieval evaluation, not an agent-resolution benchmark. Cutline
replayed Git commit subjects as tasks and checked whether its selected evidence
contained the source file a real commit changed. No model calls were made.

| Repository | History window | Source filter | Cases | Changed-file recall | Median context reduction |
| --- | ---: | --- | ---: | ---: | ---: |
| `psf/requests` | 39 commits | `src/` | 18 | 63.0% | 99.0% |
| `expressjs/express` | 39 commits | `lib/` | 7 | 28.6% | 98.5% |

Commands used:

```bash
cutline evaluate-history --repo requests --max-commits 40 --max-changed-files 5 \
  --budget 1200 --include-path-prefix src/
cutline evaluate-history --repo express --max-commits 40 --max-changed-files 5 \
  --budget 1200 --include-path-prefix lib/
```

## Interpretation

Cutline demonstrably reduces planned input context. It does **not** yet show
reliable enough retrieval to claim that it improves coding-agent task success.
The Python result improved after method-level extraction, but the JavaScript
result exposes the limits of lexical ranking and the current CommonJS parser.

## Exit criteria for the next iteration

1. Raise changed-file recall to at least 80% on each language-specific corpus.
2. Keep median context reduction above 80%.
3. Run a separate agent-and-test evaluation before reporting any resolution or
   dollar-cost claim.
