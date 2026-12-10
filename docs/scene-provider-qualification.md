# Scene provider qualification · #155

10 December 2026. Base: human-merged PR #164 at
`695910dcf8817741974633427ef596e1bebbc09f`.

## First checkpoint and acceptance

Take one frozen owned tutorial, derive a bounded set of actual timestamped frames,
and ask a model to propose a task interval without supplying the authored scene
windows or expected labels. Save a private, revision-bound report that distinguishes
recorded rehearsal, genuine model reply, refusal, unavailable and unknown dispatch.
This is a developer qualification tool, not a production provider selector or an
automatic assessment saved into a campaign. Its result must be independently
reviewed before adopting a provider in the shared application command path.

The operator requested reuse of the existing OpenAI setup and credits. Credentials
are read transiently; no new key, copied credential file or billing change is needed.
Credits are account-specific and not verified by this tool. They do not make
unbounded requests safe. Ordinary OpenRouter-credit requests use separate billing.
OpenRouter also offers [provider BYOK](https://openrouter.ai/docs/guides/overview/auth/byok),
which can bill the upstream provider account; credit eligibility, routing/fallback
and combined provider/router costs would need separate qualification. This probe
does not change OpenRouter account settings or install a provider key there.

The current OpenAI general-purpose models document text/image, not native video,
input. Analyse timestamped sampled frames from permitted local footage. Supplying
a YouTube watch URL as text does not give the model access to the video. Audio and
unsampled motion remain unknown. Gemini through a compatible OpenRouter AI Studio
route documents video and YouTube-link inputs; it needs its own route, source,
cost and credential qualification. Neither route supplies exact paid-ad adjacency.

Sources checked 10 December 2026:
[OpenAI model modalities](https://developers.openai.com/api/docs/models/gpt-6.2-astra),
[OpenAI image inputs](https://developers.openai.com/api/docs/guides/images-vision),
[OpenAI frame-analysis recipe](https://developers.openai.com/cookbook/examples/gpt_with_vision_for_video_understanding),
[OpenRouter video input](https://openrouter.ai/docs/guides/overview/multimodal/videos),
[OpenAI credits](https://help.openai.com/en/articles/8264644-setting-up-and-managing-prepaid-api-billing).

The first probe pins `gpt-5.4-mini-2026-03-17` at standard-tier input/output rates
of $0.75/$4.50 per million tokens, checked against the
[model page](https://developers.openai.com/api/docs/models/gpt-5.4-mini).
The live profile expires on 17 December 2026 and must be rechecked before live reuse.
Keyless authored rehearsal remains available after that date and makes no provider call. It sends
at most twelve 320×180 JPEGs, reserves every encoded wire byte plus 512 input tokens
per frame, caps completion at 1,024 tokens and disables stored completions. The
[image token rules](https://developers.openai.com/api/docs/guides/images-vision)
put these small frames below that bound. The priced usage estimate uses the full
standard input rate, so it does not claim a cache/credit discount or verify invoices.

## Scope and evidence

Reuse the frozen owned-media corpus, its rights manifest, verified frame decoder,
finite scene judgments, private evaluation artifacts and exact code identity.
Send only the task, duration, frame timestamps/IDs and actual decoded JPEGs.
Descriptions, expected labels and manually selected cue intervals never enter
the request. Sample the whole source at a fixed grid, including the start and near
the end, so an authored answer is not handed to the model as a candidate window.

`owned-frame-scene-scan/v2` asks for contiguous frame IDs, not model-invented
timestamps. The server derives an inclusive-start/exclusive-end bracket from the
first cited frame through one millisecond after the last. This includes every
cited instant without treating a sampled frame as a verified semantic boundary.
Brackets must be ordered, non-overlapping and 1–30 seconds; singleton/too-sparse
support is insufficient. Long clips may need a later separately bounded refinement
pass; this checkpoint uses the frozen short owned examples. Keep the first v1
probe reports unchanged: changing representation does not retroactively accept a
rejected result or turn those probes into independent held-out quality evidence.

The initial direct OpenAI route is explicitly pinned and priced. A bounded input,
output ceiling and conservative reservation precede dispatch. The provider's token
usage gives a priced usage estimate, not an independent invoice or credit-balance
attestation. Any missing/contradictory usage or ambiguous dispatch stops the probe
with cost unknown; no automatic retry or fallback occurs. A fresh output directory
is exclusive; inspection reads the saved report without calling a model.
An invalid proposal retains a finite rejection code and, only when its shape is
safe, bounded timestamps and declared labels/IDs for diagnosis. Raw prose, unknown
fields and malformed JSON are discarded. Dispatch attempts are not confirmation
of an external effect. A completed reply with invalid grounding stays rejected.

The Gemini route is a visible planned capability, not silently simulated as live.
It remains unavailable until its exact supported route and conservative video
accounting are qualified. Sending a short URL or asking for a short clip does not
bound the upstream processing cost. Preserve the existing OpenRouter browser and
two-frame workflow while this separate checkpoint is evaluated.

## Exit criteria

- A default plan needs no key, network, frame decoding or output directory.
- An authored rehearsal exercises actual whole-source frame extraction, strict
  proposal parsing and durable report phases with zero provider traffic.
- A separately authorized bounded live OpenAI probe can return proposed intervals,
  no-match or abstention. The report identifies evidence coverage and limitations.
- Time ranges/finite labels/frame references are checked independently of model
  output; out-of-range, malformed, injected prose and unsupported references fail.
- Denied budgets reach zero provider calls. Lost acknowledgements remain unknown;
  report inspection/repeated use of the same output directory cannot resubmit.
- Credentials and source/frame payloads never enter reports, tracebacks or Git.
- Independent playback/labels and larger real tutorial families remain quality
  acceptance. A successful API call is not proof of accurate scenes or first-use lift.

Next: qualify Gemini's video source/cost contract, compare permitted evidence on
the same held-out families, then add the qualified capabilities to the existing
campaign scene workflow. Demo users can later select OpenRouter or direct OpenAI
with capability-aware evidence requirements. No production account UI, native
migration, scheduler, ad write, source downloader or runtime migration is part of
this qualification checkpoint.

## Commands

```sh
.venv/bin/python -B scripts/qualify_scene_providers.py plan
.venv/bin/python -B scripts/qualify_scene_providers.py plan --provider openrouter-gemini
.venv/bin/python -B scripts/qualify_scene_providers.py rehearse --output-dir .local/scene-provider-rehearsal
.venv/bin/python -B scripts/qualify_scene_providers.py inspect --output-dir .local/scene-provider-rehearsal
```

`run-live` requires a clean committed checkout, an explicit `--max-total-cost-usd`,
and a new private `.local` output directory. It reads `OPENAI_API_KEY` from the
process environment, or transiently from an explicitly selected existing private
`--env-file`. Do not copy credentials into the worktree, command arguments or
reports. Run it only within a separately authorized account/case/cost scope; the
default case is development-only SCN-001. Inspecting a report makes no model call.
