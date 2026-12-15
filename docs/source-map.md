# Source-code map

[Scene-suitability rubric](scene-suitability-rubric.md) uses `domain/scene_rubric.py`
for immutable guidance and version/hash references. `agent/planner.py` pins new
scan context; `application/scene_batches.py` binds new batch plans and preserves
legacy policy. `agent/scene_models.py` renders the exact selected guidance and
`application/scenes.py` retains provenance on assessments/handoffs. `SceneRubric.tsx`
exposes criteria in plan and result inspection. `scripts/evaluate_scene_rubric.py`
prepares private review packs and compares against independently supplied labels
with a frozen roster; it never runs providers or certifies quality. Companions are
`test_scene_rubric.py`, `test_scene_quality_pack.py` and the enhanced batch browser
journey. The historical six-case corpus and old evaluator remain unchanged.

[Bounded shortlist analysis](scene-analysis-batches.md) uses `domain/scene_batches.py`
for exact mandate commands, money and child identities; `application/scene_batches.py`
for population/allowance authorization, cancellation, original-child admission and
read-only progress. `bootstrap/intake.py` composes the existing scene, shortlist and
runner commands; `agent/planner.py` checks the mandate at job creation, dispatch
and result commit. The local `analysis` route shares the existing provider transport.
`SceneAnalysisBatch.tsx` offers the collapsed plan/authorize/run/recover/review
journey. `test_scene_batches.py` exercises real native receipts and configured API
fixtures; `analysis-batch.spec.ts` checks both widths and exact handoff bytes.

[Agent-led discovery](agent-led-discovery.md) uses `domain/agent_discovery.py` for
the strict proposal/scope and evidence contract, `agent/discovery_skill.py` for
reviewed model guidance, and `application/agent_discovery.py` for atomic plan saving
and post-transaction original-shortlist continuation. `agent/brief_models.py` and
`agent/planner.py` expose and enforce the scoped tool capability on the existing
runner. `bootstrap/intake.py` composes it; `application/shortlists.py` binds the
exact child operation to its saved plan. `CampaignIntakeChat.tsx` routes provider
find-videos requests and shows the proposal; `VideoShortlist.tsx` labels query
provenance. `test_agent_discovery.py` and `agent-discovery.spec.ts` cover native
HTTP effects, failure/recovery and both browser widths. No API metadata is added
to model input or permanent artifacts.

[Public YouTube URL analysis](gemini-youtube-url.md) adds `domain/youtube_scenes.py`
for canonical publisher references and finite bounded interval proposals, and
`application/youtube_video_policy.py` for the separate one-scan, full-context
Gemini AI Studio charging profile. `application/scenes.py` retains the existing
source/review/handoff authority. References use the erasable scene store without
downloading publisher media; metadata duration is read transiently for admission
and output bounds, never copied into model input or the reference payload.
`bootstrap/intake.py` creates a dedicated existing-runner conversation for each
scan, leaving the buyer's chat model unchanged. `foreground_inference.py` and the
existing ledger still own dispatch, cost, unknown outcomes and receipt recovery.
`SceneAssessment.tsx` provides deliberate publisher playback and proposal selection.
Native companions are `test_youtube_url_scenes.py`; browser acceptance is
`youtube-url.spec.ts`. `serve --openrouter` explicitly enables foreground accounts.

[Scene assessment](scene-assessment.md) uses `application/scenes.py` for shared scoped
attachment/assessment/review/handoff commands and `domain/scenes.py` for exact source
and judgment contracts. `ports/scene_evidence.py` separates the erasable payload from
native draft history; `adapters/scene_evidence.py` owns private files, locking, hashes
and bounded MP4 probing. `bootstrap/intake.py` composes it only in the local intake.
`agent/scene_models.py` renders the gated scene contract on the existing qualified
brief runner. The brief provider sanitizes scene output before receipt persistence.
`SceneAssessment.tsx` exposes on-demand media/evidence/review and `scene-input.ts`
parses bounded WebVTT and explicit visual-only windows. `SceneProduction.tsx` owns
optional CTA/destination and locally fingerprinted approved-asset references. `test_scene_assessment.py` and `scenes.spec.ts` cover the shared
commands and browser path. Original source material lives in `examples/scene-tutorial`. The frozen six-family
corpus in `examples/scene-evaluation` is checked by `scripts/evaluate_scene_assessment.py`;
its held-out labels await independent review.

[Brief-led discovery](stage-two-completion.md) adds `domain/discovery_plans.py`
for own query/scope values and explicit constraint directives. `domain/plain_text.py`
owns the unchanged shared text guard, re-exported by `domain/briefs.py`.
`application/shortlists.py` freezes the derived plan with native brief lineage;
`application/video_discovery.py` reuses collection/cache limits for a bounded search
page before hydrating returned IDs. The official adapter adds only `search.list`.
V2 metadata authorization adds a separate search allowance; explicit ledger init
upgrades old private reservations without resetting them. Tests live in
`test_brief_video_discovery.py` and `brief-discovery.spec.ts`.

[Sourced shortlists](sourced-video-shortlist.md) use `application/shortlists.py`
for exact scoped command/replay and atomic native artifact saving,
`application/video_discovery.py` for bounded metadata collection and uncertainty,
`domain/video_sources.py` for URL/ID syntax, and `ports/video_metadata.py` for
metadata/cache contracts. `adapters/video_metadata.py` implements fixed official
read endpoints and a bounded scoped memory cache; `adapters/authored_video_metadata.py`
owns the default keyless browser source. The optional
[live composition](live-shortlist-metadata.md) uses `application/live_shortlists.py`
and `ports/live_metadata.py` for admission/hydration, `domain/metadata_authorization.py`
for exact configuration values, `adapters/metadata_access.py` for private scope and
durable reservation/recovery facts, and `adapters/live_metadata.py` for transient
captures, cache partitions, expiry and deletion fencing. `bootstrap/live_metadata.py`
constructs it explicitly. `bootstrap/intake.py` hydrates references without dispatch.
The native `/intake/:campaign/shortlist` command
and `VideoShortlist.tsx` disclose saved artifact evidence within the brief chat.
No public API metadata enters classifier catalogs or immutable native history.

