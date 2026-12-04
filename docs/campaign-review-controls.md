# Campaign review and safe command recovery · #144

Base: human-merged PR #150, `7c2a366abee2159ba761e6ce5cafac39137e9457`.
Donor: `gtm-agent-platform` HEAD verified at
`6bdf118bc69534ca1debd0d39f01f37d567ad9ad`; selected patterns from
`frontend/src/ConversationYouTube.tsx` and its HTTP/store boundary are adapted,
without importing the platform shell, database or runtime.

The buyer edits the campaign title, objective and placement assignments inline,
saves, inspects the complete saved package and fingerprint, then approves and
exports that same package. Placement source titles and provenance remain verified
facts; adding candidates still uses the existing placement/catalogue workflow.
Unsaved edits block campaign actions and trigger navigation/reload protection.
A conflicting external revision retains the local edits until explicit discard.
Example buttons fill the composer with Review only selected; they never send work.

Approval status, approver, seven-day expiry, revocation, deliberate re-approval,
and exact generation history use the accepted #143 commands. An export conflict
refreshes current lifecycle facts. The downloaded JSON includes the complete
inspected package plus the existing handoff/approval fields. Approval still grants
no advertising spend, generation or activation permission.

## Native state and authority

`CampaignDrafts.edit_package` is an operator command, not a model tool. Local and
staff routes delegate to it. It requires current draft/read access and native
ownership. It validates the complete placement provenance and expected revision.
Title/objective trimming and unchanged/reordered exact placements preserve the
current revision and approval. A real edit appends one new revision; it does not
rewrite old revisions, approvals, snapshots or receipts.

Migration 7 adds one random native store identity and immutable actor/scoped edit
receipts. Receipt and revision writes share the existing native write unit; a
failed final access check or receipt write rolls both back. A repeated operation
returns its original receipt, even after later edits, without replaying a write.
A reused operation with different inputs conflicts. Migrations 1–6 keep their
original checksums and the native/recovery registries retain exact parity.

`/api/mode.commandStore` is an opaque binding to native store incarnation, actor,
workspace and campaign. It is a freshness fence, not another authority registry
or permission grant. Bound review commands validate `store_id` within their own
transaction before consulting receipts. The browser also supplies
`X-Campaign-Store` on existing command transports; the local/staff/preview
boundaries reject a different store before dispatch. Existing non-browser callers
remain supported without the optional header or approval-command store field.
The new editor always requires its original store identity.

Verified restore rotates the native command identity while preserving historical
rows/receipts. Protected preview seed copies bind their identity to the trusted
invite and reset incarnation, so two invites sharing the same authored seed do
not share a command identity. Normal restart retains the original identity.
Direct database copies are not the supported restore workflow.

Retained preview snapshots are admitted through the native migration journal on
API access. An older snapshot is durably upgraded with the existing optimistic
workspace-version fence before its store identity is returned or a command can
dispatch. Concurrent losers receive a conflict; invalid migrations preserve the
original snapshot rather than replacing it with a seed. Existing drafts, approvals
and agent history are retained. Hosted agent and provider-metadata routes apply
the supplied store fence before foreground attachment or dispatch; local-only
disconnect/sign-out keep their existing revocation behavior.

## Browser recovery

Before a command is sent, the browser retains its exact body and operation ID in
session storage under `campaign-review:pending-v1`. It never stores a provider
key. Transport/server uncertainty retains the request; reload does not redispatch.
The user explicitly chooses **Recover original request**. Both the current server
identity and original body binding must match. A different store or actor blocks
recovery, even if campaign/revision/content happen to match. Discarding a local
record does not undo a completed native command.

Save, approve, export and revoke retries use their original receipts. Known command
rejections do not start a replacement. Agent conversation/run restoration also
checks the saved store binding; old unbound or different-store locators remain
blocked until the user deliberately starts a fresh conversation. Existing model,
credential, activity, conversation and viewer lifecycles retain their own controls.

## Acceptance and commands

From the repository root with installed test dependencies:

```sh
.local/hosted-venv/bin/python -B -m unittest discover -s tests -p test_campaign_review_commands.py -v
pnpm --dir web/planner test
pnpm --dir web/planner build
pnpm --dir web/planner exec playwright install chromium
pnpm --dir web/planner test:browser
```

Set `CAMPAIGN_TEST_PYTHON` when the test interpreter is elsewhere; CI uses `.venv`.
The browser fixture serves only temporary authored stores on loopback, with a
private test-only reset/clock/store-swap harness. It is not installed in production.
Chromium covers desktop/narrow keyboard editing, downloaded bytes versus the
inspected package, no-op saves, lifecycle controls, cancelled navigation/reload,
lost acknowledgements and same-origin store replacement. Native tests cover
receipt rollback, immutable history, restart, actor/store fences and verified
restore. Browser media and provider quality are not live acceptance claims.
