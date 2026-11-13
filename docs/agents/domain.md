# Domain Docs

Use a single-context domain documentation layout for this repository.

## Read Before Exploring

- Read the root `GLOSSARY.md` when it exists.
- Read relevant decisions in `docs/adr/` before changing behavior in that area.
- For vision, localization, scan coordination, or image references, also read [the vision scan contract](../vision-scan-contract.md). Distinguish existing generated interfaces, confirmed rectified-image coordinates, and supplemental rules awaiting team review. The root `AGENTS.md` records current responsibilities and the user's isolated integration branch authorization.
- If either location does not exist, continue with the task. `domain-modeling` creates these files when terminology or a durable decision needs to be recorded.

## Use Consistent Terms

Use glossary terms in issue titles, specifications, tests, and code discussions. If a needed concept is missing or conflicts with existing usage, resolve its meaning before introducing a synonym. Surface conflicts with an ADR instead of silently replacing its decision.

## Layout

```text
/
├── GLOSSARY.md
└── docs/
    └── adr/
```