[Conversational campaign intake](conversational-campaign-intake.md) uses
`application/intake.py` for admission/current target authority, `ports/intake.py`
and `adapters/sqlite_intake.py` for atomic native ownership/revision/receipt creation,
and additive migration 10 in `adapters/sqlite_intake_schema.py` with the retained
registry mirror. `domain/briefs.py` owns working-brief values and dependency lineage.
`bootstrap/intake.py` explicitly composes local-only commands with the existing
native planner/conversation runner. `agent/brief_models.py` defines the separate
brief prompt/tool contract; `OpenRouterBriefPlanner` reuses the existing transport
and foreground admission. The brief save/prepare tools call
`CampaignDrafts.save_brief_from` in its existing final turn transaction.
`CampaignIntakeChat.tsx` owns the `/brief` view and retained request
recovery, reached from local navigation. Tests live in `test_campaign_intake.py`
and `web/planner/tests/browser/intake.spec.ts`. `intake-session.ts` scopes reused
account/model components and credential transport to one working campaign/store.
Hosted/project support and live route qualification are not claimed.


[Campaign Learning](campaign-learning.md) is owned by
`application/learning_review.py`, composed in `bootstrap/runtime.py`. It uses
`InstructionFindings` and the typed evidence storage boundary; draft preparation
joins the existing writer's unit with an append-only decision receipt. Native
queries stay in `adapters/sqlite_evidence.py`; additive migration 9 lives in
`adapters/sqlite_learning_schema.py` with the retained recovery-registry mirror.
`CampaignLearning.tsx` owns campaign inspection/decisions and read-only Chat links.
Both HTTP adapters expose `/api/campaign/learning`; `/learning?finding_id=…`
opens the same scoped evidence. Reads do not collect or infer. This does not move
the remaining native evidence graph into the completed placement pilot.

[Workspace Knowledge](workspace-knowledge.md) uses `domain/knowledge.py` for bounded
source/context rules, `application/knowledge.py` for review/version/receipt policy,
`ports/knowledge.py` for records and `adapters/sqlite_knowledge.py` for native
migration 8 and transactions. The retained recovery registry mirrors its DDL.
`bootstrap/runtime.py` composes retained commands; `application/planner_runtime.py`
and `bootstrap/local.py` bind the same commands to typed local permits/units.
Both planner start paths freeze sources in `planner_jobs`; conversation projections
expose historical versions while bounded dialogue excludes display-only context.
Planner-v10 receives Knowledge; v7–v9 remain pinned. `KnowledgeBase.tsx` owns the
editor, original-operation recovery and source disclosures. Navigation and account
appearance reuse the planner shell. `test_workspace_knowledge.py` exercises both
runtime graphs and hosted/preview scope; `knowledge.spec.ts` exercises real browser
commands and saved state alongside the existing review acceptance suite.


[Campaign review controls](campaign-review-controls.md) live in `web/planner/src/CampaignReview.tsx`
and its pure retained-command helpers in `review-command.ts`. `CampaignDrafts.edit_package`
owns idempotent operator edits through existing typed draft storage. Migration 7
in `sqlite_approval_schema.py` adds store incarnation metadata and edit receipts;
`recovery.py` rotates incarnation on verified restore, while the preview boundary
separates seeded invite/reset identities. Native/transport tests are in
`tests/test_campaign_review_commands.py`; browser acceptance and exported-byte checks
are in `web/planner/tests/browser/review.spec.ts`.

The [package approval lifecycle](package-approval-lifecycle.md) uses pure facts and
seven-day v2 validity in `domain/approvals.py`, application review/revoke/export
commands in `application/campaigns.py`, and the existing `ports/drafts.py` storage
boundary plus `ApprovalAuthority`. Native records live in `adapters/sqlite_drafts.py`;
`adapters/sqlite_approval_schema.py` owns additive migration 6 with a parity-checked
mirror in retained `migrations.py`. Planner context reads use the same policy and
transaction. Local/staff HTTP commands call the same use cases; #144 owns new UI
controls. `tests/test_approval_lifecycle.py` covers native and HTTP authority,
expiry, revocation/regrant, cached receipts, restart, concurrency and rollback.

The [offline contextual model evaluator](contextual-model-evaluation.md) extends
`scripts/evaluate_live_capability.py` and `scripts/capability_grading.py` through
`scripts/contextual_model_evaluation.py`. Prompt/parser rules belong to
`domain/contextual_model_ranking.py`; the one-turn command belongs to
`application/contextual_evaluation.py`, using `ports/contextual_evaluation.py`
and the existing agent-run storage port. `bootstrap/contextual_evaluation.py`
explicitly installs the offline service and shared foreground ledger bridge;
`adapters/authored_ranking.py` supplies visible-text response fixtures. Normal
web/runtime factories do not install it. The pinned eight-case corpus is
`examples/contextual-model-ranking.v1.json`; native regressions are in
`tests/test_contextual_model_evaluation.py`.
Both evaluation runners share private artifact helpers in
`scripts/evaluation_artifacts.py`; CLI compatibility aliases remain available.

