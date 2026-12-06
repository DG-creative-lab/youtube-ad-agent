# Conversational campaign intake · #56

The keyless increment was human-merged in PR #158 at
`5b4061d6392d35744372492037077f271f749267`. The [Stage 1 completion
contract](stage-one-completion.md) adds evidence-linked interpretation through a
campaign-scoped qualified model. Admission remains in the explicit local
workspace. This does not expand hosted identity, full projects/sharing, media
ingestion, product generation or delivery. The original comparison campaign and its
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
This limitation is visible beside the conversation. **Use keyless narration
example** fills an explicit task without keys. It does not simulate general model
understanding. Reviewed product notes do not turn a bare preparation command into
a task in this text baseline.

Choose **Preparation → Campaign-scoped model** for model interpretation. Sending
the brief first admits a distinct campaign without inference. Connect and select
a qualified model for that actual campaign, then resume its saved brief request.
The same conversation supports interpretation, correction and handoff preparation
without a draft-permission toggle. The existing provider connection, route,
privacy, budget, expiry/revocation and received-receipt controls remain mandatory.
The model and budget are pinned to each conversation. **New conversation for this
campaign** provides fresh account/model qualification after connection expiry or
a deliberate model change, while retaining the same campaign and current brief.
Saved conversations remain selectable; opening history performs no inference.
New conversation identities are bound to the campaign and a fresh nonce rather
than claiming another campaign's existing or reserved conversation identity.
Credential metadata is separate per conversation; the original conversation keeps
its existing metadata namespace for compatibility. The key stays in active tab memory and clears on page lifecycle or
scope changes. Reload can read history without it; inference/recovery uses the
original connection rather than another campaign's account or an environment key.

Only a server composition with reviewed charging profiles and an explicit
completion transport can dispatch real inference. An unqualified/default
composition remains unavailable; this build does not mint live qualification or
activate a provider. Browser tests use authored metadata/responses and are not
evidence of genuine model quality. The separate `campaign-brief-v1` prompt leaves
older planner prompt pins unchanged. [Tool calling](https://openrouter.ai/docs/guides/features/tool-calling)
and [provider routing](https://openrouter.ai/docs/guides/routing/provider-selection)
remain behind the existing adapter.

Proposals cite exact request, saved-brief or reviewed Knowledge text. Application
validation checks shape and source identity/version; an exact quote does not prove
the interpretation's meaning. The interpretation, assumptions and first-use goal
stay proposed. Claims are copied only from reviewed context. Source conflict and
missing-task questions save no handoff. Identical proposals create no revision;
changed reviewed sources require a refreshed brief before another handoff.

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

This is local-workspace composition, using the explicit local principal and current
provisioning policy. Hosted/preview mode exposes no intake capability or route.
There is no local-authority fallback for an unsupported graph. Browser model
commands attach the existing request-local foreground admission to the exact
working campaign, then advance through its per-turn permission refresh boundary.
Creation receipts now also retain the preparation choice in their existing JSON;
there is no new schema migration. Earlier receipts without it remain offline.
Old admitted jobs retain their original context/catalog binding when recovered;
new brief runs use a context identity without creating a placeholder video catalog.
Operation replay also recovers its admitted draft permission and conversation from
the saved run. The Remember-prefix rule applies only to new operations. A freshly
qualified conversation never retargets an older operation to a new connection,
model, budget or permission. Historical run settings remain unchanged.
Working briefs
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
reused. An explicit “Remember …” request saves only a preference proposal;
human review in Knowledge makes its exact version effective. It cannot publish
guidance or turn preferences into observations. Retirement removes future context, not immutable receipts or backup bytes;
no hard-deletion promise is made. Attachments and URL fetching are unavailable.

The brief view reuses the saved transcript component. Its transcript scrolls while
the composer remains in the viewport. Brief/draft inspection is disclosed on
request; there is no permanent activity or report panel. Pending browser commands
retain the original source store, target and operation, reject known credentials,
and cannot recover into another store or campaign. On reload, a retained model
request selects its own conversation and credential namespace only after matching
the source workspace and the server-read campaign store binding. This takes
precedence over an older conversation URL without changing the saved command.
If its first turn never reached admission, reconnect still uses that conversation's
metadata; an already committed turn recovers without another completion or revision.
Scope changes remount the view and fence late responses. Enter submission respects
IME composition.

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
