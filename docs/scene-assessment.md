# Scene assessment and creative handoff

## Stage 3 completion build contract

Human-merged #163 at `9a92144c2e963f8af9835db67b55c5277e38ddb0` is the accepted base.
This build completes the workflow capabilities with independently supplied visual
windows, bounded local frame sampling, a versioned frame/cue model proposal, explicit
creative asset/destination references, and a frozen evaluation protocol. Existing
transcript-only runs retain v1 inputs and receipts. Frames remain private and are
derived on demand; native history stores only positions/hashes and decisions.
Sampled stills never verify continuous motion or audio. Full operator playback
review remains required, including sound and interruption judgment.

The model proposes finite judgments through the existing runner. The server owns
scope, current evidence/rights, permitted image routes, conservative token/cost
bounds, stale-result fencing, review and export. No new runner or execution sandbox
is introduced. The first image routes are explicitly bounded; old text selections
do not silently gain image-processing capability. Ineligible routes abstain before
reservation. Handoff references are operator attestations unless another authority
actually verifies them, and no export grants production or delivery approval.
Unsaved production edits block preparation/download until saved or explicitly
discarded. Failed-save recovery retains the local edits while hiding the editor
until current source authority returns. Concurrent specification refreshes preserve
the local form draft and its export block. Only its own current acknowledged save
or explicit discard clears that draft; discard loads the latest saved references.

