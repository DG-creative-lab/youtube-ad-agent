# Campaign Learning review · #135

Base: human-merged #152, `d882df8194b6d9b3519a5b160ae94663d54fa27f`.
This slice exposes existing instruction-beta-v1 evidence and saved findings for
the selected authorized campaign. It adds no model, collector, statistical policy,
project sharing or automatic promotion into Knowledge.

Campaign read access and native workspace ownership govern inspection. Preparing
a draft requires current draft access and an explicit instruction-test mandate.
Keep-current and retire require current learning-management access. UI capability
flags are advisory; application commands repeat all checks inside the write unit.

The Learning view and conversation links read the same scoped projection. Reads
never capture a new snapshot, save a finding, infer or create a draft. Empty and
sparse evidence remain visible. Reuse findings are saved explicitly through the
existing campaign-results workflow before being considered for another brief.
The inspected projection identifies exact source snapshot, mature participant
counts, other cohorts, observation window, uncertainty, policy and applicability.

Migration 9 appends actor/operation-bound review decisions and their original
results. First eight migrations and historical observations remain unchanged.
Prepare uses the existing finding validator/writer in the same transaction as
the decision receipt. Keep-current changes no statistical support. Retirement
uses the existing scoped retired flag and cannot revive a predecessor. A review
token binds the displayed source, freshness, target and latest decision. Changed
evidence, correction, package or a competing decision requires refresh. Retries
of an accepted original operation recover its historical outcome without another
write, subject to current access/store checks; the UI refreshes current state.

Decisions preserve action, reason, actor, source and target references. Later
decisions require a fresh projection; a delayed older command cannot override
one. Legacy prepare/retire requests cannot acknowledge a newer decision, so they
are rejected once a decision exists for that exact finding and target package.
A refreshed Learning command carries the validated predecessor into the shared
writer. Decisions for an earlier brief do not block an unrelated new target.
Existing legacy callers remain available before that target has a decision.
The new UI uses the shared Learning command; project guidance promotion remains #58.

Lists show at most 100 recent findings/experiments with explicit truncation; exact
finding links remain scoped and inspectable. Decision histories retain all native
records and disclose the latest 50. Provider keys are checked before accepting
reason text or retaining a recovery record. Navigation and reads retain the #152
stale-response and store-incarnation safeguards.

Acceptance uses authored temporary stores through native commands and browser UI:
inspect → prepare an eligible unapproved draft or keep current → reopen the same
decision; retire without changing observations; deny stale/foreign/retired actions,
rollback failures and recover original operations after lost acknowledgements.
Desktop/narrow, keyboard, appearance and failed reads are offline checks. Deployed
revision smoke and genuine campaign/model quality remain separate under #123.
