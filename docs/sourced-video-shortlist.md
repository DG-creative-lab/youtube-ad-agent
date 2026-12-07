# Saved brief to sourced video shortlist · first Stage 2 increment

This records the authored increment merged in PR #160. The subsequent optional
[live metadata contract](live-shortlist-metadata.md) extends it with scoped reads
and transient hydration. The source-policy restrictions below still govern the
authored permanent-payload path; live API artifacts save only opaque references.

Owner: #154. Base: human-merged PR #159, `30523dedc3e571aaa1a88f074f81716d686bd8c2`.

The campaign manager asks for a shortlist in the saved brief conversation. Resolve
explicit video links, channel IDs/links and handles; retrieve bounded metadata and
channel uploads; save an internal artifact; reopen it and correct the brief so its
dependent shortlist becomes stale. The first end-to-end composition is keyless and
uses explicitly authored metadata. It must never imply those are live observations.

## Decision and responsibility

- Reuse campaign ownership, exact store/revision checks, native versioned snapshots,
  retained-request recovery and the existing chat/composer. A shortlist is a versioned
  preparation artifact, not placements, an approval, a new campaign or another journal.
- One application command owns preparation for the browser and future typed tools.
  Reads and internal preparation need no provider key or permission-mode hunt.
  The existing inference prompt/run bindings remain unchanged.
- A typed metadata port owns resource reads. The adapter uses only `videos.list`,
  `channels.list` and `playlistItems.list`; it never follows supplied URLs. The domain
  resolves syntax, bounds discovery and reports uncertainty. Handles are provider-
  resolved, not inferred from channel names. Ambiguous custom/legacy URLs abstain.
- A scoped, bounded memory cache has explicit freshness and source partitioning.
  Requests have aggregate page, result, quota and wall-time ceilings. Partial results,
  omissions, access denial, provider failure and unsupported inputs stay visible.
- Reuse the deterministic description-overlap baseline only for independently
  permitted authored text. Public API metadata cannot enter that classifier or the
  immutable campaign journal. Chapter hints are unverified description evidence.

## Source and retention boundary

The browser composition admits authored fixture metadata only. The official API
adapter is exercised using an injected transport, without a real key or API call.
It is not activated by an environment key, the retained search mode, imported prose,
model output or user-supplied source labels. Application persistence rejects a live
API source before dispatch. This is the first usable increment of #154, not closure
of its live discovery acceptance.

Before live ingestion, accept explicit API-project/quota ownership and erasable
metadata storage, refresh/deletion, presentation and backup policy. Public metadata
must not be copied into permanent immutable receipts or relabelled as licensed text.
YouTube's [developer policies](https://developers.google.com/youtube/terms/developer-policies)
III.E.4 restrict derived uses and require refresh/deletion of limited public metadata
within 30 days. Source permission and any applicable audited exception must be
established before classification of API data. A label alone does not confer rights.

Official interfaces checked 7 December 2026:
[videos.list](https://developers.google.com/youtube/data/reference/rest/v3/videos/list),
[channels.list](https://developers.google.com/youtube/data/reference/rest/v3/channels/list),
[playlistItems.list](https://developers.google.com/youtube/data/reference/rest/v3/playlistItems/list).
[Quota costs](https://developers.google.com/youtube/data/determine_quota_cost)
are one unit for each of these list operations; cache hits dispatch no API call.

## Contract and acceptance

Command identity includes actor/current campaign scope, native store, expected
campaign revision, request text and operation ID. A replay returns the saved
artifact with no new lookup or revision. Different input under that operation ID
conflicts. Check current read/draft authority before lookup and again inside the
final write; reject a changed revision or revoked authority without committing.
Snapshot, artifact and receipt identity are saved atomically in native revisions.

The artifact pins the brief revision/fingerprint, exact requested sources, canonical
IDs, metadata/source references, fetch times, cache hits, request/page/quota coverage,
inclusions, exclusions and caveats. Empty or partial results cannot become complete
evidence. A missing returned row does not distinguish private from deleted. A brief
correction stales the artifact; preparing the same handoff does not replace it.

The keyless narration example covers duplicate video links, a channel handle and
uploads, metadata-only relevance and a missing video. The browser must save/reload,
inspect on request, recover a lost response without repeating work, and retain a
visible composer at desktop and 390px. Native tests additionally cover source policy,
scope, stale revision, denial/rollback, expiry/cache, pagination/quota/time limits,
omissions, empty channels and unsupported URLs. The API adapter is tested at its
real transport boundary with authored responses and sanitized errors.

No media/caption ingestion, comments, viewer profiles, paid model calls, account
connection, creative generation, ad delivery, spend, deployment or runner migration.
No scene, interruption, viewer-intent, inventory, quality or lift claim follows
from this metadata rehearsal. Independent acceptance and human merge remain separate.