The [private trusted-task rehearsal](trusted-task-measurement.md) is owned by
`domain/task_measurement.py` (binding and complete-cohort rules),
`application/task_measurement.py` (authority, deduplication, dispatch and recovery),
`ports/task_measurement.py` (typed records/provider interfaces),
`adapters/sqlite_task_measurement.py` and `sqlite_task_measurement_schema.py`
(native records/migration 5), `adapters/fake_task_measurement.py` (test tone and
bounded WAV verifier), and `bootstrap/task_measurement.py` (explicit private
composition). `scripts/rehearse_task_measurement.py` exercises/reopens the saved
walkthrough; `tests/test_trusted_task_measurement.py` owns its boundary regressions.
The retained `migrations.py` backup/recovery registry mirrors native migration 5
with an exact parity test until its staged native adoption. Existing web routes,
agent tools, instruction experiments and qualified-action contract bytes stay unchanged.

The [offline contextual benchmark](contextual-benchmark.md) is owned by
`domain/contextual_allocation.py` (pure synthetic policy),
`scripts/youtube_contextual_fixture.py` (temporary native authored inputs) and
`scripts/evaluate_youtube_contextual.py` (independent grading, hidden truth,
oracle and guarded report). The frozen corpus is
`examples/youtube-contextual-benchmark.v2.json`; its regressions live in
`tests/test_contextual_allocation.py` and `tests/test_contextual_benchmark.py`.
This command is not installed in runtime routes, tools, budget journals or the
instruction-beta-v1 experiment.

The [read-only contextual ranking slice](contextual-ranking.md) is owned by
`domain/contextual_ranking.py`, `ports/contextual_ranking.py` and
`application/contextual_ranking.py`. `bootstrap/runtime.py` supplies existing
native catalog/media readers; `AgentRuntime.rank_contextual_creatives` is the
shared CLI/local/staff command. It is not a model tool and saves no domain record.
`domain/qualified_actions.py` and `contracts/qualified-demo-action-v1.json` own a
separate specified task outcome; `scripts/check_qualified_action_contract.py`
checks that artifact. Participant collection and generation remain unavailable.

The [live capability benchmark](live-capability-benchmark.md) is owned by
`scripts/evaluate_live_capability.py` (planning, isolated preview command trials,
private evidence and CLI) and `scripts/capability_grading.py` (frozen task contract,
outcome checks, human rubric and matched-report comparison). Its 20 tasks live in
`examples/live-capability-tasks.v1.json`; `tests/test_live_capability_benchmark.py`
exercises the real foreground path with authored provider responses. It reuses
`preview/application.py:serve_command` and the existing foreground ledger rather
than implementing another agent loop or changing product authority.

The [demo eval gate](demo-release-evals.md) is owned by
`scripts/evaluate_demo_release.py`, with the frozen companion manifest in
`examples/demo-release-evals.v1.json` and gate regression tests in
`tests/test_demo_release_evals.py`. It reuses `scripts/evaluate_agent_behavior.py`
and `scripts/compare_instruction_policies.py`; application runtime ownership is
unchanged.

The staged map includes #87 foundation contracts/offline injection before #86;
#86 owns every pilot native participant and its minimal factory, with #87 final
external adoption and #88 consolidation afterward.

Use the accepted [boundary ADR](hexagonal-architecture.md) for semantic rules
and historical [module map](hexagonal-module-map.json) for the #83 source/target
snapshot (60Python/17web plus retained legacy client). Proposed targets remain
plans until implemented. PR #90 accepted #83 at
`7c139e19bfbf0d829b31f8d09320e912e5561f6b`.

Initial #84 was human-merged in [PR #91](https://github.com/DG-creative-lab/youtube-ad-agent/pull/91)
at `9fabf358b30cbc794455c1da78440043593d1497`. The first #85 domain-foundation
slice adds five Python modules (including the inert package marker), for 66 exact
roles after that slice; the decision policy added a 67th role; the campaign application module and marker bring the [live policy](architecture-policy.json) to 69; the delivery policy adds two roles for 71. The
[baseline](architecture-baseline.json) shrinks from 88 to 86 module edges. Pure
scope values, shared errors and video-ID syntax now have domain owners; old paths
reexport the same objects and runtime consumers use the new owners directly.
Relocated classes, including CampaignDrafts, have new `__module__` metadata.
Patching globals on the old script wrapper does not patch its moved methods;
application JSON/error/hash compatibility is preserved. CampaignDrafts now resides in the application module. PR #97 closed the revised #85 scope; deeper inversion remains in the later issues. Web inventory remains in the historical map.

This map translates the [application architecture](architecture-plan.md) into code ownership and proposes where capabilities should grow.

## Provider composition · #87

The recorded agent command, local planner launchers and hosted runtime use the
native composition in `bootstrap/runtime.py`. It supplies the OpenRouter models,
simulated setup, authored reporting and the request-local runtime configuration.
The runtime starts with foreground compatibility disabled. The composition only
qualifies adapters it builds itself. Explicitly supplied models retain the existing
offline-only path.

`application/catalogue_policy.py` owns advisory normalization and route selection
with an explicit clock. `adapters/catalogue_cache.py` owns the bounded process cache.
Each provider-session service gets one cache, and sessions prove scope and key
binding before using it. The hosted fixture still resolves current staff authority
before runtime construction. Local and Gateplane access adapters use the shared
permit check against typed ownership and revision records. Foreground writes
borrow the reader on their existing SQLite transaction.

Python callers that previously constructed a runtime with the implicit defaults
now use `bootstrap.runtime.create_runtime`. The internal catalogue
`normalize` helper takes an explicit `now`; the provider-session service supplies
its configured clock. The CLI invocations and HTTP routes are the same.

## OpenRouter request policy · #87

