# Live shortlist metadata · Stage 2 continuation

This records the supplied-source increment merged in PR #161. The subsequent
[Stage 2 completion contract](stage-two-completion.md) adds brief-led bounded search
with v2 authorization and a separate search allowance. V1 keeps its original scope.

Owner: #154. Base: PR #160 human-merged at
`fc4b81f9ed8ed8b9ac0fdf9c8291dfc589871634`.

The campaign manager can retrieve public metadata for explicit videos/channels,
reopen it after a browser refresh, refresh an older shortlist, and forget the
campaign's cached live metadata. Reuse the official three-endpoint adapter,
bounded discovery, campaign artifacts and normal chat. The keyless example remains.
This is a local single-process composition; hosted/multiworker activation is separate.

## Evidence and retention decision

Live API metadata is display-only. No API-derived task-fit scores, extracted scene
times, classifier input, model context, creative generation or advertising effect.
Display original descriptions, including any original timestamp text, with the
metadata-only caveat. Provider omission never proves whether a video is private,
deleted or otherwise inaccessible.

API responses, retrieved IDs, descriptions, pagination observations and result
payloads exist only in bounded process memory, for at most a one-hour TTL. An active
server periodically purges expired data; reads also expire it. Process shutdown
loses it. HTTP responses are no-store. There is no API payload in native revisions,
operation/quota records, backups, browser storage, prompts or ordinary logs.

Native immutable artifacts retain the user-supplied request, brief identity, local
operation/input hash, configured authorization reference and an opaque capture ID.
Hydration is an authorized read from the ephemeral store, never an implicit API
request. Expired/deleted/evicted/restart-unavailable data is visibly unavailable,
not an empty successful shortlist. Refresh uses a new operation and native version;
the previous reference remains historical. Authored fixture artifacts keep their
existing owned-data behavior and admitted old commands retain their exact identity.

