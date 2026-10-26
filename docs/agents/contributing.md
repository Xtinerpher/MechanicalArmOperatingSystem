# Contribution Writing

Use this guide when writing comments, README content, issues, commits, or pull requests. Preserve the reason behind a decision so a future maintainer can evaluate it without the original conversation.

## Comments

Comments should explain why rather than restate the code. Useful comments include:

- TODOs with the missing work, the reason it was deferred, and the condition that makes it urgent.
- Permalinks to papers, specifications, or adapted code, plus any divergence from the source.
- Correctness arguments, hard-won debugging lessons, rationale for constants, and load-bearing implementation choices.
- Deliberate “why not” decisions that prevent a seemingly obvious regression.

Prefer a concrete note such as: `TODO: this O(n²) scan is safe for fewer than 100 detections; add an index before increasing the batch limit.`

## README and Issues

Structure a README as a funnel: what the project does, why it matters, how to use it. Put a runnable example before setup details. Before opening an issue, search for duplicates. Include the environment, expected and actual behavior, exact reproduction steps, attempted fixes, and a minimal reproducible example when available.

## Commits and Pull Requests

Make sure explain the “why” behind the change well. Don’t just describe what changed — explain why the change is needed and why this is a good way to address the problem. Query user for missing context if it happens to. The agent who makes the change in the first place must write the commit in that same session. Keep each commit a coherent change. Use `type: imperative summary`; for a complex change, use **Problem → Solution → Implications** —— Start with the forcing function or limitation, then explain what changed and the key design decisions, and then list noteworthy consequences (positive and negative). And record alternatives, trade-offs, and surprising consequences. In a PR, link the issue, explain why the change is needed, isolate unrelated work, identify review hotspots, and list commands plus simulation or Atlas evidence. Include safety notes for motion changes and screenshots or logs for dashboard changes.
