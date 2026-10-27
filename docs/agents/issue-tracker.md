# Issue Tracker: GitHub

Issues and specs for this repository live in GitHub Issues. Use `gh` from the repository checkout, or the GitHub API when the installed CLI lacks a needed command.

## Operations

- Create an issue with `gh issue create --title "..." --body "..."`.
- Read an issue with `gh issue view <number> --json number,title,body,labels,comments`.
- List issues with `gh issue list --state open` and appropriate label filters.
- Comment, label, or close issues with `gh issue comment`, `gh issue edit`, and `gh issue close`.
- Publish specs and tickets as issues. Preserve blocking relationships with GitHub issue dependencies where available; otherwise include a `Blocked by: #...` line.

## Wayfinding

Use one issue labelled `wayfinder:map` as the map. Keep it bounded to a milestone; decision tickets use `wayfinder:research`, `wayfinder:prototype`, `wayfinder:grilling`, or `wayfinder:task`. Link them as sub-issues when supported, otherwise include `Part of #<map>` in each body. If issues are public, keep credentials and private device-access details out of them. Leave external PRs out of the triage request queue.

## Pull Requests as Requests

**PRs as a request surface: no.** External pull requests are not included in issue triage by default.
