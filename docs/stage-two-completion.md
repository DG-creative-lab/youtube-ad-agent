# Stage 2 completion · brief-led sourced video discovery

Owner: #154. Accepted base: PR #161, human-merged at
`bf4ab29c38f1951474d0fd753eabfcd10f4da457`.

## User outcome

A campaign manager asks `Find videos for this brief` in a saved campaign, without
having to supply video links. The app turns the saved product task into a visible,
editable search query, applies explicit country/language constraints, requests one
bounded YouTube search page and hydrates returned video IDs. The result is a saved,
inspectable candidate shortlist, with refresh/replay/forget and honest unavailable
state after expiry or restart. Explicit video/channel lookup remains available.

The keyless authored example exercises the same command path. Its descriptions
retain the owned rules baseline; fictional results never become live observations.
No runner, inference prompt, native schema, approval/export gate or creative/delivery
adapter is replaced.

## Reasoning, constraints and source facts

The existing qualified model may interpret the Stage 1 brief. This increment adds
an explicitly labelled task-to-query rules baseline, not another model invocation.
The manager can edit query wording in Discovery settings or ask
`Find videos: narration timing tutorial; Country: GB; Language: en`.
This preserves a usable zero-key path and lets model/query approaches be compared
later without moving source authority into a model.

Use `Country: UK; Language: English` in the brief or a correction to save canonical
GB/en scope. Later duration corrections preserve that scope. Codes and common
aliases are accepted; unsupported values ask for an explicit code. Empty discovery
overrides inherit the saved brief; `any` explicitly removes a filter for that lookup.
Missing country/language means unspecified, never an inferred viewer profile.

`regionCode` describes availability in a country, not creator or viewer residence.
`relevanceLanguage` is a relevance preference, not a guarantee that all returned
videos are in that language. Search uses `type=video`, `order=relevance`, at most ten
results and one page. Additional results are disclosed as bounded partial coverage.
The adapter validates parameters and calls only fixed official endpoints.

A reasoning model is a candidate for later query proposal. Jev/Decisions is a
candidate for bounded classification or comparison on separately permitted evidence,
not a source of verified video identities or a proven contextual-fit probability.
The retained Jev integration routes descriptions into a fixed creative taxonomy;
it does not perform arbitrary video discovery. No paid decision calls are introduced.
See the [Decisions API](https://openrouter.ai/docs/guides/features/decisions).

API metadata remains display-only. Preserve provider search order rather than inventing
local task-fit scores. The existing authored description-overlap baseline and original
chapter hints remain separate. API results are not sent to a model or classifier.
Titles/descriptions, per-video fetch times and discovery provenance are transient;
native history stores only opaque capture references plus our own query/scope plan.
A missing row does not distinguish private, deleted and inaccessible content.

The [developer policies](https://developers.google.com/youtube/terms/developer-policies)
and [branding guidance](https://developers.google.com/youtube/terms/branding-guidelines)
govern API-data use and presentation. Available live metadata carries an unmodified
linked YouTube attribution logo; fictional examples do not use it.

## Scoped search authorization and quota

Metadata configuration v1 remains supplied-source only. To enable brief-led search,
use `schema: youtube-metadata-access/v2` and add `max_searches_24h` (0–20). All other
fields and exact campaign/source-store/credential binding remain unchanged.
Zero disables new search requests. Changing configuration invalidates old bindings;
an unavailable live source never silently switches to fixtures.

The [quota documentation](https://developers.google.com/youtube/data/determine_quota_cost),
checked 7 December 2026, describes separate search and other-method buckets, with
one unit per list call. The local ledger conservatively caps all requests using
`max_units_24h` and separately caps searches using `max_searches_24h`. These are our
rolling reservations, not Google's credited usage or global project quota. Failed
and unknown dispatches remain reserved; cache hits reserve no additional request.

Run the existing `metadata-init` explicitly after adopting v2 with an older ledger.
It adds a private reservation bucket column and classifies old reservations as
metadata, preserving their count and ledger identity. Normal startup never upgrades,
recreates or resets a ledger. V1 reads still work against the old schema; search
fails closed until explicit initialization/upgrade. Native campaign schema is unchanged.

## Acceptance and qualification

- Saved brief → search → metadata → saved reference, without seed links or a model key.
- Inspect query provenance, constraints, retrieval source, original fetch time,
  bounds, exclusions and caveats in the existing on-demand artifact view.
- Correct country/language and task/duration, retain explicit constraints and stale
  dependent drafts. Refresh creates a new scoped version; replay performs no query.
- Deny absent/rotated/expired search scope, wrong campaign/store/revision, invalid
  query/options and credential-like text before dispatch. Preserve shared request
  and separate search ceilings across restart and concurrent operations.
- Retain the PR #161 memory-only API-data policy, deletion fencing, receipt phases,
  lost-response recovery, selected conversation and always-visible composer.
- Real qualification uses an owner-named project and an isolated private campaign.
  Bound it to at most eight requests, including at most two searches. Inspect the
  result locally; publish only our own sanitized workflow/check outcomes. No API
  titles, descriptions, discovered IDs, private project details or credentials go
  into Git or GitHub issue evidence.

Authored wire tests establish command behavior, not real Google access. A real
check establishes transport/workflow behavior, not scene fit, creator rights,
viewer intent, product demand or advertising lift. Independent exact-head review,
acceptance and human merge remain separate. Keep #154 open until the accepted
scope and evidence are reconciled; do not equate fixture success with live evidence.
