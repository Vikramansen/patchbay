# History-replay baseline — 2026-07-29

This is a retrieval evaluation, not an agent-resolution benchmark. Cutline
replayed Git commit subjects as tasks and checked whether its selected evidence
contained the source file a real commit changed. No model calls were made.

| Repository | History window | Source filter | Cases | Initial routed recall | Current routed recall | Current bandage rate | Median context reduction |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `psf/requests` | 39 commits | `src/` | 18 | 63.0% | 81.9% | 66.7% | 99.0% |
| `expressjs/express` | 39 commits | `lib/` | 7 | 28.6% | 80.0% | 71.4% | 99.2% |

Commands used:

```bash
cutline evaluate-history --repo requests --max-commits 40 --max-changed-files 5 \
  --budget 1200 --include-path-prefix src/
cutline evaluate-history --repo express --max-commits 40 --max-changed-files 5 \
  --budget 1200 --include-path-prefix lib/
```

## Interpretation

Cutline demonstrably reduces planned input context. It does **not** yet show
that it improves coding-agent task success. Method-level Python extraction,
CommonJS property extraction, and a symbol-evidence gate changed the operating
model: Cutline now abstains on ambiguous tasks and reaches at least 80%
changed-file recall on the subset it elects to route. The cost is that it
escalates roughly one in three tasks for broader retrieval.

## Exit criteria for the next iteration

1. Preserve at least 80% changed-file recall *when routed* on each
   language-specific corpus and report the routing rate beside it.
2. Keep median context reduction above 80%.
3. Run a separate agent-and-test evaluation before reporting any resolution or
   dollar-cost claim.