`agent/planning_models.py` owns the planner's prompt, tool declarations and context
projection. `agent/run.py` passes that request builder to the OpenRouter adapter,
which encodes the final request, fits the byte limit and parses response receipts.
`domain/instruction_requests.py` owns the evidence projection, prompts and assessment
schema for structured instruction requests. Existing commands still decide whether
to admit inference and accept its results. The composition root supplies the native providers to application commands.

`domain/measurement.py:measurement_capabilities` describes existing owned-viewer
events, completion definitions, metric fields and attribution limitations without
observations or effects. `measurement.py` exposes those definitions beside the
event/count implementation; `performance.py` supplies an authorized read to the
retained planner. Both `agent/planner.py` and the typed
`application/planner_context.py` include the same definitions in campaign reads.
The v9 live planner includes them before its first model call, so advice does not
require an otherwise unnecessary tool round trip. Existing measurement, delivery
and experiment commands retain their scoped observation queries and cohort rules.

`planner_request_body` selects v7/v8/v9 from the saved run settings supplied by
the adapter, independently of the server's latest default. Earlier variants keep
their prompt/schema/context bytes and omit v9 measurement fields, including in
campaign-read history. Both retained and typed campaign reads gate those fields
by the saved version. Unknown or conflicting pins fail before inference; ledger
request-hash, settings and authority checks remain unchanged. Historical authored
requests live in `tests/fixtures/planner_prompt_versions.json`; the foreground
HTTP tests cover paid-ledger recovery across the v8-to-v9 upgrade.

## Campaign setup and reporting contracts · #87

`ports/campaign_effects.py` owns the setup provider, delivery binding and reporting
contracts, and the setup error shared by their callers. The Google Ads adapters
use those contracts and pure domain helpers for fingerprints and video IDs.
Existing setup and delivery imports remain available. Setup approval, creation
reservation and read-back still use the recorded plan, while delivery matches the
verified setup before saving a report. Filesystem and runtime composition changes
remain separate migration work.

## Structured model services · #87

`ports/planning.py` owns `InstructionReviewer` and `InstructionDrafter` with typed
logical receipts/usage; no provider request, credential or HTTP object crosses
these contracts. `agent/run.py` accepts either dependency explicitly and uses the
same assessment/drafting commands, source checks and receipt lifecycle as before.
`bootstrap/planner.py:create_local_planner` forwards those constructor options.
Default OpenRouter classes and their imports remain compatible.

`agent/run.py` owns the offline-only fence for supplied structured dependencies;
`foreground_inference.py` rejects their attachment before credentials/policy or
provider configuration. A received receipt skips fresh-effect checks and inference.
These are consumer seams, not completion of #87's provider/request-policy cleanup
or #88's legacy-constructor consolidation. See `test_structured_model_services.py`
for actual substituted workflows, faults, freshness, replay and denial checks.

## Selected #86 placement composition

The #86 pilot accepted in PR #104 is `bootstrap/planner.py:create_local_planner`,
which initializes native adapters before `AgentRuntime(initialize=False)` and
selects the typed local simulated-placement application. It is integrated with the
local planner UI and the shared dispatcher; retained review/delivery/experiment and
foreground commands keep their supported original-store paths. Earlier role counts
and checkpoint narratives above are historical; #85 closed under its revised scope.
See the [residual native graph](native-storage-migration.md) for the complete #37
migration inventory and #87/#88 boundaries. #86 is closed; its broader residual graph remains open under those owners.

| Current selected owner | Responsibility |
| --- | --- |
| [bootstrap/runtime.py](../campaign_agent/bootstrap/runtime.py), [bootstrap/hosted.py](../campaign_agent/bootstrap/hosted.py) | Prepare native storage and assemble the runtime graph. Hosted requests resolve current staff authority and can seed an authorized provisioned campaign without rerunning schema startup. |
| [bootstrap/local.py](../campaign_agent/bootstrap/local.py), [planner.py](../campaign_agent/bootstrap/planner.py), [placement_router.py](../campaign_agent/bootstrap/placement_router.py) | Explicit local startup and supported command/UI selection; existing nonpilot workflows retain their original dispatcher after the selected unit exits. |
| [application/planner_runtime.py](../campaign_agent/application/planner_runtime.py), [ports/placement_commit.py](../campaign_agent/ports/placement_commit.py) | Scoped placement start/follow-up, reservation, tool validation, terminal commit and recovery over typed same-store units. |
| [application/access.py](../campaign_agent/application/access.py), [adapters/local_placement_authority.py](../campaign_agent/adapters/local_placement_authority.py) | Original command permits acquired outside locks, same-unit owner/preimage/deadline validation and explicit authorized draft postimage. |
| [application/planner_context.py](../campaign_agent/application/planner_context.py), [ports/planner_context.py](../campaign_agent/ports/planner_context.py), [adapters/sqlite_planner_context.py](../campaign_agent/adapters/sqlite_planner_context.py) | Package identity and actual scoped approval/review/correction/started-test context, including nonempty evidence. |
| [adapters/local_media.py](../campaign_agent/adapters/local_media.py), [ports/storage_errors.py](../campaign_agent/ports/storage_errors.py) | Real logical media capture/currentness and safe adopted storage failures; no native handles or driver objects in application contracts. |
| [adapters/sqlite_schema.py](../campaign_agent/adapters/sqlite_schema.py), [sqlite_workspace_admission.py](../campaign_agent/adapters/sqlite_workspace_admission.py), [sqlite_planner_startup.py](../campaign_agent/adapters/sqlite_planner_startup.py) | Native schema, owner/demo admission, seed, viewer legacy quarantine, correction/provenance and transcript adoption; journal/history semantics preserved. |

## Current checkout