Image admission is initially limited to `google/gemini-2.5-flash` and
`openai/gpt-4.1-mini`, current image-input metadata, and token-only image pricing.
At most two server-decoded 320×180 JPEGs are sent at low detail. Reserve full wire
bytes plus 512 image tokens per frame within the existing input ceiling and ledger;
this exceeds the documented small-image token counts for these two models. Separate
image fees, unknown models or oversized inputs are not admitted. References checked
8 December 2026: [Gemini token counting](https://ai.google.dev/gemini-api/docs/tokens),
[OpenAI image token accounting](https://developers.openai.com/api/docs/guides/images-vision),
and [OpenRouter chat image parts](https://github.com/OpenRouterTeam/docs/blob/main/api_reference/overview.mdx).

Evaluation must separate authored fixtures/labels, actual model outputs and
independently reviewed labels. Freeze development/held-out source families before
calling models, report no-match/silent/version/timing/rights failures, coverage,
localization, disagreement, cost and latency. Withhold a winner when independent
labels or evidence are missing. The user approved up to US$1 for four held-out live checks;
qualification and unknown billing can stop the batch before all four complete.
Actual playable/generation, hosted media storage, production rendering, outreach
and paid media remain later stages. A Decisions adapter remains optional until its
capability and accounting contract are qualified; the runner is unchanged.

Stage 3 first increment, #155. Base: human-merged PR #162 at
`a54975b6f5198896b5afe2e6e30e98bde9ab4d97`. The operator's selected objective is
verified product first use. This increment connects a saved shortlist to permitted
timed evidence, a proposed scene, operator review and an unapproved production brief.

## Demo path

1. Save a brief asking viewers to generate and play narration for an eight-second clip.
2. Ask `Shortlist https://youtu.be/demoEdit001`, then `Show shortlist`.
3. Choose **Assess a scene**, then **Load original tutorial example**. The original
   twenty-second silent illustration and its independently authored timed text are
   bound by a manifest; they are not a recording of a real editor or generated output.
4. Prepare the labelled keyless assessment, or use the campaign's qualified model
   when it has a connection, selected route, budget and source-processing permission.
5. Preview the proposed moment, review task fit and interruption, reject or select.
6. Prepare/download the creative brief. Reload and ask `Show scenes` to reopen it.
7. Correct a material brief constraint. The previous evidence/assessment/handoff
   becomes stale. Prepare a current shortlist, attach the current source and review
   a new proposal before exporting again.

An independently supplied source uses a playable MP4 up to 3 MB, between one second
and ten minutes, plus WebVTT with 1–40 ordered, non-overlapping cues. It records the
operator's source-rights basis/reference and separate analysis, private-preview,
external-model and production-brief-reference permissions, with optional expiry.
An attestation records what the operator declares; the app does not independently
verify ownership. An API key, public URL, caption flag or embed permission is not
media ingestion or analysis permission. No URL downloading or caption scraping occurs.

Attachment verification needs `ffprobe` on the local server. It receives bounded
bytes over stdin with only the pipe protocol enabled, verifies the MP4 duration,
and uses fixed arguments and a five-second timeout. It exposes no shell capability.
FFmpeg and Chromium are authoring dependencies only; regenerate the original example
with `node web/planner/scripts/prepare-scene-tutorial.mjs`.

## Evidence and judgment

The source is independently supplied, not a copy of the YouTube API response. Its
candidate identity is checked against the selected hydrated shortlist at attachment.
Public API metadata stays display-only and never enters model input. Shortlist
expiry does not erase independently permitted source media; a superseded/stale
shortlist or changed brief does invalidate the scene lineage.

The `scene-assessment/v1` contract separates task fit, proposed interruption,
workflow currency, reason and supporting cue IDs. The server derives the interval
from contiguous original cues; model timestamps and unsupported source references
cannot substitute a different interval. A proposed match has no conversion
probability or viewer-intent meaning. Unknown/no-match/disruptive/obsolete states
can withhold selection. The first increment is transcript-grounded: visual task
verification and natural-break judgment require operator preview. Automatic
frame/audio analysis and a Decisions adapter remain later increments.

The keyless example's answer is labelled authored. Other supplied media gets a
lexical baseline that cannot approve itself as a supported match. The operator
can record a separate proposed window after reviewing the evidence. Qualified
model assessment uses the current campaign connection and existing bounded native
runner/foreground billing journal. Its scene contract is pinned in the run source;
old brief jobs without a scene binding keep their original tool/prompt behavior.

The model sees only the saved objective and permitted timed cues, and can call only
`save_scene_assessment`. It cannot select/reject, export, approve, generate or deliver.
The adapter strips response prose and validates the finite judgment/cue vocabulary
before a scene response enters the billing journal or native turn receipt. Invalid
responses retain usage/accounting diagnostics without the unexpected transcript
echo. Native state/evidence checks still own the final commit.

## Scope, storage and recovery

`CampaignScenes` uses existing scoped draft units and versioned preparation artifacts.
Scene payloads live in an erasable private sibling directory ending in
`.scene-evidence`, partitioned by the campaign and native store identity. Native
history retains opaque source references, hashes, judgments, review/command receipts
and our own creative specifications; it contains no imported transcript/media or
source-rights prose. At most ten active sources and 100 total preparation artifacts
are admitted per campaign. The private directory is ignored by Git and must be
protected like the native store.

File integrity, optional rights expiry, current reviewed Knowledge, current brief,
parent shortlist, operation payload and review identity are checked at the relevant
boundary. A file lock serializes evidence mutation with source admission and native
scene commits. Preflight and scene commits acquire the file guard before SQLite;
it is released during network inference, so corrections/withdrawal
can supersede unfinished work. Captured evidence is revalidated before dispatch and
commit. Interrupted attachments with a confirmed native rollback
remove their unreferenced media. After process exit, recovery also erases abandoned
media and transcript files when its scoped native read confirms the operation is
absent, under the same file guard. Uncertain native outcomes preserve the possible
committed source for original-operation recovery. Withdrawal is allowed for stale
sources, erases their payload, and fences dependent export/model use. Changed or
corrupt media becomes unavailable. Expiry also hides the browser preview/handoff.

Browser recovery retains only an operation locator for upload/scene commands,
never the transcript or media bytes. Acknowledged results, especially erasure,
apply before a separate conversation reload; a failed later read cannot restore
the deleted projection. Model replay keeps the original run/settings/binding and
does not repeat a received completion. Downloads perform a fresh server export
check rather than trusting a previously prepared browser snapshot.

This composition is local, with no hosted scene endpoint or new native migration.
The existing database-only backup does not include this private media directory.
A changed/restored native store identity cannot silently adopt its old scene
directory; its sources are unavailable and require deliberate reattachment. Hosted
storage, integrated backup/restore/erasure across retained copies and media-parser
isolation remain deployment work under the existing storage/release owners.

## Creative brief and remaining work

Selection is an operator scene judgment. It does not approve a campaign package.
The export identifies the task, timed source, media hash, only exact current approved
claim wording explicitly selected by the operator for this scene,
generic/contextual cut instructions, CTA and a controlled-test proposal. Production
assets and a working playable destination remain outstanding and are stated in the
brief; source media is not redistributed. Permission to reference a source in a
brief does not imply permission to use it in the finished ad.

The proposed later test assigns cuts within contexts before click, holds destination
and timing fixed and reports verified first use per assigned viewer, unknown coverage,
uncertainty and disruption. No first-use events or participant outcomes are collected
by this scene increment. Held-out licensed examples, independent labels, genuine
model calibration/quality, richer multimodal assessment, Decisions comparisons,
dynamic learned weights and any sandbox remain separate work under #155/#123.

Native regressions exercise real commands/reopen, source isolation, permissions,
expiry, rollback, source drift, stale context, review/rejection and output sanitizing.
Authored browser checks exercise upload, preview, review/download, correction,
reopen, lost responses and the qualified model path. These establish behavior and
containment, not real provider quality, scene-match advantage or advertising lift.


## Frozen scene evaluation

`scripts/evaluate_scene_assessment.py` defaults to a keyless plan. The six owned
illustrations have disjoint source families: two development and four held-out.
Their corpus/media hashes were frozen before real inference. These are procedural
screen illustrations, not product footage or representative customer tutorials.
Authored labels remain `authored_pending_independent_review`.

Run `rehearse --output-dir .local/NEW` for an authored transport check or explicitly
`run-live --max-total-cost-usd 1.00 --output-dir .local/NEW` from a clean committed
checkout. Supply the key through a hidden prompt or process environment, never a
command argument. Each of four single runs has a $0.25 native ceiling; unknown
billing or execution failure stops the batch without retry/fallback. Private
reports retain exact code/corpus/media/selection bindings and known versus unknown
cost. The plan does not guarantee external billing; also constrain the provider key.

The metadata baseline reuses description overlap with a frozen >=50 threshold;
these descriptions are independently authored examples, not API metadata ingested
into ranking. The threshold is uncalibrated. The model receives only task/windows
and sampled images, without expected labels or metadata baseline descriptions.
A private `human-review.json` template binds the original media hashes, has empty
judgments and asks reviewers to label before reading model results. Reported
agreement against authored labels is provisional. The report always withholds a
winner pending independent playback labels and a broader comparable trial. There
is no quality, disruption or first-use outcome inferred from provider success.
