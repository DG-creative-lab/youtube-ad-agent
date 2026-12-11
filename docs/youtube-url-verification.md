# Public YouTube URL smoke records · #155

PR #168 was human-merged at `ca218a1adb6f0b32a363be33577c527f9d18b754`.
The next gate is one permitted real URL, through that existing product workflow,
followed by independent playback review. This slice prepares a private plan and
a read-only diagnostic report. It adds no provider client, key transport, model
runner, retry path, migration, browser flow or automatic quality grade.

## Prepare a case without spending

Use the exact saved campaign task and one public video identity. Keep actual
user/client sources and all results in ignored private storage, outside Git:

```sh
python -B -m scripts.verify_youtube_url plan \
  --url 'https://www.youtube.com/watch?v=demoEdit001' \
  --task 'Generate and play narration for an 8 second clip.' \
  --output-dir .local/youtube-smoke-case
```

That URL is an authored example identifier, not real video-access evidence.
Replace it with the operator's selected URL. The command writes a canonical plan
and an empty human-review template with private permissions. The plan freezes
one source, one call, the current pinned Gemini AI Studio route, ten-minute
admission, at most three proposals and a US$1 maximum allowance. It does not
authorize or execute inference. Changing the task, route or limits changes or
invalidates the plan. Existing output directories are never overwritten.

Complete independent expected scene/absence labels before viewing model output
when evaluating quality. A single access smoke, authored replies, a selected
moment or a completed export cannot establish general scene quality or lift.
This tool does not consume the review template or certify label independence.

## Run through the existing product, after separate authorization

Use the current local planner with `serve --openrouter`. Save the planned task,
hydrate a current shortlist through the permitted metadata configuration, attach
the selected public source with explicit source-use attestation, and connect the
operator's OpenRouter account in the existing account control. Confirm the exact
URL/task and the one-call US$1 ceiling before a paid scan. Current duration must
pass the existing ten-minute gate; a missing duration or a longer video is a
denial, not permission to guess, download, clip or bypass that admission.

Record the campaign, original scan run ID and campaign store ID. If the reply is
lost, recover that original run through the UI. The diagnostic below never sends
a request, reattaches a source, reconnects an account or resumes a run.

## Inspect the original records

```sh
python -B -m scripts.verify_youtube_url inspect \
  --plan .local/youtube-smoke-case/plan.json \
  --store /path/to/campaign.sqlite3 \
  --campaign CAMPAIGN_ID --run-id ORIGINAL_RUN_ID --store-id CAMPAIGN_STORE_ID \
  --output-dir .local/youtube-smoke-observation
```

The inspector accepts only the explicit local workspace and opens the existing
database read-only, without initializing or migrating it. A shared evidence-file
lock precedes its native read transaction. It correlates the store/campaign/run,
planned task/source, saved model settings, provider-reported identity, one-call
ledger, sanitized proposal receipt and the complete expected saved proposal set.
Unknown cost remains unknown. Missing proposals cannot shrink the expected
population. Withdrawal, changed bindings, stale native source or unavailable
private evidence withhold proposal details. It exports no source-use prose, API
metadata, credentials, connection verifiers, raw model response or handoff bytes.

Exit 0 for inspection means consistent recorded proposals/no-match/abstention,
with known billing and quality still pending. Exit 2 means an unresolved or
unavailable observation; exit 1 means invalid input, scope or storage. The private
report records those distinctions. Reports do not authenticate an actual external
execution: an authored adapter can create the same native records. They are not
tamper-proof audits, dispatch permission, package approval or independent review.

Source metadata freshness and current application eligibility cannot be established
from these offline records. Exact source duration, publisher-byte version, actual
provider processing, temporal coverage and semantic boundaries remain unverified.
Ledger elapsed time may include reconciliation; it is not measured model latency.
Reported intervals are historical proposals subject to the current product checks
and complete operator playback, never authority to export or launch.

## Offline verification

`python -B -m unittest tests.test_youtube_verification -v` rehearses real native
campaign commands with authored metadata/completions, then inspects their records.
It checks exact cost, zero mutation/additional calls, wrong scope/task/source,
unknown outcomes and billing, missing proposals, erasure, provider mismatch and
honest no-match. These tests establish diagnostic containment, not genuine video
access, timing accuracy, natural breaks, viewer disruption or product-use lift.
