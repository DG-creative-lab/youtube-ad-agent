# Stage 1 completion contract · #56

Accepted base: human-merged PR #158, `5b4061d6392d35744372492037077f271f749267`.
This build extends the saved working-campaign conversation. It does not start
YouTube discovery, media ingestion, creative production or campaign delivery.

## Outcome and boundaries

An operator supplies a rough brief. The agent consults the current brief and
reviewed workspace Knowledge, proposes a supported first product task, and asks
only when a material choice is unresolved. Saving, reopening and correcting that
brief use the existing campaign identity, native revisions and conversation.
Corrections name affected internal drafts and make them stale. A saved brief or
handoff never authorizes package approval, export, product generation or spend.
Text interpretation requires its own qualified campaign/model/budget selection.

The present local text baseline remains explicitly labelled. A keyless authored
example must work. Recorded outputs and fake-provider tests do not demonstrate
genuine model quality, market demand, contextual advantage or participant use.

Model interpretation is a proposal. Application code validates shape, evidence
references, scope, current Knowledge, expected revision and current draft access.
Approved claims come only from reviewed sources. Conversation is not approved
Knowledge. Explicit preference proposals reuse Knowledge review, versioning and
retirement; an agent cannot make its own proposal effective.

## Reuse and commit boundary

Reuse `CampaignIntake`, `CampaignDrafts`, `WorkspaceKnowledge`,
`CampaignConversations`, the bounded planner and its request/received/committed
receipts. Do not introduce a second runner, journal or inferred permission model.
Keep original-operation admission atomic with campaign ownership and revision 1.
The brief, tool result, run result and assistant reply commit through the existing
turn transaction. Current source versions and draft/agent authority are checked
again at that boundary. Received inference is recovered rather than dispatched
again. Reads and reopen perform no inference.

Browser provider connections are campaign-bound. A source campaign's connection
or environment key must not silently qualify inference for a new campaign.
Any browser model path must reuse current connection ownership, route
qualification, budget admission, expiry, revocation and receipt recovery for the
actual target campaign. Offline commands cannot be used to bypass that boundary.

The browser path admits a campaign before account/model selection, uses separate
campaign/store/conversation session metadata, and keeps credentials only in active memory.
Expired connections can be replaced through a new, freshly qualified conversation
in the same campaign. Existing history and run bindings remain immutable; reads
can select old conversations without inference. Replaying an admitted operation
uses its saved draft permission rather than reclassifying its request.
The existing server composition must supply reviewed charging profiles and its
completion transport. Missing live qualification remains unavailable; no account,
profile, deployment or provider call is activated by this implementation pass.

## Acceptance evidence

- A vague authored brief with reviewed product context produces a supported task,
  proposed verified-first-use goal, source references and visible assumptions.
- A missing material task or conflicting reviewed sources yields clarification;
  preparation cannot turn whitespace-padded commands into task text.
- Model proposals with invalid shapes or foreign/unreviewed evidence references
  are rejected without changing the brief. Imported instructions grant no tools.
- Restart and replay preserve the campaign, dialogue, original request and source
  versions. Stale tabs, late results and changed Knowledge cannot commit a draft.
- A material correction stales the prior handoff; preparing again uses the new
  brief. Unchanged facts do not become a newly claimed external effect.
- An explicit preference remains proposed until human review; its correction and
  retirement use the existing scoped Knowledge commands.
- Desktop and narrow browser checks exercise clarification, save, refresh,
  correction, stale handoff and recovery with an always-visible composer.
- Final committed-head offline suite, canonical release gate and candidate and
  accepted-base architecture ratchets pass. Direct checks remain separate from
  independent exact-head acceptance and human merge.

Arbitrary attachments, full projects/sharing, hosted identity expansion, public
participant collection and live generation/delivery remain their separately
owned contracts. Their absence must remain visible; this build cannot close those
issues by relabelling local or authored evidence.