| Path | What it owns today |
| --- | --- |
| [domain/delivery_next_test.py](../campaign_agent/domain/delivery_next_test.py), [domain/performance.py](../campaign_agent/domain/performance.py) | Pure delivery recommendations, evidence thresholds and buyer-correction choices; storage and authorization stay in application modules. Old imports reexport the same objects; patching globals on the old recommendation wrapper does not patch the moved functions. |
| [domain/scope.py](../campaign_agent/domain/scope.py) | BrandScope, Operator and WorkspaceContext values/validation; defaults and current-authority decisions stay in access.py. |
| [domain/errors.py](../campaign_agent/domain/errors.py), [domain/inference_errors.py](../campaign_agent/domain/inference_errors.py) | Shared campaign conflicts and sanitized inference failure, independent of script/provider modules. |
| [domain/placements.py](../campaign_agent/domain/placements.py) | Shared video-ID syntax, independent of script imports. |
| [scripts/check_architecture.py](../scripts/check_architecture.py) | Small stdlib Python import/role/cycle checker with selected-base shrink guard and strict mode; never executes scanned code. |
| [tests/test_architecture_boundaries.py](../tests/test_architecture_boundaries.py) | Authored temporary CLI/Git fixtures for import boundaries, cycle failures and baseline shrinking; developer/test support only. |
| [architecture-policy.json](architecture-policy.json), [architecture-baseline.json](architecture-baseline.json) | Schema-1 exact Python classifications and readable module-edge exceptions; detailed ownership/line diagnostics, no baseline updater. |
| [placement-review/index.html](../placement-review/index.html) | Placement search and review UI, unsaved selections, draft conflict reconciliation and per-context export. |
| [scripts/placement_review.py](../scripts/placement_review.py) | The local server and developer CLI. It also contains YouTube search, sample search, catalog classification and the optional Jev call. |
| [campaign_agent/hosted.py](../campaign_agent/hosted.py), [staff.py](../campaign_agent/staff.py) and [adapters/gateplane.py](../campaign_agent/adapters/gateplane.py) | ASGI staff/public entrypoints, server-side session binding and current request-bound wire decisions over existing commands. |
| [campaign_agent/publications.py](../campaign_agent/publications.py) | Explicit approved-comparison publication, expiring opaque links and narrow public media/events. |
| [campaign_agent/migrations.py](../campaign_agent/migrations.py), [assets.py](../campaign_agent/assets.py) and [recovery.py](../campaign_agent/recovery.py) | Versioned ownership/asset schema, immutable brand media catalogs and private blobs, and operator-only SQLite/media backup/restore. [Topology and limits](storage-recovery.md) |
| [scripts/product_storage.py](../scripts/product_storage.py) | Migration status/upgrade, verified backup and restore into a new directory. |
| [scripts/hosted_access_fixture.py](../scripts/hosted_access_fixture.py) and [adapters/fixture_access.py](../campaign_agent/adapters/fixture_access.py) | Loopback-only synthetic identity/access composition; refuses nonfixture data and cannot select a real provider. |
| [campaign_agent/access.py](../campaign_agent/access.py), [ports/access.py](../campaign_agent/ports/access.py) and [adapters/local_access.py](../campaign_agent/adapters/local_access.py) | Server-resolved workspace context, operator brand grants, current capability decisions and the exact local-only access adapter. |
| [campaign_agent/workspaces.py](../campaign_agent/workspaces.py) | Immutable brand/workspace/installation and campaign ownership, trusted provisioning and explicit legacy demo admission. |
| [application/campaigns.py](../campaign_agent/application/campaigns.py) | CampaignDrafts commands, native SQLite lifecycle and approvals. The old [script](../scripts/campaign_drafts.py) reexports the same objects for compatibility; storage inversion remains future work. |
| [campaign_agent/adapters/sqlite_drafts.py](../campaign_agent/adapters/sqlite_drafts.py) | Concrete native SQLite revision existence/latest/exact raw reads, raw appends and two fixed scoped catalog fact lookups, used by `CampaignDrafts` seed/read/placement/fresh-brief/instruction paths. Borrows the supplied connection without owning its lifecycle or authority. |
| [campaign_agent/agent/planner.py](../campaign_agent/agent/planner.py) and [planning_models.py](../campaign_agent/agent/planning_models.py) | Main-model port, tool schemas, simulated profiles, OpenRouter tool calling, pinned conversations, request receipts and the bounded placement loop. `_commit_turn()` uses the native draft write unit for draft/step/outcome/reply atomicity; inference and receipt phases remain separate. |
| [campaign_agent/adapters/sqlite_planner.py](../campaign_agent/adapters/sqlite_planner.py) | Concrete native SQLite default/job/turn records and ordered joined raw step history, used immediately by `PlacementAgent`. Borrows the supplied connection; preserves raw tuples/text/NULLs, the original three-field default scope and partial-column updates. JSON, authority, recovery decisions and lifecycle remain application-owned. |
| [campaign_agent/adapters/sqlite_runs.py](../campaign_agent/adapters/sqlite_runs.py) | Concrete native SQLite common run/step records: fully scoped raw run pairs, three distinct run insert conflict forms, status updates, ordered steps, strict append, count and existence. Runtime/planner/conversation status/foreground count use the exact borrowed connection; authorization, JSON, policy and lifecycle stay in application code. |
| [campaign_agent/agent/conversations.py](../campaign_agent/agent/conversations.py) | Application-owned private scope/model checks, JSON, verified replies and context/limit/title policy through typed repositories. The selected unit includes follow-up supersession and messages; the SQLite adapter owns transcript adoption. |
| [campaign_agent/adapters/sqlite_conversations.py](../campaign_agent/adapters/sqlite_conversations.py) | Concrete native SQLite raw session/message/job-context rows, message appends, latest ID/count, session/settings writes and four-scope lists for `CampaignConversations`. Preserves tuples/text and borrows the exact connection without lifecycle, JSON or authority. |
| [campaign_agent/agent/replies.py](../campaign_agent/agent/replies.py) | Application-owned reply topics, clarification wording and safe projection of legacy unverified replies. |
| [campaign_agent/agent/capabilities.py](../campaign_agent/agent/capabilities.py) | Immutable advisory capability metadata and current-access/configuration projection; the runtime and local/hosted staff GET route share its read command. [Version 1 API contract](agent-capabilities.md). It supplies no dispatch authority. |
| [campaign_agent/provider_sessions.py](../campaign_agent/provider_sessions.py) and [ports/inference.py](../campaign_agent/ports/inference.py) | Foreground connection, reconnect, catalogue, qualified-selection and disconnect commands. Durable records contain scoped salted verifiers and immutable selections, never raw keys. Hosted/local HTTP share these commands. |
| [campaign_agent/model_catalogue.py](../campaign_agent/model_catalogue.py) and [adapters/openrouter_models.py](../campaign_agent/adapters/openrouter_models.py) | Bounded connection-scoped metadata cache, decimal display prices, exact reviewed endpoint profiles and fixed-origin metadata probes. Production compositions start without a live metadata adapter or qualified profiles. |
| [campaign_agent/agent/review_tools.py](../campaign_agent/agent/review_tools.py) | Chat review/draft tools, application-resolved evidence references, readiness and freshness checks, grounded outcomes and instruction-component saves through existing commands. |
| [campaign_agent/placement_discovery.py](../campaign_agent/placement_discovery.py) | Immutable scoped catalogs, automatic classifier port, simulated specialist receipts and evidence-bound placement saves. |
| [campaign_agent/agent/run.py](../campaign_agent/agent/run.py) | Recorded model inference, scoped preparation runs, tool dispatch and atomic step results. Prepares placement drafts and instruction tests. |
| [campaign_agent/adapters/openrouter_reviews.py](../campaign_agent/adapters/openrouter_reviews.py) and [openrouter_instructions.py](../campaign_agent/adapters/openrouter_instructions.py) | Shared bounded OpenRouter transport, structured assessment and instruction-drafting prompts, response parsing and sanitized errors. |
| [campaign_agent/performance.py](../campaign_agent/performance.py) | Sample reporting, saved reviews, buyer corrections and validation of the evidence supporting an instruction test. |
| [campaign_agent/creatives.py](../campaign_agent/creatives.py) | Published examples and the approved neutral instruction components used to validate and assemble provider proposals. |
| [campaign_agent/instruction_tests.py](../campaign_agent/instruction_tests.py) | Approved test pairs, stable viewer assignments, saved agent assessments and cumulative learning evidence snapshots. |
| [domain/instruction_policy.py](../campaign_agent/domain/instruction_policy.py) | Offline posterior and value of one more batch; the old instruction_policy module reexports its objects for compatibility. |
| [campaign_agent/learning.py](../campaign_agent/learning.py) | Scoped instruction findings, source freshness, retirement, and reuse through the campaign draft writer. |
| [scripts/compare_instruction_policies.py](../scripts/compare_instruction_policies.py) | Frozen offline simulations, native assessment comparison, decision scoring and the persisted fresh-brief walkthrough. |
| [campaign_agent/handoff.py](../campaign_agent/handoff.py) | Package content fingerprints, media references and the manual setup export. |
| [campaign_agent/campaign_setup.py](../campaign_agent/campaign_setup.py) | Setup validation, exact-plan approval, one creation attempt and provider read-back. The simulated adapter stores its campaign separately from the approved plan. |
| [campaign_agent/adapters/google_ads_sandbox.py](../campaign_agent/adapters/google_ads_sandbox.py) | Test account verification, Demand Gen request construction, validation and read-back. [scripts/google_ads_sandbox.py](../scripts/google_ads_sandbox.py) is the opt-in entry point. |
| [campaign_agent/delivery.py](../campaign_agent/delivery.py) | Resolves the verified setup for the current approved package and saves read-only report snapshots. [Google Ads reporting](../campaign_agent/adapters/google_ads_reporting.py) queries ad-group totals and video placement details. |
| [campaign_agent/measurement.py](../campaign_agent/measurement.py) | Scoped viewer activity and completion attributed to exact comparison content. |
| [web/planner/src/openrouter-session.ts](../web/planner/src/openrouter-session.ts) | Transient connect-only key transport, temporary scoped server handles, reload/status restoration, current-secret content checks and stale connection/catalogue/selection guards. Server-owned historical selections hydrate only in memory. |
| [web/planner/src/OpenRouterAccount.tsx](../web/planner/src/OpenRouterAccount.tsx) and [OpenRouterModels.tsx](../web/planner/src/OpenRouterModels.tsx) | Native account dialog, immediate password-field clearing, explicit reconnect/replace/disconnect, searchable priced catalogue and exact local budget choices. These controls never request a completion. |
| [web/planner/src/main.tsx](../web/planner/src/main.tsx) | Existing shared planner/structured start and resume path, receipt-first recovery, original-operation retention, profile-specific selection and independent draft-grant resets. |
| [web/planner/tests/openrouter-session.test.mjs](../web/planner/tests/openrouter-session.test.mjs) | Dependency-free Node boundary regressions using the locked TypeScript transpiler and authored request interleavings; enforced by the existing planner CI job. |
| [web/planner/src/AgentCapabilities.tsx](../web/planner/src/AgentCapabilities.tsx) | Scoped read-only capability discovery, execution/prerequisite labels and composer-only examples; consumes the catalogue API. |
| [web/planner/src/](../web/planner/src/) and [web/viewer/](../web/viewer/) | React campaign workspace and the public comparison experience. |
| [tests/](../tests/) and [examples/](../examples/) | Offline behavior tests, authored catalogs and synthetic evidence. Private state and credentials live under the ignored `.local/` directory. |