The [YouTube policies](https://developers.google.com/youtube/terms/developer-policies)
III.E.4 require refresh/deletion of limited public metadata within 30 days and
restrict derived uses. The shorter memory-only lifetime avoids an at-rest API-data
retention promise for a local app that may be switched off. The quota/operation
ledger stores only our own reservation/recovery facts, never API content, and must
remain durable. Lost metadata after restart is an intentional tradeoff, reported
honestly. No audited derived-use allowance is presumed.

## Scope, credentials and quota

Live composition requires an explicit private server configuration with one named
API project, server-only key file, exact source-store identity, permitted campaign
IDs, expiry within 24 hours, per-operation ceiling (at most 12) and rolling-24-hour request
allowance. No automatic use of environment keys or the retained search key. The
configured project identity is owner-attested, not externally verified by startup.
No probe is made at startup. Credential validity is established only by a separately
requested retrieval. Model-provider and metadata credentials remain independent.

Bind commands to the exact visible configuration reference. Recheck current scope,
key/configuration identity and expiry before dispatch, cache use and publication.
Changing/removing configuration or rotating a key invalidates the old binding;
old requests never silently target a new project. Reserve each actual list request
in a durable SQLite quota ledger before dispatch, including failed/unknown requests.
Cache hits use no reservation. A missing/corrupt ledger fails closed; explicit
initialization is separate from normal server start. These are conservative local
reservations, not a claim about Google's credited project usage.

## Local setup and use

Keep configuration, keys and both databases outside Git. Start the ordinary local
app, save a campaign and read its source-store identity from `/api/mode`
(`commandStore`) and campaign ID from its saved URL. The campaign's own `store_id`
is different; do not use it for `source_store_id`. Stop that server before starting
the configured composition. Key JSON must contain exactly `{"key":"YOUR_GOOGLE_API_KEY"}`
in a file with permissions `0600`. A restricted key for the named project is an
operator responsibility; no account or key provisioning happens here.

Create private configuration using current epoch seconds (`issued_at`, `expires_at`),
a fresh 32-character lowercase hex ledger identity, the existing source store and
campaign, and absolute private paths. The exact shape is:

```json
{
  "schema": "youtube-metadata-access/v1",
  "project_reference": "your-api-project",
  "source_store_id": "REPLACE_WITH_64_CHARACTER_SOURCE_STORE_ID",
  "campaign_ids": ["campaign-REPLACE_WITH_32_CHARACTER_ID"],
  "issued_at": 0,
  "expires_at": 0,
  "max_requests": 6,
  "max_units_24h": 12,
  "key_file": "/absolute/private/key.json",
  "ledger_file": "/absolute/private/metadata-ledger.sqlite3",
  "ledger_identity": "REPLACE_WITH_32_CHARACTER_HEX"
}
```

The placeholder file deliberately fails validation until replaced. Initialize the
ledger once using the existing native database (no API request), then start:

```sh
python3 scripts/placement_review.py metadata-init --draft-db /absolute/private/campaign.sqlite3 --configuration /absolute/private/metadata-config.json
python3 scripts/placement_review.py serve --draft-db /absolute/private/campaign.sqlite3 --youtube-metadata-config /absolute/private/metadata-config.json
```

Normal startup never recreates a lost ledger or resets its allowance. Preserve it
across native restores and configuration renewals for the same project. Replacing
the ledger/identity could defeat local accounting and requires an owner-led recovery
decision. This single-process setup is not a globally enforced Google project quota.
Do not run multiple server processes against these transient captures.

Reopen the saved campaign. Its heading names the metadata source; change it in
**Inspect campaign brief and drafts → Shortlist evidence source**. A configured
permitted campaign prefers live reads; other campaigns keep the authored default.
Ask `Shortlist https://youtu.be/VIDEO_ID @channel-handle`, then `Show shortlist`.
**Use keyless shortlist example** explicitly selects authored data with no API call.
Ask `Refresh shortlist` (or use the artifact button) for a new version and lookup.
Ask `Forget live metadata` to remove this campaign's cached live data locally.
Neither reload, inspection nor replay refreshes. After expiry or server restart,
the reference stays saved and metadata is unavailable until an explicit refresh.
An unavailable live request never silently falls back to an authored example.

## Phases and concurrency

Authorize current campaign/store/revision → admit original lookup in the quota
ledger → bounded reads → receive transient result → recheck current revision,
reviewed sources, grant and deletion generation → commit native opaque reference.

Received data can recover without another API query while still in memory. A saved
native reference replays without query even if its data is unavailable. An admitted
operation whose response was lost on restart reports unknown/unavailable and never
automatically redispatches; its reservations remain charged locally. Concurrent
copies of one operation cannot both dispatch. A changed request under the same ID
conflicts. A changed brief/source/permission during collection cannot commit late.

Forgetting is local, requires current campaign authority and exact store identity,
and does not delete anything on YouTube. Its idempotent receipt advances a scoped
deletion generation. It removes older live captures and query-cache partitions,
fences in-flight responses and prevents late publication. Replaying an old forget
request must not remove subsequently retrieved metadata. Retain the brief, authored
examples and immutable operation references.

## Acceptance

- Authored transport drives the real configured HTTP/browser path: explicit video,
  channel and handle resolution, bounded uploads, no ranking, saved reference,
  browser reload, new-operation refresh, forgotten/expired/restart-unavailable state.
- Neither native DB nor quota ledger nor browser storage contains API text or
  provider-discovered video IDs; credentials never reach the browser or errors.
- Wrong campaign/store/configuration, expiry, key rotation, exhausted quota and
  revoked authority reject before the relevant dispatch. Parallel operations cannot
  over-reserve the shared allowance. Failed/unknown calls are not refunded.
- Recovery before native commit reuses a received result. Recovery after native
  commit repeats neither quota use nor revision. Restart never invents a result or
  silently repeats an unknown lookup. Forget fences late results; replaying forget
  preserves later captures. Reads do not refresh or invoke models.
- Existing authored source, model sessions, approval/export boundaries, native
  history and two-artifact switching remain covered. Desktop/390px composer remains
  visible and metadata inspection stays on demand.

No real key/project is activated, live quota consumed, account connected, paid model
called, media ingested or deployment performed by implementation/fixture checks.
Any actual metadata check needs a separately named project, campaign and request
allowance. Independent exact-head acceptance and human merge remain separate.
