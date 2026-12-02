# Qualified-action contract and read-only contextual ranking

2 December 2026 · [#139](https://github.com/DG-creative-lab/youtube-ad-agent/issues/139)
under the independent YouTube [backport epic #138](https://github.com/DG-creative-lab/youtube-ad-agent/issues/138).

The first backport compares the current campaign's exact comparison creative
versions with a registered catalog. It is deterministic, keyless and read-only.
It preserves the existing viewer, instruction-beta-v1 experiment, approvals,
inference journals and v7/v8/v9 planner request contracts.

## User outcome

Use the existing planner CLI `catalogs` and `rank --catalog-id ID --revision N`
against an existing store, or the authenticated local/staff endpoint
`GET /api/campaign/contextual-ranking?catalog_id=ID&revision=N`.
Both call `AgentRuntime.rank_contextual_creatives` and the same application
service. The endpoint accepts no campaign, actor, provider or permission selector.
The public viewer does not expose it. There is no new model tool or frontend
action; capability discovery identifies the command as an offline workspace read.

Each result includes all pairs from at most 200 catalog rows and one or two
current creatives, exact input/package/catalog/media identities, independent
source references and a stable tie order. The initial scorer counts text overlap
with context terms. It does not inspect video semantics, predict response,
verify advertising inventory or choose budget allocations. The four authored ad
variants are not installed as new selectable creatives by this slice.

## Ownership and currentness

`domain/contextual_ranking.py` freezes logical inputs and computes scores.
`ports/contextual_ranking.py` declares the narrow campaign-read dependency.
`application/contextual_ranking.py` reads the current campaign and scoped catalog
through existing commands/ports, captures logical media and rejects changed
revision, catalog, media or access before returning. `bootstrap/runtime.py`
supplies the native catalog storage and media adapter. No new database/schema,
effect journal, model loop or provider configuration is introduced.

Ranks are private observations at the command's read/validation cutoff, with no
execution authority. A later command must read current inputs again. Concurrent
changes reject a projection rather than silently keeping old inputs. Existing
owner checks bind campaign/client/brand/workspace; a catalog from another
campaign cannot be substituted even within one brand. `rank` never initializes
a missing CLI store. HTTP composition retains its existing staff/bootstrap
behavior independently of this read command.

## Qualified action remains specified

`contracts/qualified-demo-action-v1.json` and `domain/qualified_actions.py` define
a separate task protocol: an explicit product-task request, server-bound
assignment/job, verified playable output/digest and trusted occurrence within
30 minutes, followed by five minutes of ingestion grace. A page arrival, Generate
click, client success flag, prerecorded playback or preference is insufficient.

The pure hypothetical projection checks coherent S/F/U/N counts. A point rate
requires mature complete coverage, a complete nonempty manifest and no unknowns.
A known mature manifest with unknowns can show `[S/N,(S+U)/N]` missing-outcome
bounds. These are not credible intervals. Projection itself provides no evidence
authority or posterior update; participant support is always zero in this slice.
Late evidence requires a new snapshot/correction. Existing instruction completion
records are never relabeled or pooled with this task protocol.

The checker verifies the exact versioned specification, including field types.
Changing its semantics requires a deliberate protocol version. The first slice
installs no assignment tracker, generation adapter, participant endpoint,
live attribution, outcome collection or statistical learning from these counts.
Those remain [#141](https://github.com/DG-creative-lab/youtube-ad-agent/issues/141)
and conditional [#145](https://github.com/DG-creative-lab/youtube-ad-agent/issues/145).

## Acceptance

- Every scoped candidate/creative pair is represented and repeated unchanged
  requests return the same artifact; input identity changes with source content.
- Native rows, historical approvals and receipts remain unchanged by ranking;
  no model, classifier, generation, reporting or setup call is dispatched.
- Foreign catalogs, invalid/stale revisions, missing/changed media and lost
  current access cannot return private stale advice.
- Injected catalog text remains data; it cannot grant approval or a write.
- CLI uses an existing store and the HTTP route retains operator/staff access,
  strict query fields and public-viewer isolation.
- Contract mutations cannot weaken required success, maturity, missingness,
  deduplication or separation from instruction-beta-v1.
- Existing offline tests, architecture ratchet and canonical demo evaluations
  remain required; live quality and deployment are outside this slice.
