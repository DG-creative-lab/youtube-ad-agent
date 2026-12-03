# Package approval lifecycle · #143

Base: human-merged #149 at `d93efd52ed08d5dac09ff6ef7232dc1c6a82a052`.
Donor reference: `gtm-agent-platform` `6bdf118bc69534ca1debd0d39f01f37d567ad9ad`,
`youtube/domain.py` and `adapters/sqlite/youtube.py`. Only the subject/revocation
and retry invariants are adapted; no platform actor registry or runtime is imported.

## Version and authority

New approvals use `campaign-package-approval/v2`, valid for **seven days** as
chosen by the owner. The exact campaign revision, complete package including
media fingerprints, native workspace and current approval authority generation
must still match. Expiry is inclusive: at the recorded deadline the approval is
invalid. Invalid or earlier-than-approval clocks cannot authorize an export.

`ports/drafts.py:ApprovalAuthority` supplies a trusted, locally rechecked generation
covering the relevant approval/export actors in the native scope. Its generation
must change on role/policy revocation and regrant, even when the resulting roles
look identical. It performs no remote I/O under a draft transaction. Missing or
unavailable generation evidence cannot fall back to an actor ID or allow/deny bit.

The explicit local demo supplies its fixed offline authority version. The authored
staff fixture reads its existing synthetic authority and invalidates approvals
when that authority restarts. These are fixture implementations, not live issuer
qualification. A real hosted authority needs an accepted implementation through
the same port under #36; the existing Gateplane wire contract exposes no reliable
scope-wide approval generation, and is not silently extended here. History reads
remain supported when that generation source is unavailable.

## Durable records and compatibility

Additive native migration 6 appends immutable approval generations, revocations
and optional command receipts. Existing migrations 1–5 and original
`campaign_package_approvals` rows/JSON are unchanged. Original approved snapshots
remain available through their existing history/read commands. They are historical
evidence; an unversioned legacy approval requires a fresh v2 review before a new
export. Re-approval never rewrites an earlier approver, timestamp or snapshot.

Draft storage owns the SQL, ownership constraints and record lifetime. Application
commands own exact content, current access, validity, revocation and commit decisions.
The native and retained backup/recovery migration registries remain identical.

Verified restore writes a fresh approval incarnation into its existing `RESTORED`
marker. Bootstrap binds that bounded local marker through the authority adapter,
so restoring a backup predating revocation cannot revive the copied approval or
export receipt. Native history remains byte-for-byte intact. Keep the marker with
the restored database/root; direct file copies are not the supported restore path.
A fresh explicit review can authorize the recovered package and survives ordinary
restart. A subsequent restore requires fresh review again.

## Commands

The existing local and staff HTTP command paths invoke `CampaignDrafts`:

`GET /api/campaign/package?revision=N&approval=FINGERPRINT` retains the original
snapshot projection. Add `approval_id=ID` to inspect one exact v2 generation and
its revocations, explicitly marked historical and independent of current validity.

- `POST /api/campaign/approve`: existing campaign/revision/fingerprint, with optional
  `operation_id` and `expected_approval_id`.
- `POST /api/campaign/revoke-approval`: campaign/revision/fingerprint plus exact
  `approval_id`, `operation_id` and optional reason of up to 500 characters.
- `POST /api/campaign/export`: existing reference, with optional `operation_id`
  and `approval_id` for receipt recovery and explicit approval binding.

Revocation requires current `youtube:campaign.approve`; export still requires
`youtube:campaign.export`. Neither is a model tool. Existing origin/session/CSRF
and native ownership checks apply. Package review exposes `approval_state`, the
latest approval identity, generation history and attributed revocations.

A repeated ordinary approval keeps the current valid grant. After expiry,
revocation or authority change, deliberate re-approval must name the current head
as `expected_approval_id` and use a new operation ID. An old approve request cannot
silently renew consent. A retry of a revocation targets its original grant, never
a newer approval. Reusing an operation ID with different inputs conflicts.

All exports, including saved receipt retries, validate current package/media,
permissions, generation and expiry before returning evidence. An export receipt
from an older approval cannot be retargeted to a new approval. Native write units
serialize competing review/revocation/export commands; failed final validation or
receipt persistence rolls back the entire new command.

Potentially blocking permission checks precede final consent validation. Native
facts and the local authority generation are observed before sampling expiry;
there is no trailing access check that can make that result stale. Publication
performs the same final validation before commit, rolling back provisional links
when consent expires or authority changes during a permission check.

## Neighboring workflows and limits

Planner and agent approval projections use the same validity policy on their
current transaction. A retained historical snapshot is not current approval.
Public comparison grants retain their independent expiry/revocation lifecycle;
revoking package approval does not erase viewer evidence or revoke an existing
link. Republishing/exporting still requires valid current package approval.

Package approval grants neither generation funding nor ad activation; existing
setup/provider permissions and separate effect journals remain authoritative.
Paused setup creation separates read-only provider preflight from dispatch.
Account verification and existing-campaign queries finish first; application code
then rechecks setup permission, destinations, current consent and the exact
original approval identity. A denial or preflight failure releases only that
known-unsent reservation back to validated. A mutating request with an uncertain
response stays unknown and is reconciled through its original operation, never
blindly repeated. Adapters must not hide blocking preflight reads in dispatch.
#144 adds the review/revocation/re-approval UI controls. This slice is backend
commands and offline native/HTTP verification, with no provider calls, public
participant collection, funding, deployment or live identity acceptance.
