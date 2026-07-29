# Public benchmark corpus

Cutline's repository includes the runner, protocol, and result format; it does
not ship fabricated performance claims. The public corpus should contain 30–50
closed, real bug-fix tasks with a test command and a known fixing commit.

Each case belongs in a JSON manifest like this:

```json
[
  {
    "id": "org-repo-123",
    "task": "Fix the retry timeout overflow",
    "repository": "repos/org-repo",
    "git_base": "main",
    "token_budget": 1200
  }
]
```

Run planning metrics with:

```bash
cutline benchmark --manifest corpus.json --budget 1200
```

For each task, retain the baseline and Cutline agent transcripts separately,
then execute the project's real test command on both patches. Publish failed
tasks and escalations as well as wins. The benchmark is useful only if its
verified-resolution rate and spend records can be audited.
