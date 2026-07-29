# Benchmark protocol

Do not claim a generic savings percentage. Run an auditable comparison.

1. Select closed, real issues with tests and a known fixing commit.
2. Freeze model, provider, decoding settings, tool permissions, and time limit.
3. Run a full-context baseline and Cutline on the same starting SHA.
4. Score the resulting patch by executing the repository's test command.
5. Publish raw run receipts and aggregate medians, including failures.

Primary metrics are verified resolution rate and median input tokens per
verified resolution. Secondary metrics are cost, latency, artifact count, patch
lines, cache hits, and escalations. Report task categories separately; a
one-file typo fix should not be used to imply performance on a cross-cutting
migration.
