# Bounded shortlist analysis · #172 first increment

Build on human-merged PR #174 at `1a0df4b0b8b977135fd7e2620a6efcbd47bae04c`.
A buyer opens **Analyse shortlisted videos**, prepares a plan from one current
shortlist, inspects the exact selected public identities and counts, records the
source-use attestation and authorizes a total allowance. **Run remaining approved
videos** advances the fixed set through the existing Gemini URL scan path.
Planning and authorization alone never start inference. Discovery can originate
from the existing agent-led query, rules baseline or supplied-source shortlist.

```mermaid
flowchart LR
  S[Current saved shortlist] --> P[Inspect population + selected set]
  P --> A[Authorize source use + aggregate allowance]
  A --> C[Original single-scan children]
  C --> R[Review moments or abstentions]
  R --> H[Existing reviewed creative handoff]
```

## Scope and cost

The `youtube-analysis-batch/v1` mandate pins the campaign, store, actor, exact brief
and reviewed Knowledge lineage, original shortlist, candidate population, expiry,
selected sources, model/account selection and deterministic child operations.
The first increment chooses the first eligible candidates in existing shortlist
order, with an explicit maximum of one to three. There is no new relevance model
or fit score. Each source needs current public metadata and a usable duration
between one second and ten minutes. The existing three-current-URL-source limit
remains; withdraw old sources before authorizing a set that exceeds it.

Each selected scan holds the existing US$1 full-context run ceiling, without
credit for cheap observed replies. For agent-discovered shortlists, the quote
also holds the original discovery-planning run's declared maximum allowance.
For example, a US$0.25 planning ceiling plus two US$1 scan ceilings requires a
US$2.25 total authorization. The planning cost already incurred is included in
the envelope, not charged again. The first increment does not start new discovery
inside that envelope. A lower authorization is rejected before any scan; unused
or unknown allocations never authorize extra sources. Total authorization is at
most US$4. The account's existing per-run, actor/day, tenant/day, concurrency and
rate limits remain authoritative and can stop a batch before its own ceiling.

The separate qualified Gemini AI Studio URL profile remains unchanged: exact
model/provider, no fallback, full advertised input reserve, bounded output and one
possibly sent completion per source. Endpoint drift, unknown fees, credential
expiry and accounting anomalies still fail closed. There is no new provider
client, agent framework, background worker or native schema migration.

## Durable records and data boundaries

The application stores its own plan, budget allocations, state and operation
references as native preparation artifacts. Public candidate identities and the
source-use prose remain in the existing private, erasable reference store. API
titles, descriptions, thumbnails and statistics never enter batch prompts,
immutable model receipts, native history or browser recovery records. The only
publisher identity sent to the model is the admitted canonical video URL through
the existing video-input contract. Observed duration remains transient validation
data; it is never a billing assumption or model input.

The plan retains independent population counts, including eligible, selected,
deferred and ineligible candidates, original discovery coverage and source
exclusions. Exclusions can describe inputs rather than individual videos; the UI
does not invent an exhaustive searched-video denominator. Execution compares the
available population with the original manifest and rejects omissions or changed
identities. Successful scans cannot shrink the denominator for failed candidates.
Analyzed counts include explicit no-match and insufficient-evidence results;
selected videos without a saved analysis remain visibly not evaluated.

The mandate expires after one hour and source references share that deadline.
Current metadata retention, expiry, forget and withdrawal remain in force.
Missing or forgotten captures show unavailable; there is no automatic metadata
refresh, fixture substitution or new search. Cancelled/stale/expired plans retain
historical accounting and coverage. Existing source-withdrawal controls erase
individual URL/permission references; batch cancellation withdraws execution
permission and preserves review history.

## Execution, cancellation and recovery

The same `/intake/:campaign/analysis` application path handles plan, authorize,
advance and cancel. Credential-bearing operations use the existing scoped
OpenRouter transport. The application attaches each source through the ordinary
scene command, then invokes the original single-video runner after the native
attachment transaction closes. One explicit child request advances one original
source. The browser's bounded loop visits the authorized set sequentially; it
stops on interruption, denial or cancellation.

The planner checks batch authority before creating a child job, before provider
reservation/dispatch and before saving its result. The ordinary manual scan path
cannot use a batch reference with another run or account selection. Admitted
source records must match the exact planned URL, shortlist, expiry and authorized
source-use reference, including references created through the ordinary attachment
route. An operation identity alone is insufficient. Cancellation
is a reduction of authority scoped to the original store, actor and batch; it
remains possible with an older displayed campaign revision while our own source
attachment or scan is in progress. The native revision and mandate checks fence
late domain writes. A possibly sent request keeps its accounting even when its
proposal is withheld after cancellation.

Browser recovery retains original opaque batch/child references and checked own
command data, never candidate payloads or credentials. Reads/reloads start no
work. Recovering a lost response completes that original operation only; running
remaining approved videos is explicit. Acknowledgements of already saved analyses can recover after the plan expires,
without new source or provider effects; the view still shows expired/stale status.
Authorization failures discard newly written consent only after a scoped native
read confirms no saved reference. The file guard remains held through this check
and cleanup. Committed references and unavailable/uncertain native outcomes are
preserved for original-operation recovery. Confirmed rollback uses the existing
withdrawal mechanism; authorizing again can require a new operation.
Received model receipts survive a failed native assessment save. Unknown upstream outcomes keep their reservations and
cannot repeat completion. Dismissing a local recovery prompt does not cancel the
saved mandate or erase accounting. Reauthorization cannot expand an original
batch; changed scope needs a new plan.

## Acceptance and remaining work

Offline native tests use real temporary SQLite, authored model/metadata adapters,
actual HTTP commands and receipt failure injection. Browser checks cover planning,
source/budget authorization, two scans, playback review and exact downloaded
handoff bytes, lost response/reload recovery, credential rejection and cancellation
at desktop and phone widths. Passing these checks certifies workflow containment,
not real video access, processing coverage, scene quality or advertising inventory.

Issue #172 stays open for bounded multi-query discovery within a preauthorized
aggregate scope, broader orchestration and separately authorized real/provider
and independent quality acceptance. This first increment analyzes one already
saved shortlist. Optional campaign-video context remains #173. Every scene
selection and production handoff still uses the existing human playback review;
no creative approval, generation, publishing or ad delivery is authorized.