The browser calls the loopback API, which delegates to the owning application commands. Agent tools use those same commands. SQLite retains campaign revisions, approvals, reviews, corrections, viewer activity and agent progress. Live YouTube search results stay in the browser session.

PR #74's write unit, PR #75's draft store and PR #77's merged conversation store
(#76 closed) are bounded #37 seams. PR #79 merged the native planner record seam
and closed #78; #80 now adds the shared common run/step record seam.
Recorded preparation and structured review and drafting use typed run, source,
inference and evidence records. The retained planner and conversation paths
still borrow native transactions. Private media, recovery, and foreground
session and ledger transactions still require migration.
Actual Postgres repositories and conformance,
DB/blob recovery and all-campaign restore admission remain pending; no hosted
composition or new project authority is enabled.

## Where the code should grow

[Proposed project/sharing contract](project-sharing-contract.md) maps the next #55 ownership, access, source-resource and migration boundaries. No projects module, project capability or team-sharing API exists yet. Reuse native campaign writers and the current access/permit owner after producer/storage acceptance; the paths below remain proposed.

```text
campaign_agent/              Python application package
  bootstrap.py               Wire concrete adapters when assembly needs a home
  http.py                    Translate browser requests to application commands
  access.py                  Resolve actor and client/brand scope, enforce grants
  campaigns.py               Brief references, drafts, review and handoff
  placements.py              Search and independent catalog assignment
  creatives.py               Creative versions and comparison examples
  measurement.py             Viewer events, completion and delivery evidence
  knowledge.py               Versioned briefs, brand rules and source permissions
  learning.py                Scoped preferences, findings and experiment proposals
  agent/                     Run lifecycle, mandates and typed tool dispatch
  adapters/                  Concrete storage, provider and runtime integrations
web/
  viewer/                    Plain HTML, CSS and JavaScript comparison experience
  planner/                   React and TypeScript when the fuller planner lands
scripts/                     Developer commands and research probes
tests/                       Offline tests organized by the behavior they protect
examples/                    Shareable fixtures and permitted example assets
```

These are proposed homes. Create a file or subpackage when a slice gives it real code and a caller. Keep a capability in one module until it has a concrete reason to split. For example, extract brand knowledge when briefs and rules need their own lifecycle. Add learning when a review can produce reusable findings. Add an agent module when the workflow needs a dispatcher and durable runs. Add separate activation and reporting integrations as their callers arrive.

## Dependency and ownership rules

- **Clients call commands.** The browser calls HTTP. Agent tools and developer commands call the same application commands for shared behavior. Request handlers and tool schemas translate inputs. The owning module validates scope, provenance, revisions and permissions.
- **Access is resolved at entry.** The backend resolves the actor and requested client and brand before loading private records. Tools inherit scope from the saved run. Public viewer routes resolve only the example and event scope assigned to the link. [Tenancy and growth plan](tenancy.md)
- **The caller owns the port.** Define a narrow interface beside the capability that needs it when the first integration warrants one. Concrete adapters implement those interfaces and own SQL, API mapping, credentials and provider-specific retries. Wire them at the entry point or in `bootstrap.py` once there is shared assembly.
- **State has one writer.** Each module owns its records and the transaction that protects them. Other modules use that module's commands or read contracts. One SQLite database is enough. Campaign revisions, viewer events, platform reports and learning findings have distinct identities and provenance.
- **Orchestration stays outside product rules.** A runner can ask the application to prepare a draft or analyze a report. Its session history and tool results carry no approval authority. The application checks the current grant and approved revision before any later provider write.

## Instruction-test workflow

1. The planner starts **Prepare next test** with an approved package and saved review reference. The server resolves the local operator and delegates to `AgentRuntime.start_next_test`.
2. The runtime stores the source reference in `agent_test_sources`, loads validated review evidence through `CampaignPerformance` and supplies it to recorded offline inference or explicitly selected OpenRouter drafting. OpenRouter chooses approved instruction component IDs, and application code assembles the neutral viewer wording.
3. At save, performance code rechecks the current package and correction. `CampaignDrafts` writes the new revision and instruction versions in the transaction that records the completed agent step.
4. Package construction reads the revision's instructions. The viewer verifies its content fingerprint against current media and persisted wording, and measurement keeps activity for that content separate from the original.
5. Starting an experiment freezes both approved contents and the observation protocol in `instruction_tests`. `instruction_test_assignments` binds a browser reference to an arm, visit and source in the transaction that records its first arrival.
6. The agent captures participant evidence, assesses both versions and saves a review with its completed step. Later events retain their own records. The planner compares current participant evidence and correction against the saved assessment to indicate when to review again.
7. OpenRouter settings and request state for both assessment and drafting live in the existing `agent_review_inference` table. The runtime reserves one request before dispatch, calls the adapter outside the write transaction and retains the receipt for recovery. Application code checks the current package and correction before accepting draft text, and retains inference provenance with the unapproved revision. Explicit operation IDs make repeated starts reuse the same run.
8. **Plan next step** calls `AgentRuntime.start_experiment_next_test`. `InstructionTests.next_test_context` verifies the latest assessment against current activity, correction and approved baseline. The existing preparation loop either records `waiting_for_evidence` without inference or saves a new revision through `InstructionTests.save_next_test` and the same draft writer. The new instruction-test record carries its source experiment and assessment references; earlier experiments and assignments remain independent.
9. **Save evidence snapshot** calls `InstructionTests.save_evidence_snapshot`. It checks the approved package and saves the cutoff, per-arm cohorts and the previous snapshot reference in one SQLite transaction. An operation ID replays its original snapshot. Each new snapshot is cumulative. Learning uses mature participant counts while rehearsals, authored fixtures, unknown sources and unresolved visits stay visible separately. Public viewer requests can mark rehearsals. Fixture assignments originate in the offline application path.

Move existing files in small changes when a feature needs their boundary. Preserve the documented CLI, browser API and existing SQLite drafts during extraction. Start with import and ownership checks during review. Introduce an automated architecture check when a concrete dependency rule needs enforcement.

## Main-model placement workflow

The composer calls `/api/agent/placements`. `AgentRuntime` delegates these runs to `PlacementAgent`, retaining the shared `agent_runs`, `agent_steps` and campaign command path. `planner_sessions` pins model and actor scope; `planner_jobs` pins the request, initial revision, catalog, routing policy and turn allowance. `planner_turns` reserves inference before dispatch and retains its receipt before executing the requested tool. Specialist results are reserved and cached on the job. Tool saves use a savepoint inside the transaction that records the result, preventing a recoverable tool error from committing a partial draft. The model chooses tools from observations rather than a fixed step index.

`CampaignConversations` owns `planner_messages` and the campaign binding on `planner_sessions`. User messages commit with run creation; terminal replies commit with the tool result and draft change. `/api/agent/conversations` lists the current operator's campaign conversations, and `/api/agent/conversation?id=…` returns a scoped transcript. The React `CampaignChat` displays stored text and revision references. The client sends `after_message` to reject stale views; replaying the same run ID returns the original run. Starting a new follow-up supersedes unfinished requests before taking its dialogue snapshot. The provider receives up to 20 recent messages within an 8 KB serialized budget. `openrouter_reviews.OpenRouterPlanner.prepare_turn` measures the complete wire JSON through the shared transport encoder and trims oldest dialogue/tool pairs to fit 32 KB before reservation; the current request is never clipped. Omission flags and retained message IDs accompany inference provenance. Full transcripts and tool results remain persisted. `replies.py` generates all accepted conversational wording from topics/reasons and current application facts; old unconstrained messages are retained as audit data and projected as needing verification. Progress still uses one HTTP step per request.

`PlacementDiscovery` owns registered catalogs and source checks. Discovery adds new video IDs while preserving existing saved placements when catalogs overlap. `CampaignDrafts` validates every selected fact and independent `source_reference` against scoped catalog entries before saving. The reference travels with the approved snapshot and export. Older catalog entries recover it from their immutable catalog snapshot; previous draft and approval snapshots stay unchanged. Existing experiment commands remain callable, and the planner passes its inherited main-model choice to their narrower inference adapters. The current specialist is simulated; live Jev and other budgeted routes remain separate integration work.

## Chat performance workflow

`review_performance` captures evidence through `CampaignPerformance.capture_review` outside the SQLite write lock. `save_review` rechecks the exact approved package and viewer aggregation using the caller's connection, then saves `campaign_performance_reviews` with the parent `agent_steps` row. `CampaignReviewTools` binds that review to the run and supplies the active correction and approved instruction components. `draft_permissions.py` maps the explicit per-request permission in `planner_jobs.snapshot` to the two write tools; the provider schema and application dispatcher both use it. `prepare_next_test` checks instruction-draft authority, media, activity, approval and correction, then calls the existing instruction writer with the model-selected component IDs. Its draft, step, outcome and assistant message commit together. Replayed inference reuses its stored receipt and rechecks authority. `planner_messages` retains the full outcome's review reference for the transcript evidence inspector; no new job framework or review database is introduced. For a running instruction experiment, `load_experiment_evidence` reads both assigned versions from the test bound to the run. `assess_instruction_experiment` saves a verified reason through `InstructionTests.save_review` with its tool step. The same `prepare_next_test` tool uses `InstructionTests.save_next_test` after verifying the latest saved assessment and the request’s draft permission. The transcript retains the captured assessment and dialogue context carries its ID.

## Foreground inference admission

`foreground_inference.py` owns request-local connection/selection proof, bounded
provider preflight and the shared agent HTTP field dispatcher. `inference_ledger.py`
owns atomic cost/call/rate/concurrency records and sanitized cost receipts. The
existing planner and structured run modules still own semantic receipts and
transactional product effects; `adapters/openrouter_reviews.py` remains the sole
completion transport. `CommandAccess` in `access.py` consumes command-bound permit
sets without network I/O at nested commit checks. See the
[foreground contract and checkpoints](openrouter-session-contract.md).


The provider credential port `ports/provider_credentials.py` is implemented by
`adapters/memory_credentials.py`: bounded process memory, fixed expiry, exact native
scope and session revocation. Composition owns the store; `provider_sessions.py`
resolves handles to request-local proof. Native verifiers and foreground accounting
remain unchanged. No key or handle is stored in native campaign history.

## OpenRouter PKCE connection

[Connection contract](openrouter-pkce.md): `provider_sessions.py` owns scoped
`authorize`/`exchange`/`cancel`, uses the existing connection commit/lease path and
preserves inference gates. `ports/provider_authorization.py` types the exchange
and process state; `application/provider_authorization.py` defines pure callback/
URL policy. `adapters/memory_authorization.py` and `openrouter_authorization.py`
provide bounded process state and the fixed-origin exchange, composed in bootstrap.
`OpenRouterAccount.tsx` defaults to the popup flow; `openrouter-session.ts` fences
late responses and reuses handle restoration. `web/planner/openrouter-callback.html`
is an inert public relay, served by local/hosted/preview routes. Native tests in
`test_openrouter_authorization.py` and authored browser cases verify no inference
from connecting, scope, single exchange, cancellation, expiry and reload.
