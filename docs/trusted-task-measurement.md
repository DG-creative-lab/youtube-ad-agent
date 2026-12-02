# Trusted task measurement: private rehearsal

Issue #141 follows PR #147, merged at
`13eda8e298bfc7ad7be109e259a1366d1e31cfd6`. The donor is
`gtm-agent-platform` at `6bdf118bc69534ca1debd0d39f01f37d567ad9ad`.
This workflow-depth adaptation tests assignment/job/result lineage and complete
outcome reporting through native commands. No subagents, public routes, model
tools, participant collection, live provider, speech generation or advertising
allocation are part of this slice.

## Ownership and authority

- Domain rules bind a current scoped catalog/video/creative and exact native
  ranking input to qualified-demo-action/v1 and generated-voice-sample/v1.
- Application commands own creation/revocation, arrivals, semantic job deduplication,
  dispatch, observation/reconciliation and snapshots. Existing campaign commands
  remain the authority for current native ownership, scope and capabilities.
- Dedicated typed storage ports expose records and transaction operations; a native
  SQLite adapter supplies transactions and narrowly indexed measurement tables.
  Do not reuse a generic platform JSON journal or expose SQLite handles upstream.
- A separately composed fake provider synthesizes a WAV test tone, never speech.
  Bounded WAV parsing verifies bytes before a success is recorded. Provider account
  receipt ownership is unique across clients/campaigns within the installation DB.
- Creating links/arrivals/requesting tasks requires current campaign draft access;
  request dispatch also requires review-write access for result capture;
  reconciliation and snapshots require review-write access. Private reads require
  campaign-read access. Current authority/owner is checked again before commit.
  No caller may supply participant provenance, success or output attestations.

## State and recovery

A server-created private link expires after one day and binds the exact current
catalog/campaign/media identities. Every new arrival and dispatch checks current
source, expiry and revocation. Arrival identity is scoped to its link and is not
unique-person evidence. An assignment has one job even across new request keys.
Input text is hashed, not journaled. The application reserves two result slots
(initial and resolving observation) before an effect can be admitted.

The job and dispatch are persisted in separate committed transactions before
calling the fake provider. A reserved or dispatched job is never automatically
submitted again. Process loss or lost acknowledgement leaves it unknown;
reconciliation observes the existing provider job. Authorization loss after an
effect preserves the durable job/dispatch and the fake provider's saved receipt
for later authorized observation. Reconciliation does not require the old link
or campaign sources to remain active, because it cannot cause new generation.

The native clock floor and immutable snapshot cutoffs fence rollback. A snapshot
covers every assignment across all links in the same frozen cell/day partition,
after the entire day plus 30-minute observation window and five-minute grace.
Unknown is never failure. A no-request assignment is a known non-success only
once the cohort is mature. Late observations require an explicit new snapshot
superseding the exact previous head; history is never rewritten. Sources remain
rehearsal, participant support/rates and posterior updates remain unavailable.

## Acceptance

Use authored temporary native SQLite/media and fake providers. Exercise success,
non-success, unknown and correction; fresh-process inspection and recovery; changed
request keys, concurrent calls, reserved-only and lost-after-submit processes;
current scope/access/source/media/expiry/revocation fences; malformed/truncated or
oversized output; account-wide duplicate receipts and transactional rollback;
clock regression and full cell/day membership; late ingestion before the first
snapshot; capacity exhaustion, concurrent reservation and resolving-result slots.
Keep old viewer, instruction learning, approvals and model receipts unchanged.
Run the full offline suite, existing contextual/demo gates, qualified-action
checker and both architecture ratchets on the final exact commit. All checks and
self-review are performed directly, per the user's no-subagent instruction.

## Native migration and local recovery

Migration 5 adds dedicated scoped links, assignments, jobs, dispatches,
observations, snapshots, revocations, request receipts and clock state, with a
global account-receipt ownership index. Record tables reject update, delete and
replacement. Transactions roll back unless the application explicitly commits.
The first four migration statements/checksums stay unchanged. During staged
native adoption, the retained backup/recovery migration entrypoint mirrors the
new native definition; exact registry equality is tested to prevent divergence.

Preserve the whole rehearsal root for fake-provider recovery, including its
external fake receipt files. General database/media backup retains measurement
records but does not copy those external provider files. If a provider receipt
is unavailable, its job stays unknown and must never be resubmitted.

```sh
python3 -B -m scripts.rehearse_task_measurement --root /tmp/youtube-task-rehearsal
python3 -B -m scripts.rehearse_task_measurement --root /tmp/youtube-task-rehearsal --inspect
```

Use a new empty root. The authored walkthrough produces S=1,F=1,U=1,N=3,
then observes the existing unknown job and creates an explicit correction
S=2,F=1,U=0,N=3, with exactly two fake submissions and zero recovery submissions.
A fresh interpreter reads the same immutable snapshots without provider contact.
