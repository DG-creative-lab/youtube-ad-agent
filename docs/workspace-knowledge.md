# Workspace Knowledge and run context · #134

Base: human-merged #151, `2b220510156347ac9a586e04eb92c3509789ba63`.
This bounded implementation follows the owner's authorization to build the
Knowledge/context slice with functional #133 navigation. It does not introduce
projects, sharing, uploads, URL fetching or participant measurement.

## Ownership and authority

Records belong to the existing native client/brand/workspace/installation tuple.
The selected campaign must belong to that tuple. Current campaign read access
permits inspection; current campaign draft access permits Knowledge edits and
explicit human review/retirement in this bounded workspace. This mapping adds no
membership authority or provider permission. All reads/writes recheck native
ownership. Commands bind the current actor/store and original operation identity.

Notes, claims, writing guidance, explicit preferences and URL references are
versioned data. Every save is proposed; a person explicitly reviews the exact
version before it becomes effective. Editing effective content withdraws it from
new run context until reviewed again. Retirement is terminal for that record.
Agent proposals cannot review themselves. A preference supplies no outcome counts.
URL references are stored references, with no claim of fetched/verified content.

## Persistence and recovery

Additive migration 8 appends Knowledge versions and scoped command receipts;
migrations 1–7 and historical rows stay unchanged. Native transactions commit a
version and receipt together. Expected versions fence concurrent edits. Replays
return the original result; changed inputs with the same operation conflict.
Preview admission uses its existing migration/checkpoint fence before serving API
commands. Verified restore keeps the existing store-incarnation protections.

## Context and presentation

New simulated and planner-v10 runs freeze a bounded set of effective source
versions in the existing job snapshot, in the same transaction as run creation.
The prompt receives them as data within a 6 KB nested-JSON source budget.
Omitted/unreviewed/retired material is counted explicitly, with exact excluded
versions inspectable in the conversation. Provider requests carry omission counts
and avoid repeating the same Knowledge body in tool history. Changed effective sources invalidate further work on an unfinished
run; its historical context remains inspectable. New requests use current reviewed
versions. Legacy v7–v9 bodies and receipts keep their historical semantics.

Knowledge commands on the selected local graph acquire command-bound permits
before opening a native unit and validate them again at commit. Agent proposals
share the step/reply transaction. The retained hosted graph uses its existing
current authority and native transaction; it does not inherit local bypasses.

The navigation remains one campaign agent: New request, Campaign, Knowledge base,
then saved conversations and account controls with light/dark/system appearance.
The sidebar can collapse without changing the conversation or starting inference. Knowledge has a real
list, add/edit form, exact-version review, retirement and history. Learning's
destination follows #135; project lists/sharing remain #55.

The editor checks known credentials before accepting input and before serializing
recovery data. Rejected values are cleared from the form. Entering a new editing
context fences earlier inspection responses, preserving both edits and their target.

Acceptance: add → save proposal → review → request campaign work → inspect exact
context → revise/review source → new request uses the new version; old context
survives reload. Test wrong owners, missing access, stale versions, receipt faults,
concurrent writes, restore, source retirement, injected text and browser recovery.
