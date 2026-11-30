# Plan and verify a domain rule

## User intent

Users name behavior in their domain. Agents should investigate the relevant state, environmental assumptions and combinations of events, ask the user about consequential choices, and design code whose behavior they can reproduce. A reviewer should derive obligations from the original request and challenge needless complexity in the plan and code. A developer should be able to read the plan in Nessa Docs, follow a rule to its evidence, and understand a change's possible impact across boundaries. Faster CI is a downstream goal. Source: the user's edited proposal beginning “Make a named domain rule the unit Spectest writes, reviews, and verifies” and their request to research and implement it.

## Research and design decisions

| Design question | What the research contributes | What Spectest captures |
| --- | --- | --- |
| Who owns a rule? | Parnas groups changing design decisions behind interfaces. Evans gives names meaning inside a bounded context. | Give a domain rule a stable ID and one editable definition. Several components can implement it. [Parnas](https://doi.org/10.1145/361598.361623) · [Evans](https://www.domainlanguage.com/ddd/reference/) |
| When does the rule apply? | Zave and Jackson distinguish environmental assumptions, software specifications and desired real-world outcomes. | Record what the user wants, the assumptions needed and the observations that would refute it. A database key alone cannot settle the business meaning of identity. [Four Dark Corners](https://doi.org/10.1145/237432.237434) |
| What should a reviewer try? | Obstacle analysis asks which feasible events frustrate the goal. Temporal specifications admit multiple valid histories. | Name the visible effect and a history that would violate it, including a degenerate implementation that satisfies the wording. Keep material product decisions open for the user. [Obstacle analysis](https://doi.org/10.1109/32.879820) · [Lamport](https://www.microsoft.com/en-us/research/publication/the-temporal-logic-of-actions/) |
| Where should code expose control? | FoundationDB and Joshi describe controlling scheduling and I/O to replay failures. Jepsen checks observed histories at a deployed interface. | Introduce a controllable port when it affects a rule. Record the sequence, environment, actual observation and replay inputs. Include a real adapter or process check for a claim that crosses that boundary. [FoundationDB §4](https://www.foundationdb.org/files/fdb-paper.pdf) · [Joshi](https://martinfowler.com/articles/deterministic-simulation-testing.html) · [Jepsen](https://jepsen.io/) |
| How far does evidence reach? | Method-level change selection can miss callbacks via dependencies. Tests sample executions and a solver establishes its encoded property under its assumptions. | Match rule, required scenario and evidence kind. Explain connections from both revisions and require full CI during calibration. [ASE study](https://zbchen.github.io/files/ase2024.pdf) |

### What a plan needs to say

For a stateful rule, describe who can act, which observation counts as acceptance, what must survive, and under whose assumptions progress is possible. Include an ordinary success case alongside forbidden histories. For Receiving the clerk can observe a reply, the service controls its transaction, and the operating system survives the process kill. This identifies where to put the test boundary and what a passing run can establish. [Zave and Jackson](https://pamelazave.com/4dc.pdf) · [Jepsen on experimental limits](https://jepsen.io/analyses/ethics)

An independent reviewer should answer a concrete question such as “can a later valid operation be undone by retrying an earlier one?” and produce a trace. Finding two places that decide the same fact is also a review finding. In Receiving the accepted receipt is sufficient to compute its contribution. Keeping a separate mutable balance introduces a second update whose atomicity must be explained. For the verifier the analogous simplification is to extend the existing evidence reconciliation and reuse the Markdown parser for historical Git blobs. [Active Design Reviews](https://experts.mcmaster.ca/scholarly-works/2168997) · [An example of preparatory refactoring](https://martinfowler.com/articles/preparatory-refactoring-example.html)

## Requirements

- **FLOW-001**: A developer can render the current feature brief with its user intent, plan and review in a native Nessa Docs project without editing the brief twice.
  Required scenarios: publish-plan, protect-authored-page

- **FLOW-002**: All required cases of a rule must have suitable current evidence before the rule passes.
  Required scenarios: missing-case
- **FLOW-003**: A removed dependency in a committed comparison remains explainable through the old tree and the full suite remains required.
  Required scenarios: removed-edge

## Plan

- [ ] `feature-owner` Introduce domain features and route independent reviews through the shared skills.
- [ ] `case-evidence` Reconcile required scenarios with native evidence and demonstrate an omitted case.
- [ ] `reader-plan` Render the original brief, reviewed obligations and stable tasks in Nessa Docs.
- [ ] `replay-receiving` Replay an acknowledged delivery across a process restart and compare both implementations.
- [ ] `explain-impact` Explain a changed writer, removed relationship and opaque input across committed revisions.

## Formal obligations

Let R be the required scenarios of a rule and E the evidence accepted for the run. A green result requires suitable passing evidence for every element of R, alongside the existing rule-level kind, status and failure checks. One passing case cannot hide another failure, omission, wrong kind or stale submitted receipt. Old requirements without R keep their existing evidence policy.

For a feature F, rendering twice from identical inputs produces the same plan content and task identities. Editing the intent changes the rendered text. A name collision with a hand-authored page must preserve its bytes. The plan itself cannot issue proof marks. Each native reference follows the project's existing resolver where configured.

A changed writer can affect an unchanged consumer. Removing a dependency must still leave an explanatory path in the old tree. An opaque input widens scope to full CI. For Receiving, the sum of accepted distinct delivery contributions survives an acknowledged process restart; a retry after an intervening delivery preserves both contributions. The acceptance check rules out rejecting every delivery.

## Adversarial review

The independent reviewer reproduced two false assurances in the prior program. Four automatically checked work-budget rules produced an empty manual review packet. A single passing receipt could satisfy a rule whose other required case had disappeared before test collection. Send the actual feature, original request and named cases to the plan reviewer. Keep the manual review packet scoped to its existing purpose. Exercise a genuinely absent case in addition to deselection.

The work-budget nonnegativity proof survives a planner that grants zero to the wrong job. Keep individual proof validity, user-visible behavior and whole-rule case coverage distinguishable. Report uncertainty for untracked dependencies. Bind external scenario evidence to the reviewed source and keep proof claims out of projected plan metadata.

## Pushback and alternatives

Renaming every existing issue would break useful links and create migration work. Create features for new work and preserve links to older documents. Generating a parallel test runner or a second plan store would also duplicate authorities. Reuse the existing collector, verifier, native adapters, reader page format and Work view. Keep clock, network and disk simulation proportional to the behavior under review.

## Verification

Exercise the CLI and reader with new and existing projects, run all repository tests, and run the real reader validator. Seed missing scenarios, old-only edges and unrecognized configuration before judging the impact output. Run the same Receiving history against both implementations and report the exact fault exercised. Record any remaining unsupported surface.

### Review disposition before implementation

The reviewer identified the risk of a stale receipt on an unchanged commit after a local edit. Imported scenario evidence that could make a rule green must be pinned to the reviewed clean source tree, including untracked project inputs. A missing revision, dirty tree or mismatched revision leaves those scenarios unverified. Checks directly executed by this CLI operate on the current working files. Legacy requirements retain their existing receipt policy. A revision establishes source identity; trust in the submitting runner remains an explicit assumption.

Publishing checks generated content digests before replacement, stages complete files, refuses links that escape the output tree, and uses exclusive creation for first writes. An export holds a project writer lock. Existing authored documents and diverged generated pages keep their bytes on conflict. Retry after interruption converges; readers can observe successive complete files during export. Authors edit canonical features, or wait until the export finishes before concurrently editing generated files in another tool.

The reviewer enumerated all 121 histories of at most four accept/retry/restart events for two receipt IDs in a small abstract model. Restoring an earlier balance failed 16 histories; preserving the aggregate on retry satisfied all 121. The executable milestone checks actual process restart. Further reading informed the review questions and the distinction between evidence types. [Active Design Reviews](https://experts.mcmaster.ca/scholarly-works/2168997) · [Example Mapping](https://cucumber.io/blog/bdd/example-mapping-introduction/) · [AWS experience with formal methods](https://lamport.azurewebsites.net/tla/formal-methods-amazon.pdf) · [IronFleet](https://www.microsoft.com/en-us/research/publication/ironfleet-proving-practical-distributed-systems-correct/)

### Implementation review and observed results

| Review question | Observed result |
| --- | --- |
| What if a named case disappears before discovery? | Removing the work-budget empty-queue test left four passing checks. Verification exited 2 and named the absent case. [Run observation](../../../examples/work-budget/verification/omitted-scenario.md) |
| Can a different test inherit a missing test's name? | The review produced a false pass by replacing a decorated Python test with an undecorated function of the same name. The verifier now checks the runtime binding of the collected pytest item. [Regression](../../../tests/test_required_scenarios.py) |
| Can a foreign checkout lend its revision to a passing run? | The Vitest reporter now checks the actual modules and configuration. A test run from another repository remains unpinned. A Receiving replay that changes source during the run becomes inconclusive. [Vitest checks](../../../adapters/typescript/test/reporter.test.ts) · [Receiving checks](../../../examples/receiving/tests/test_receiving.py) |
| Does uncertainty erase what was already known? | Replacing a parsable Python writer with an opaque target retains the old dependency path and all the rule's scenarios. The full suite remains required. [Git regression cases](../../../tests/test_impact.py) |
| Can a reader inspect the original work? | The native reader validated the root project, work-budget, and Receiving. Details includes the user intent and accepted review findings. The Work view exposes the stable steps. [FLOW run](../../../verification/domain-rule-workflow.json) |
| Does the example cross the boundary it claims? | Restarting the Receiving process against the same SQLite store and retrying the first delivery left 15 units. Replaying the faulty implementation returned 13. [Replay fixture and commands](../../../examples/receiving/README.md) |

External receipts describe executions submitted by trusted runners. A Git revision identifies tracked source. Ignored data, clocks, hosted services and the rest of the runtime can change independently. A current-state claim about these inputs needs recorded values or a fresh live check. The negative control used a tracked test reading a Git-ignored input: importing its receipt still passed after the input changed while running the test again failed. This remains a boundary of the prototype. A proof of a program property, a finite model result and an observed history warrant different claims. [Evidence contract](../../specs/verification-evidence.md) · [AWS experience](https://lamport.azurewebsites.net/tla/formal-methods-amazon.pdf) · [IronFleet](https://www.microsoft.com/en-us/research/publication/ironfleet-proving-practical-distributed-systems-correct/)
