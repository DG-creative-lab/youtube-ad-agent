# Conversational campaign intake · #56 v1

Base: accepted main `6cbfd2045ae37f1cee6b1cded237bfec5f68ef1d`.
This first keyless increment creates a distinct working campaign in the explicit
local workspace. It does not expand hosted identity, projects, provider authority,
media ingestion, generation or delivery. The original comparison campaign and its
conversations, approvals, viewer and receipts remain separate.

## Observable contract

Open **Campaign briefs**, paste a rough brief, send it, reload the resulting
campaign URL, and refine its clip duration in the same conversation. The app saves
a real campaign identity, versioned brief, proposed first-use goal, source lineage,
and a product-task handoff draft. A correction marks the previous handoff stale and
names it in the reply. “Prepare those drafts again” prepares a new internal handoff
from the current brief. Earlier versions retain their original values. Saved
campaign conversations are reopenable; selecting one makes no inference request.
Preparing without a product task repeats the clarification without saving a new
brief revision or handoff. Request classification normalizes whitespace, including
spaces, tabs and newlines, without rewriting supplied task wording.
Legacy comparison-brief creation rejects these working
campaigns before writing, preserving their task, handoffs and delivery restrictions.

The offline baseline preserves the supplied task wording and extracts explicitly
written numeric seconds. It asks for the product task when a bare request provides
none. It is not a general semantic brief interpreter: unsupported detail stays in
the original text/correction rather than becoming invented structured facts.
This limitation is visible beside the conversation. No real inference is installed
for this path; the existing optional real-model workflow is unchanged.

The first-use goal is a proposed opt-in request, verified output and playback start
per assigned viewer. It is not a count or an outcome. Its future instrumentation
belongs to #145/#156. This slice does not claim market demand, lift, verified scene
fit or ad delivery.

## State and authority

`CampaignIntake` admits a server-derived campaign ID through the existing
`youtube:workspace.configure` and `youtube:campaign.draft` decisions on the exact
prospective campaign, while checking the current source workspace/owner and store.
It does not infer new authority from an allowed read of the seeded campaign.
Creation ownership, revision and actor/scoped original-operation receipt commit in
one native transaction. A failed receipt rolls them all back. Same-operation replay
returns the same campaign; changed input conflicts. List and exact reopen recheck
current target access; list pagination never becomes access authority.

Additive migration 10 owns only campaign-intake command receipts. Native campaign
ownership/revisions, planner sessions/messages/jobs/turn receipts and the current
bounded runner are reused. Prior migration statements/checksums are frozen; the
retained backup/restore registry mirrors the new migration. No alternate journal,
runtime or billing ledger is introduced.

Campaign creation and the initial runner turn are separate recoverable phases.
An admitted campaign without a run exposes its original request on read, with an
explicit resume action. An unfinished run exposes its saved run ID; resuming reads
its original receipts. Reads never advance it. Material edits bind expected native
revision, conversation last-message reference and original operation. Supersession,
changed source versions and late receipts retain the existing runner fences.
Draft and assistant reply share the existing final turn transaction. Current draft
and agent authority are rechecked before commit.

This is local-only composition, using the explicit local principal and current
provisioning policy. Hosted/preview mode exposes no intake capability or route.
There is no local-authority fallback for an unsupported graph. Working briefs
cannot approve/export a package, publish a comparison or authorize setup. Legacy
package editing cannot silently change a working brief through a second writer.

## Evidence, memory and presentation

Effective Knowledge versions are pinned by the existing bounded context service.
Exact reviewed claims are copied with source/version references; imported text is
data. Application policy remains fixed. Unreviewed/retired sources stay out of new
context. A changed/retired source also stales dependent handoffs in the current read
projection without rewriting historical snapshots. The full original request and
Knowledge context remain inspectable.

Brand Knowledge, explicitly reviewed preferences, conversation and campaign
artifacts are distinct. No conversational inference silently becomes an effective
preference or project memory. Existing Knowledge review/correction/retirement is
reused. Retirement removes future context, not immutable receipts or backup bytes;
no hard-deletion promise is made. Attachments and URL fetching are unavailable.

The brief view reuses the saved transcript component. Its transcript scrolls while
the composer remains in the viewport. Brief/draft inspection is disclosed on
request; there is no permanent activity or report panel. Pending browser commands
retain the original source store, target and operation, reject known credentials,
and cannot recover into another store. Scope changes remount the view and fence
late responses. Enter submission respects IME composition.

## Acceptance and remaining gates

Native/HTTP cases cover creation/replay, restart, interrupted admission, receipt
rollback, current prospective/target authority, source retirement, stale tabs,
late-response supersession, injection, credential rejection and approval/export
denial. Browser cases cover save/reload/correction, persisted state, lost response,
wrong-store recovery, IME and desktop/390px composer geometry with long dialogue.
Use the normal full offline suite, planner client/build, architecture ratchets and
canonical release gate on the final committed head.

Direct implementation checks and self-review are not independent acceptance.
Record exact source head and executed results before handoff. Independent review,
release-specific hosted work and human merge remain separate; #56 is not closed
by this bounded local increment.
