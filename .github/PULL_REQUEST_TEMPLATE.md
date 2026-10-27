## Problem and decision

Closes #<!-- issue number -->

Why is this needed? What alternatives and trade-offs matter?

## Behavior and review focus

Describe the observable change and identify parts needing special attention.
Apply exactly one label: `risk:low`, `risk:medium`, or `risk:high`.

## Evidence

| Check | Command / environment / result / link |
| --- | --- |
| Fast checks | |
| Humble interface / model checks | |
| Atlas full build / native libraries | |
| Simulation (if used) | |
| F1–F4 / physical placement / safety | |

Write `N/A — reason` for omitted checks. Model display is not physics simulation.
`MotionStatus=completed` does not prove placement.

## Merge and delivery

- [ ] Changes are limited to this issue; comments and commits capture why.
- [ ] Selected CI checks pass; remaining limitations are explicit.
- [ ] Medium-risk changes have code review and applicable simulation evidence.
- [ ] High-risk changes have another member's review and supervised Atlas evidence.
- [ ] Configuration, credentials, generated output and large datasets are excluded.
- [ ] Release/rollback implications are described when deployment changes.
