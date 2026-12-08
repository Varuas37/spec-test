# Accept evidence from a recent ancestor revision

## User intent

Some checks are too slow for every pull request and run nightly instead. A
pull request should still be able to count a nightly result for a rule, as
long as the nightly run checked a commit the pull request is built on and the
run is recent. Without that, every rule owned by a nightly run reads unknown on
every pull request. Source: the Nessa evaluation suite plan, section 6.1
("Which tier is authoritative"), and phase E4s of its briefs.

## Requirements

- **AGE-001**: With `verify --ancestor-evidence-hours HOURS`, an imported check pinned to a revision that is an ancestor of the revision being verified counts as evidence for a required scenario when the verified revision's commit time is at most HOURS after the ancestor's, and not before it. A revision that is not an ancestor, an ancestor older than the window, or a check with no revision does not count. A revision the clone does not hold, or cannot place because the clone is shallow, is reported for scenario evidence, so a shallow CI checkout says why nothing counted. Without the option only the verified revision counts, as before.
  Required scenarios: recent-ancestor-counts, old-ancestor-does-not, sibling-does-not, shallow-clone-says-so
- **AGE-002**: Each check stands for itself. A failure in any check of a rule fails it, whatever revision it ran on, and a newer pass from another check never hides it. The age policy only decides which passes count; it never removes a failure.
  Required scenarios: newer-pass-does-not-hide-older-failure, older-failure-still-fails
- **AGE-003**: `--evidence-revision SHA` together with `--ancestor-evidence-hours` accepts a receipt pinned to SHA or to an ancestor of SHA inside the window, and still refuses any other receipt. SHA must be a full revision and the tree being verified must be SHA; one ancestry reading serves both the refusal and the counting.
  Required scenarios: pinned-ancestor-receipt-loads, foreign-receipt-refused

## Plan

- [ ] `ages` Read ancestry and commit times from Git for the revisions receipts name.
- [ ] `count` Count a scenario check pinned to an ancestor inside the window like one pinned to the verified revision.
- [ ] `cli` Add `--ancestor-evidence-hours HOURS` to `verify`.

## Adversarial review

Age alone is not enough: a nightly run of a sibling branch can be recent and
still check code this tree does not have, so the revision must be an ancestor.
The window is the gap between two commit times, not the age of the run:
receipts carry no run time, and commit times give the same answer on every
machine. So the option is named for what it measures. The cost is that a quiet
base branch (no commits over a weekend) needs a wider window; the caller picks
the hours, and the safe side is refusing. An
ancestor whose commit time is after the verified revision's (a rebase, a skewed
clock) does not count.

The first review of this feature let the newest counted run of a scenario
decide it. That let a pull request's unit test erase a nightly eval failure for
the same scenario, since the two checks were different runs. Receipts already
refuse two results for one check, so there is never an older run of the same
check to replace: the policy now only widens which passes count.

Model-rule evidence keeps its existing policy and is not pinned to a revision;
`--evidence-revision` pins it at load. A shallow clone holds no ancestors, so
the option needs the history it compares (for example `fetch-depth: 0`).

## Verification

[Ancestor evidence tests](../../../tests/test_evidence_age.py) build a small
Git history with a sibling branch and check each scenario end to end through
`spec-test verify`. The [exhaustive check](../../../tests/test_two_parts.py)
checks that a counted ancestor behaves exactly like the verified revision, and that a
foreign pin never counts, over every small mix of revisions and outcomes.
