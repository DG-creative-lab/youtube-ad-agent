# YouTube improvements to recover from the platform

2 December 2026 · Frozen source comparison and subsequent implementation map.

The initial investigation below is retained against its named baselines. The
checkout has since been reconciled onto `feature/qualified-actions-contextual-ranking`
from YouTube main `2d4e60d`. [#139](https://github.com/DG-creative-lab/youtube-ad-agent/issues/139)
implements YB-01 and the smallest rules-only YB-02 through the
[qualified-action/ranking contract](contextual-ranking.md). It was human-merged in PR #146 at `fce07a43c50839e6fd568fc9226ad393ee4609bd`.
Issue #140 was human-merged in PR #147 at
`13eda8e298bfc7ad7be109e259a1366d1e31cfd6`. Issue #141 was human-merged in PR #148
at `557c683c05457fe8e9f4ee7ce0bb8e4e6c38cf6e` with the
[private trusted-task rehearsal](trusted-task-measurement.md). Issue #142 was
human-merged in #149 at `d93efd52ed08d5dac09ff6ef7232dc1c6a82a052` and adds
[offline contextual model evaluation](contextual-model-evaluation.md),
reusing native foreground admission and receipts. Genuine ranking quality is
unmeasured and no live ranking command is installed.
Issue #143 adds the [native package approval lifecycle](package-approval-lifecycle.md)
with owner-selected seven-day validity and a trusted generation port. #144 owns
its later review UI. Real hosted authority integration remains separate under #36.
Production allocation, real generation and participant collection remain uninstalled.

| Package | Tracker | Dependency |
| --- | --- | --- |
| YB-01/YB-02 | [#139](https://github.com/DG-creative-lab/youtube-ad-agent/issues/139) | Current standalone base |
| YB-03 | [#140](https://github.com/DG-creative-lab/youtube-ad-agent/issues/140) | Accepted #139 |
| YB-04 | [#141](https://github.com/DG-creative-lab/youtube-ad-agent/issues/141) | Accepted #139 |
| YB-05 | [#142](https://github.com/DG-creative-lab/youtube-ad-agent/issues/142) | Accepted #139 |
| YB-06 | [#143](https://github.com/DG-creative-lab/youtube-ad-agent/issues/143) | Independent approval/version design |
| YB-07 | [#144](https://github.com/DG-creative-lab/youtube-ad-agent/issues/144) | Approval controls follow #143 |
| YB-08 | [#145](https://github.com/DG-creative-lab/youtube-ad-agent/issues/145) | #141 and accepted funding design; unmerged donor |

**Keep `youtube-ad-agent` independent and adapt a small set of YouTube-specific improvements from `gtm-agent-platform`.** The useful additions are contextual creative ranking, independent allocation evaluation, trusted product-task measurement, and stronger approval/recovery patterns. The platform's narrower authored preparation flow should not replace the standalone product's existing runtime, viewer, reporting or instruction learning.

## Exact comparison

| Source | Frozen revision | Treatment |
| --- | --- | --- |
| YouTube GitHub `main` | [`2d4e60d4027217edada6c93153d02cc0aa17cc75`](https://github.com/DG-creative-lab/youtube-ad-agent/tree/2d4e60d4027217edada6c93153d02cc0aa17cc75) | The target capability baseline for every recommendation below |
| Platform GitHub `main` | [`6bdf118bc69534ca1debd0d39f01f37d567ad9ad`](https://github.com/DG-creative-lab/gtm-agent-platform/tree/6bdf118bc69534ca1debd0d39f01f37d567ad9ad) | Merged donor implementation |
| Platform `feature/133-demo-provider-admission` | [`ee58b7c6934873bdd6847330c1701ccd8c38a223`](https://github.com/DG-creative-lab/gtm-agent-platform/tree/ee58b7c6934873bdd6847330c1701ccd8c38a223) | Explicitly unmerged donor candidate; separately inspected and tested |
| Original local YouTube checkout | `1c8676e753ac7451746b0b34db5b9d0b59f1b370` | Behind current YouTube `main` by 164 reachable commits; 235 paths differ. Its unrelated working changes were preserved. |

Separate temporary copies were used for inspection and tests. The original checkout was not pulled, switched, reset or rewritten. This is a semantic source-code comparison: module layouts, state models and runtime contracts differ, so a whole platform commit is generally not a safe backport unit.

The reviewed surface includes the platform's entire `src/acquisition/youtube` module, its SQLite/fixture/input adapters, preparation/ranking workflows, YouTube HTTP and workspace integration, React YouTube panel, decision contracts, evaluation commands, measurement rehearsal and focused tests. Shared infrastructure was followed where these paths depend on it. Postal, email, calls, commerce and general platform product behavior are outside the transfer scope.

The earlier combined platform map is superseded by the independent-product decision.
Its original local bytes, the old factory planning files and tracked edit were
preserved in `.local/reconciliation-2026-12-02` and a named Git stash. Accepted
main's newer planning files were retained. The existing `.pnpm-store` stayed in place.

## What is genuinely additional

| Area | Current standalone YouTube code | Platform YouTube code | Decision |
| --- | --- | --- | --- |
| Campaign preparation | Model-led loop, catalog classification, persistent conversations, explicit draft permissions | Smaller authored keyword/context preparation on the platform runtime | Keep standalone implementation |
| Package approval/export | Exact revision/content approval, history, current checks and manual handoff | Explicit approval revocation, 24-hour expiry and actor-generation-bound review subjects | Adapt the lifecycle additions |
| Search and reporting | YouTube search, permitted independent catalogs, Google Ads sandbox and reporting adapters | Four fictional placement records; no equivalent complete live integration | Preserve standalone capabilities |
| Creative assets | Four authored ads plus five refreshed comparison clips | Copies of those same assets, plus relocation/provenance manifests | No media-content backport |
| Contextual creative ranking | Catalog classification into contexts, without the donor's scored placement/creative-cell recommendation layer | Exact candidate-cell identity, rules/recorded-model relevance scores and read-only recommendation artifact | Worth adapting |
| Allocation evaluation | Bayesian instruction-wording policy and its existing comparison | Separate contextual allocation simulator, independent relevance labels, budget constraints and known-truth oracle | Bring over as a research/evaluation capability |
| Model evaluation | Existing 20-task live campaign benchmark and foreground inference ledger | Specialized contextual-ranking request/parser/evaluator | Extend the existing benchmark and ledger |
| Viewer measurement | Real local comparison events and instruction assignments/cohorts | Private server-bound generated-task rehearsal; no public participant tracker | Add a separate task protocol; retain comparison events |
| Generation effects | Developer asset-authoring command; runtime generation is not installed | Unmerged owner-funded ElevenLabs demo-task adapter | Conditional later port after admission/measurement design |
| Hosting/access | Standalone preview, access ports and preserved native state | Shared platform runtime/access/database dependencies; YouTube remains bounded local authored workflow | Do not import the platform shell or assume hosted readiness |

## Recommended transfer map

**P0** establishes semantics before effects. **P1** is worthwhile implementation work. **P2** is a later extension. These priorities do not authorize live provider calls, participant collection or advertising spend.

### YB-01 Define a separate qualified-action contract

**Recommendation: P0, adapt the contract and its checker.**

The donor distinguishes a requested product task with a server-verified playable result from a page arrival, Generate click, prerecorded playback or stated preference. It explicitly models successes, verified non-successes, unknown outcomes and the complete assigned population. That is a useful foundation for measuring whether the campaign leads to someone trying the product.

**Donor:** `config/youtube-decision-contract-v1.json`, `scripts/check_youtube_decision_contract.py`, `tests/test_youtube_decision_contract.py`, and the rules in [`youtube/measurement.py`][p-measurement]. The precise frozen handoff is explained in [`youtube-data-reward-contract.md`][p-reward].

**Target:** add a new versioned contract beside `campaign_agent/contracts`; put its pure outcome rules in a new domain module. Extend the existing [`domain/measurement.py`][y-measurement] capability projection with an unavailable/planned qualified-action capability until the corresponding commands actually exist.

**Preserve:** the original instruction experiment's completion definition, prior, utility, observation window, findings and historical snapshots. A comparison completion must never be renamed a trial signup or generated-task success. The donor's 30-minute window plus five-minute grace is a proposed task protocol, not a replacement for every experiment.

**Acceptance:** proxy clicks/playback cannot count as task success; immature/unknown outcomes cannot enter a point rate or posterior; a complete manifest with unknowns may expose explicitly labeled missing-outcome bounds. Retain protocol, scope, content and cutoff identities. The first port remains offline and adds no participant endpoint.

The donor's targeting feasibility material is useful as a capability/evidence register. Its late-November provider research needs current verification before any future live decision; it does not override the standalone adapter's own account-bound validation and read-back. In particular, the standalone Google adapter already uses v26 and ad-group surface controls, so this is not a new API client to import.

### YB-02 Add contextual creative ranking and an inspectable proposal

**Recommendation: P1, adapt the domain logic and a narrow application service. This is the strongest immediately useful product addition.**

The donor compares exact placement/creative pairs rather than only assigning a video to an editing/audiobook context. A cell binds candidate text, placement, creative version, asset digest, scope and input snapshot. The ranking carries a bounded score and explanation per cell. A separate recommendation rechecks the native campaign and candidate source before returning.

**Donor:** [`youtube/decisioning.py:35`][p-freeze], [`youtube/ranking.py`][p-ranking], [`youtube/recommendations.py`][p-recommendations], `adapters/youtube_decision_inputs.py` and `tests/test_youtube_contextual.py`.

**Target:** a new pure contextual-ranking domain module and a new application recommendation service. Read permitted candidates through the existing catalog ports and exact creative/media references through existing asset boundaries. Compose it in `campaign_agent/bootstrap`; expose it through the existing capability/command path. Possible new filenames are design suggestions, not installed modules.

Start with rules and an explicit recorded/offline mode. Keep a scored recommendation distinct from a placement draft, package approval or spend authorization. Show the exact compared candidates, provenance, limitations and revision. A relevance score is not a conversion probability.

**Adaptation required:** the donor accepts authored synthetic inputs, two fixed contexts, fixed bundled paths and at most 64 cells. Its input adapter assigns synthetic costs to ad variants. Those costs must never become real media quotes. Translate its `organization/profile` identity to the target's `client/brand/campaign` scope. Expand source types only through a separately defined permission/freshness contract; do not just remove the synthetic-only checks.

**Acceptance:** unknown/duplicate/foreign cell scores are rejected; every supplied candidate is represented; changed campaign/media/catalog inputs fence the result; no provider write or draft is caused by a recommendation read. Ambiguity and unavailable sources remain visible.

### YB-03 Recover the contextual benchmark and allocation simulator

**Recommendation: P1 for evaluation; keep allocation policies experimental.**

The donor adds independent relevance grading, known-truth response/traffic simulations, cost/exploration constraints, exact continuation after partial calls and an oracle that can choose to spend nothing. These are valuable ways to challenge contextual recommendations before connecting them to real advertising.

**Donor:** [`decisioning.py:136`][p-history], [`decisioning.py:203`][p-beliefs], [`decisioning.py:252`][p-allocate], [`scripts/evaluate_youtube_contextual.py`][p-benchmark], `config/youtube-contextual-benchmark-v2.json` and `tests/test_youtube_contextual.py`.

**Target:** a dedicated contextual evaluation command and versioned fixtures beside the existing `scripts/compare_instruction_policies.py` and demo-release evaluation. Keep contextual allocation and instruction-wording evaluation as separately named protocols with different evidence and objectives.

The reviewed version is **v2**. It fixes selective partial-traffic estimation and resampling after interrupted/repeated calls. If extracting the allocator, include those corrections and regression cases together. Do not port the earlier v1 sampler or adapt its receipts as though they had v2 semantics.

**Reproduced result:** the current 576-trial run passed its engineering checks, attempted zero network calls and retained the rules baseline. In the stationary scenario, mean expected utility was **19,514.375 synthetic pence for rules versus 14,225 for Bayesian allocation**, with zero constraint violations. These are authored simulation tradeoffs, not revenue or real campaign returns. The authored model-response fixture is not evidence of LLM quality.

**Acceptance:** separate expected and realized utility; preserve unseen task labels outside candidate inputs; include drift, sparse/delayed reports, tracking gaps, missing prices and negative utility. Missing reports do not refund simulated spend. Split-call/reordered/duplicate history must not restart sampling or improve its budget. A new candidate only replaces a baseline on predeclared evaluation evidence.

The stateless donor accepts explicitly authored allocation histories. A production consumer would need trusted issued-allocation storage and atomic budget reservation. Caller-submitted histories or model-supplied hashes cannot authorize spending.

### YB-04 Add a trusted generated-task measurement foundation

**Recommendation: P1 backend work after YB-01; a separate, initially private rehearsal.**

This is the largest substantive addition. The donor creates a server-bound link, assignment, one requested job, provider observation and immutable outcome snapshot. It records dispatch before effects, leaves interrupted requests unknown, and reconciles by observing the original job rather than repeating generation.

**Donor:** [`youtube/measurement.py`][p-measurement], [`measurement_application.py`][p-measurement-app], `measurement_ports.py`, [`adapters/sqlite/youtube_measurement.py`][p-measurement-store], `adapters/demo_task_fixture.py`, `scripts/rehearse_youtube_measurement.py` and `tests/test_youtube_measurement.py`.

**Target:** retain the current viewer and instruction-test owners. Introduce separate task-measurement domain values, provider/verifier ports, application commands and native storage adapters. Scope every record through the existing target ownership model. Use an explicit bootstrap path for the fake-provider rehearsal.

Carry these behaviors together:

- One server-issued assignment per scoped arrival identity; one job per assignment even when request keys change. A visit is not a unique person.
- Exact campaign/input/creative/task/reward binding, current authorization, expiry/revocation and rechecks before dispatch.
- Initial and resolving-result capacity reserved before a task can cause an external effect.
- Bounded playable-output verification; malformed output remains unknown.
- Provider-account receipt uniqueness so one receipt cannot support different jobs or tenants.
- Complete closed cell/day membership, server-time maturity, clock-regression fencing and explicit correction snapshots for late observations.
- No automatic redispatch after an uncertain result, a restart or missing acknowledgement.

**Important adaptation:** the donor stores measurement rows as namespaced JSON inside its existing `youtube_requests` table and calls native store internals. Its bounded scans are intentionally limited to a local rehearsal. Copying that storage implementation would bypass the target's typed-port architecture and create a second ownership model. Preserve the behavior through a new target-owned storage contract instead.

**Reproduced rehearsal:** `S=1,F=1,U=1,N=3` produced no point rate and bounds of 1/3 to 2/3. Observation-only recovery produced an explicit corrected snapshot `S=2,F=1,U=0,N=3`; fresh-process inspection matched, with zero repeat generation submissions. All evidence was rehearsal data and participant support stayed zero.

**Acceptance:** port the donor's restart, concurrent job, cross-tenant receipt, capacity, stale source, clock, malformed output and correction scenarios against real temporary target SQLite. A public/browser route must never accept a claimed success, caller-selected participant provenance or a raw output attestation. Public collection needs a later identity, coverage and retention design.

### YB-05 Extend the existing model benchmark with contextual-ranking tasks

**Recommendation: P2 after the recommendation service; adapt the evaluator rather than import a second runtime.**

**Donor:** [`youtube/ranking.py`][p-ranking], [`workflows/youtube_ranking.py`][p-ranking-workflow], [`scripts/evaluate_youtube_model_ranking.py`][p-model-eval] and `tests/test_youtube_model_ranking.py`.

**Target:** extend the existing [`evaluate_live_capability.py`][y-live-eval], grading support and foreground inference ledger with a separately versioned ranking corpus/request/parser. Preserve existing campaign tasks and model prompt compatibility. New tools/context require an intentional prompt version; historical v7/v8/v9 requests and recovered receipts cannot be rerendered with new bytes.

Useful evaluator behavior includes exact frozen request/candidate identity, separate development/held-out grades, expected labels and prices withheld from model inputs, requested/resolved model and provider provenance, known/unknown billing, whole-batch stopping after execution errors and suppression of aggregate scores for incomplete samples.

The donor additionally records source validation around each case and a final validation task. Interrupted/reclaimed intervals remain unverified even when a paid reply exists. This is a useful evidence-integrity pattern; adapt it to the target's current lifecycle rather than importing the platform's lease/runtime tables.

**Acceptance:** a structurally valid but poor ranking receives a low semantic grade; it is not relabeled as an infrastructure failure. Unknown billing or execution errors stop later calls. A stored receipt stays inspectable without another call. Mismatched source/task/model/settings cannot become a comparable passing report. No genuine model calls were made for this review.

### YB-06 Add explicit approval revocation and deliberate expiry policy

**Recommendation: P1 for revocation/current subject checks. The owner selected seven-day v2 validity on 3 December; see the [native contract](package-approval-lifecycle.md).**

The donor has append-only revocations and approvals bound to content, delivery and current operator/reviewer generations. Export checks current content, expiry and revocation **before** returning a previous command receipt. This prevents replay history from substituting for current authorization.

**Donor:** [`youtube/domain.py:107`][p-review], [`adapters/sqlite/youtube.py:198`][p-approval-read], [`adapters/sqlite/youtube.py:369`][p-approval-command], and `tests/test_youtube_flow.py`.

**Target:** extend the existing [`application/campaigns.py`][y-campaigns], draft-storage ports/adapters and approval history UI. Package/content changes and current export permissions are already checked; the new work is an explicit approval lifecycle, not replacing those checks. Public link expiry/revocation already exists separately in `publications.py`.

The donor hard-codes 24-hour approval validity and platform actor generations. Those are policy choices. Bind any new approval version to the target's accepted access contract and choose validity suited to campaign review. Preserve historical approval snapshots and reads. Do not silently rewrite or retrospectively reinterpret old records. Approval to export a manual package must not expand into advertising activation or generation funding.

**Acceptance:** revoked/expired or changed-authority approvals cannot authorize a new export or replay; changed media/delivery cannot retain approval. Revocation is attributable and idempotent. Historical content remains inspectable. Existing unrevoked supported flows continue to work.

### YB-07 Recover selected review and retry UX patterns

**Recommendation: P2, selective adaptation to the existing workspace.**

The donor panel has inline title/objective/placement editing, a no-op save that does not create an artificial revision, exact reviewed-payload inspection and visible revocation. Its API/client also binds pending commands to an application-store identity so restarting the same origin against a different root cannot retarget an old operation.

**Donor:** [`frontend/src/ConversationYouTube.tsx`][p-panel], [`youtube.py:134`][p-store-id], and [`workspace_server.py:310`][p-http-binding].

**Target:** adapt only the useful controls into `web/planner/src/main.tsx` or focused components, using existing campaign commands. Read-only inspection, unsaved-change warnings, explicit draft/approval state and no-op save semantics are useful independently of the donor's navigation.

The target already has persistent chat, detailed evidence, a capability panel, model connection controls, activity reporting and recovery behavior. Preserve those. Do not copy the platform's conversation shell, channel router or postal fallback. Store-identity binding becomes particularly relevant when adding persisted pending draft/approval commands; validate existing preview/session scope handling before adding another identity field.

**Acceptance:** the UI approves the exact displayed subject, blocks approval/export while edits are unsaved, preserves recoverable original requests and cannot turn an example button into write permission. Browser checks should inspect exported bytes and persisted state, not only screenshots.

### YB-08 Preserve the unmerged owner-funded demo-provider candidate

**Recommendation: conditional P2. Recover the work as a reviewed port after YB-04, not as a live-ready feature.**

The inspected branch is **not contained in platform `main`**. Its three commits are `fdc6186` (provider rehearsal), `0be35e1` (pinned WAV sample-rate checks) and `ee58b7c` (CI coverage). Include the correction when considering the feature.

**Donor branch:** [`youtube/demo_admission.py`][b-admission], [`adapters/elevenlabs_demo.py`][b-provider], `adapters/local_demo_funding.py`, the branch versions of measurement application/storage/ports, `scripts/rehearse_youtube_demo_provider.py` and `tests/test_youtube_demo_provider.py`.

**Target:** a separate task-generation port and adapter, explicit owner connection/funding authority, bounded admission ledger and private result storage. Reuse the target's authority and effect-journal conventions. This is an end-user-requested product sample, distinct from the developer's bundled-ad authoring script or general creative-production tooling.

Useful behavior includes account preflight, owner/connection generation binding, pre-dispatch input/request reservations, key containment, no credential-following redirects, request hashing, private captured reply recovery and exact decoded sample-rate verification. A successful request with unverified audio stays unknown. No browser visitor should need or receive the owner's key.

**Limits:** request/text-volume ceilings are not monetary caps. The branch is pinned to one ElevenLabs recipe and locally captured WAV output; it installs no public generation screen, participant endpoint, shared asset delivery or real hosted funding connection. Its local owner adapter is not proof of real membership. Live entitlement, audio quality, billing and provider behavior remain unverified. Do not connect it to paid/public work until those contracts and a monetary-spend policy exist.

**Reproduced evidence:** all 28 provider-focused tests passed across the initial run and local redirect-test rerun. The authored HTTP rehearsal recovered a captured result in a fresh process with zero repeat submissions. Its corrected cohort still contained one unknown outcome and correctly had no complete rate. These were test tones and fake HTTP replies, with zero genuine generation or participant support.

## What should stay in the standalone YouTube product

| Retain | Why the donor is not a replacement |
| --- | --- |
| Existing agent/model tool loop and scoped conversations | Donor preparation is an authored task, not the same model-led workflow |
| YouTube search and permitted-catalog import/classification | Donor native inventory is four fictional records |
| Exact package fingerprints and historical approvals | Native schemas/identities differ; imported approvals cannot become current permission |
| Comparison viewer, tagged activity, randomized instruction tests and learning findings | Donor playback previews collect no events; its generated-task rehearsal does not replace the existing protocol |
| Google Ads setup/read-back and reporting | Donor feasibility work is not an account-verified connector |
| Existing BYOK/model catalog, foreground request reservations and diagnostics | A second model ledger/connection surface would create competing admission/recovery rules |
| Current typed ports, composition roots and architecture ratchet | Donor `acquisition` modules and shared platform runtime are not the target's dependency model |
| Existing authored ads and comparison media | All rendered content checked here already matches the donor's copies |

Media comparison was performed by SHA-256: all four ad MP4s, their four VTTs, two scene images, `copy.json` and `image-prompts.json` matched. All five comparison media files matched. README/checksum differences reflect relocation/documentation; donor-only provenance manifests reference the YouTube source. Preserve current source IDs and pairing manifests rather than copying the platform's new v2 IDs back.

## Deliberate exclusions

- The multichannel navigation, cross-channel router, generic platform campaign/review schema, postal/email/call workflows, CRM/outcome systems and commerce scope.
- Platform database migration numbers 26/28, shared `youtube_requests` storage layout, platform actor tables and generic worker/scheduler implementation.
- Tester-access integration as a supposed hosted YouTube solution: the YouTube paths inspected here still have their own local/authored limits.
- Duplicated media, model connections, capability discovery, architecture-check infrastructure and general campaign evaluation that the standalone repository already has.
- Enabling the Bayesian contextual allocator in production. The reproduced evidence does not support its promotion.
- Treating prerecorded comparison success, fixture outcomes, model scores or rehearsal jobs as real acquisition conversion evidence.
- Automatic transfer of platform customer data, approvals, credentials, pending jobs or historical outcomes. A code port does not require importing a platform store.

## Integration order

```mermaid
flowchart TD
    A["Reconcile local work with current YouTube main in an isolated implementation branch"]
    A --> B["YB-01: separate reward and source contracts"]
    B --> C["YB-02: read-only contextual ranking/proposals"]
    C --> D["YB-03: contextual benchmark and experimental allocation"]
    C --> E["YB-05: ranking tasks in existing model evaluation"]
    B --> F["YB-04: private trusted task-measurement rehearsal"]
    F --> G["YB-08: separately reviewed owner-funded provider adapter"]
    A --> H["YB-06: approval lifecycle hardening"]
    H --> I["YB-07: selected review/retry controls"]
```

The first implementation slice should be **YB-01 plus the smallest read-only YB-02 recommendation**, retaining a rules baseline and exact source/creative references. This produces something useful to inspect without paid generation, a new worker runtime or changes to campaign approvals. Follow with YB-03 before trusting any adaptive allocation.

YB-06 can be delivered independently once its approval/version compatibility is designed. YB-04 and YB-08 are larger new effect/evidence boundaries; do not make them prerequisites for the basic standalone campaign planner.

Implementation should start from current accepted YouTube `main` after explicitly reconciling the older local branch and preserving its uncommitted files. Use a `feature/...` or `fix/...` branch. The review did not perform that reconciliation or create a PR.

## Compatibility and acceptance obligations

1. **One command path:** UI, CLI and agent tools call target-owned commands; no `acquisition` imports, sibling-checkout dependency or alternate authority path.
2. **One owner per fact/effect:** current access, package approval, generation funding, model billing and measurement provenance remain distinct. Advisory scores cannot grant any of them.
3. **Historical preservation:** existing package/approval JSON, prompt pins, inference receipts, viewer events, instruction experiments and findings remain interpretable and unchanged.
4. **Native scope translation:** donor organization/profile must be mapped deliberately to client/brand/campaign, including provider-account receipt uniqueness and correction ownership.
5. **Truthful modes:** authored ranking, real inference, fake/provider rehearsal, participant outcomes and Google delivery are separately labeled and never pooled implicitly.
6. **Failure semantics:** repeated starts/commands do not duplicate effects; current access and revisions are checked at acceptance; unknown outcomes require observation/reconciliation, not a new paid request.
7. **Meaningful tests:** transplant the donor's observable scenarios to target commands and native temporary storage. Reuse existing target tests for unchanged boundaries rather than copying a second suite that only exercises donor mocks.
8. **Operations remain explicit:** a local replay test is not hosted readiness. Public collection, retention, provider quotas and actual account capabilities need their own verified composition.

## Verification performed for this comparison

| Check | Result and limits |
| --- | --- |
| Current YouTube full offline suite | **556 tests passed** in 141.795 seconds using Python 3.14.3 and the existing hosted test environment |
| Platform YouTube-focused suite | **135 tests passed across the run and rerun**: 127 passed initially; eight local HTTP tests were sandbox-blocked at loopback binding and passed when rerun with local-server access |
| Unmerged provider-focused suite | **28 tests passed across the run and rerun**: 27 passed initially; the one local redirect test passed after loopback access was allowed |
| Current YouTube architecture | Passed against preceding accepted main `8250e1f4f4ce2150d911a8231cc03bd31c2cab8b`; 23 existing tracked dependency-debt edges remain |
| Platform architecture | Passed; 267 classified modules, zero explicit temporary exceptions |
| Current contextual benchmark | **576 trials**, passed, zero network attempts/provider effects/model calls; rules retained |
| Measurement CLI rehearsal | Passed; unknown outcome withheld the rate, explicit correction/restart matched, zero recovery submissions |
| Provider CLI rehearsal | Passed with authored HTTP/test tones; fresh-process recovery and zero resubmission, no genuine generation |
| Media | Matching rendered bytes established as described above |

Both main test runs emitted SQLite `ResourceWarning` messages for unclosed connections. The assertions passed, but these runs are not warning-clean; connection-lifecycle cleanup remains a separate existing concern. No browser/TypeScript build was run because this review changed no application UI. The platform's full non-YouTube suite was intentionally not run. No live model, ad, generation or customer service was called.

The accompanying [source inventory](youtube-backport-inventory.json) pins donor/target files by hash, package membership, comparison scope and verification summary. Future implementation must recheck that its chosen base and donor revisions still match this map.

## Pinned source links

[p-freeze]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/src/acquisition/youtube/decisioning.py#L35
[p-history]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/src/acquisition/youtube/decisioning.py#L136
[p-beliefs]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/src/acquisition/youtube/decisioning.py#L203
[p-allocate]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/src/acquisition/youtube/decisioning.py#L252
[p-ranking]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/src/acquisition/youtube/ranking.py
[p-recommendations]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/src/acquisition/youtube/recommendations.py
[p-benchmark]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/scripts/evaluate_youtube_contextual.py
[p-model-eval]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/scripts/evaluate_youtube_model_ranking.py
[p-ranking-workflow]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/src/acquisition/workflows/youtube_ranking.py
[p-measurement]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/src/acquisition/youtube/measurement.py
[p-measurement-app]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/src/acquisition/youtube/measurement_application.py
[p-measurement-store]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/src/acquisition/adapters/sqlite/youtube_measurement.py
[p-reward]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/docs/youtube-data-reward-contract.md
[p-review]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/src/acquisition/youtube/domain.py#L116
[p-approval-read]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/src/acquisition/adapters/sqlite/youtube.py#L198
[p-approval-command]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/src/acquisition/adapters/sqlite/youtube.py#L369
[p-panel]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/frontend/src/ConversationYouTube.tsx
[p-store-id]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/src/acquisition/adapters/sqlite/youtube.py#L134
[p-http-binding]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/6bdf118bc69534ca1debd0d39f01f37d567ad9ad/src/acquisition/adapters/http/workspace_server.py#L310
[b-admission]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/ee58b7c6934873bdd6847330c1701ccd8c38a223/src/acquisition/youtube/demo_admission.py
[b-provider]: https://github.com/DG-creative-lab/gtm-agent-platform/blob/ee58b7c6934873bdd6847330c1701ccd8c38a223/src/acquisition/adapters/elevenlabs_demo.py
[y-measurement]: https://github.com/DG-creative-lab/youtube-ad-agent/blob/2d4e60d4027217edada6c93153d02cc0aa17cc75/campaign_agent/domain/measurement.py
[y-live-eval]: https://github.com/DG-creative-lab/youtube-ad-agent/blob/2d4e60d4027217edada6c93153d02cc0aa17cc75/scripts/evaluate_live_capability.py
[y-campaigns]: https://github.com/DG-creative-lab/youtube-ad-agent/blob/2d4e60d4027217edada6c93153d02cc0aa17cc75/campaign_agent/application/campaigns.py
