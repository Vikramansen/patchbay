# Agent integrations

Cutline is most useful as a tool an agent calls before it starts reading broad
context. It does not replace the agent's filesystem tools or test runner.

## Claude Code

Install Cutline in the environment that launches Claude Code, then add it as a
local MCP server:

```bash
claude mcp add cutline --scope project -- cutline mcp --path .
```

Ask the agent to call `cutline_plan_context` before repo-wide search. The tool
will return selected source text only for a credible `bandage` plan; an
`escalate` response is an explicit signal to retrieve more evidence.

## Codex

Add the local server to the repository's Codex MCP configuration using the
Codex CLI:

```bash
codex mcp add cutline -- cutline mcp --path .
```

Keep the server project-scoped. It intentionally exposes only the repository
path passed to `cutline mcp`; do not point it at a broad home directory.

## GitHub Actions

Use the repository action in a workflow after checkout:

```yaml
- uses: Vikramansen/patchbay@main
  with:
    task: "Fix retry timeout in the HTTP client"
    token-budget: "1200"
    git-base: main
    test-command-json: '["python", "-m", "unittest", "discover", "-s", "tests"]'
```

The action writes a Markdown receipt to the workflow summary and exposes
strategy, estimated input tokens, and projected reduction as step outputs. It
does not make a model call or publish code.
