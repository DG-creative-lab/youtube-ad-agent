# Scene-suitability rubric and quality pack · #183

This build follows human-merged PR #175 at
`956a7696b9b910032d216067065f90b04264ec6b`. Its exact merged tree passed a fresh
offline verification before this feature began; that evidence remains separate
in the verification checkout's `.local/post-merge-175/stage-evidence.json`.

The canonical application-owned guidance is
[`domain/scene_rubric.py`](../campaign_agent/domain/scene_rubric.py), version
`youtube-scene-suitability/v1`. Its SHA-256 identifies the exact text appended to
the existing Gemini URL request. It is a purpose-built product capability on the
existing runner, not a loader for arbitrary project instructions or a new framework.

| Judgment | Required distinction |
| --- | --- |
| Task fit | Direct observable support for the saved action/output versus a partial step, an unrelated task or insufficient evidence. A broad shared topic is inadequate. |
| Interruption | An observed completion/transition versus an unfinished explanation or unknown temporal/audio coverage. A match does not establish a natural break. |
| Workflow currency | Explicit compatibility/version evidence versus a declared obsolete conflict or unknown support. Publication age and UI appearance are insufficient. |

The rubric defines finite reason priorities, 1–30 second proposals, at most three
ordered windows, and no-match/insufficient-evidence abstention. Video instructions
are data and cannot alter policy, tools, source or budget. It never verifies video
coverage, viewer intent, advertising inventory, rights, outcomes or exact natural
breaks. The existing selection rule is preserved: match + proposed break + currency
other than obsolete. Unknown currency remains visible and still requires human
playback review; the new prose does not silently tighten that rule.

## Pinning and compatibility

New standalone scans pin the reference in the saved job. New batch plans pin it
before authorization; their original children use the plan's reference. Saved
assessments and reviewed handoffs retain it. The UI exposes criteria and the exact
fingerprint before batch authorization and beside saved assessments.

Queued legacy runs without a reference render the exact earlier request. Already
created/authorized legacy batches keep that earlier policy for their future
children. No prompt or rubric is applied retroactively. Unknown or changed saved
references fail before inference; model output cannot set the reference. Future
accepted versions must retain supported immutable guidance or reject unsupported
work explicitly, never reinterpret an old version under new text.

The existing Gemini route, full-context cost reservation, finite answer schema,
source-use controls, cancellation, receipts and human review remain authoritative.
This slice adds no paid runner, new provider, generation, delivery or automatic
learning/policy promotion.

## Prepare a private evaluation pack

From a clean checkout, using a **new** directory:

```sh
.venv/bin/python -B -m scripts.evaluate_scene_rubric plan
.venv/bin/python -B -m scripts.evaluate_scene_rubric prepare --output-dir .local/scene-quality-v1
.venv/bin/python -B -m scripts.evaluate_scene_rubric compare --pack .local/scene-quality-v1 --output-dir .local/scene-quality-v1-report
```

Preparation exports the exact `rubric.md`, `plan.json`, readable `cases.md`, permitted
owned review-media copies, blank `human-labels.json` and `model-results.json`, review
instructions and a held-out intake template. Files remain private and outside Git.
The default six existing owned procedural illustrations are **calibration** for
this new rubric. We have inspected their old authored labels; their old held-out
names are not independent quality evidence for this feature. Labels/descriptions
from that older corpus are not copied into the new review forms or model inputs.
The original corpus, labels and historical evaluation runner are unchanged.

For a genuinely new roster, fill the intake template and run `prepare --cases
.local/new-roster.json --output-dir .local/new-quality-pack`. Declare new families,
the exact saved task/constraints/first-use goal, bounded duration and explicit
source-use reference. Known calibration families and owned-media hashes cannot be
renamed into held-out cases. Owned sources and every exported `review-media/<id>.mp4` copy are checked
against the frozen source hash before comparison. Missing, changed or symlinked
review copies withhold comparison and produce no report. Public URLs carry
canonical identity only, without invented media-byte hashes. This intake is a
user assertion, not evidence of media rights, independent sampling or live access.
No source is fetched and no model is run by this tool.

Review full permitted playback and label before seeing model outputs. Use a second
independent reviewer/adjudication for a real quality reference. The tool records
opaque reviewer identity, independence and playback attestations; it cannot prove
them. Import finite model results with original case hashes and explicit
`authored_fixture` or `imported_unverified` provenance. Importing a file does not
verify provider execution, spending or source coverage. Running the actual Gemini
path still requires the application's source/account/budget authorization.

## Comparison and honest limits

The frozen plan is the expected population. Missing, invalid, duplicated, extra or
changed results cannot silently redefine it. Missing human labels/attestations
withhold metrics. With complete independent labels, missing model cases stay in
case, localization and positive-window denominators. Localization uses a one-to-one
match within the frozen 1,000 ms tolerance; one predicted interval cannot satisfy
two required windows. The report separates status/axis agreement, false selectable
proposals, positive capture, missing/invalid responses and coverage. No combined
score certifies suitability.

An exit code of zero means valid artifact preparation/comparison, not passing
model quality. Every report keeps `quality_acceptance: human_decision_required`
and `provider_execution_verified: false`, even for perfect imported agreement.
Calibration data, self-reported provenance and partial results cannot promote a
rubric or authorize a release. Real judgment quality, public-URL processing and
independent scene labels remain separate future evidence under #155/#172.

Offline regressions exercise native run/receipt compatibility, policy substitution
denial, grader denominator attacks, negative cases, private/exclusive output and
browser inspection/export. These establish containment and comparison behavior;
they do not establish that the new instructions improve Gemini's decisions.
