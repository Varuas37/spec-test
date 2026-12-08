# Accept evidence from a recent ancestor revision

## User intent

Some checks are too slow for every pull request and run nightly instead. A
pull request should still be able to count a nightly result for a rule, as
long as the nightly run checked a commit the pull request is built on and the
run is recent. Without that, every rule owned by a nightly run reads unknown on
every pull request. Source: the Nessa evaluation suite plan, section 6.1
("Which tier is authoritative"), and phase E4s of its briefs.

## Requirements

- **AGE-001**: With `verify --evidence-max-age HOURS`, an imported check pinned to a revision that is an ancestor of the revision being verified counts as evidence for a required scenario or model rule when the verified revision's commit time is at most HOURS after the ancestor's. A revision that is not an ancestor, an ancestor older than the window, or a check with no revision does not count. Without the option only the verified revision counts, as before.
  Required scenarios: recent-ancestor-counts, old-ancestor-does-not, sibling-does-not
- **AGE-002**: When several runs give evidence for the same scenario or model rule, only the newest counted revision decides it: the verified revision first, then the ancestor with the latest commit time. A failure in an older run that a newer run has replaced does not fail the requirement. A failure with no newer counted run still does.
  Required scenarios: newer-run-replaces-older-failure, older-failure-still-fails
- **AGE-003**: `--evidence-revision SHA` together with `--evidence-max-age` accepts a receipt pinned to SHA or to an ancestor of SHA inside the window, and still refuses any other receipt.
  Required scenarios: pinned-ancestor-receipt-loads, foreign-receipt-refused

## Plan

- [ ] `ages` Read ancestry and commit times from Git for the revisions receipts name.
- [ ] `slots` Decide each required scenario and model rule from its newest counted run.
- [ ] `cli` Add `--evidence-max-age HOURS` to `verify`.

## Adversarial review

Age alone is not enough: a nightly run of a sibling branch can be recent and
still check code this tree does not have, so the revision must be an ancestor.
Commit times, not the clock, measure age, so the same inputs give the same
answer on every machine; the cost is that a branch whose last commit is recent
but whose base is old refuses the base's evidence, which is the safe side. The
newest counted run is the one authority for a slot: if older runs were also
read, a fixed failure would fail the rule forever, and if any passing run
counted, a newer failure could hide behind an older pass. Checks that name no
scenario or binding keep their existing policy.

## Verification

[Ancestor evidence tests](../../../tests/test_evidence_age.py) build a small
Git history with a sibling branch and check each scenario end to end through
`spec-test verify`. The [exhaustive check](../../../tests/test_two_parts.py)
covers slot selection for every small mix of revisions and outcomes.
