# Spec-test agent skills

`spec-test init` installs the packaged workflows under `.claude/skills/`. Start new work in `design/features/<bounded-context>/<feature>.md`.

| Skill | Use it to |
| --- | --- |
| spec-workflow | Follow a feature from user intent through evidence and code review. |
| spec-feature | Name domain rules, required scenarios, design decisions and a plan. |
| spec-issue | Follow or update a historical issue brief. |
| spec-review | Hand the plan and code to independent reviewers with the original user intent. |
| spec-implement | Connect native implementation and checks to the owning rules. |
| spec-verify | Reconcile executed evidence and inspect missing or failing checks. |

For shared engineering guidance, install the Nessa skills plugin or give the reviewer a readable checkout of its skills. The plan reviewer follows [spec-test](https://github.com/nessalabs/skills/tree/wip/skills/engineering/spec-test). The implementation reviewer uses the same intent and obligations with [pull-requests](https://github.com/nessalabs/skills/tree/wip/skills/engineering/pull-requests).
