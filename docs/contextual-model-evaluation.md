# Contextual model evaluation · offline #142 slice

Accepted base: PR #148, merged at `557c683c05457fe8e9f4ee7ce0bb8e4e6c38cf6e`.
Donor reference: `gtm-agent-platform` `6bdf118bc69534ca1debd0d39f01f37d567ad9ad`,
`youtube/ranking.py`, ranking workflow and model-ranking evaluator. This adapts
their request/response and evidence boundaries through native run records;
it imports no donor runtime, task queue, worker or billing journal.

The operator can prepare exact relevance requests, rehearse the complete native
foreground path with authored replies, and inspect or compare saved evidence.
Actual model quality is unmeasured. This build has no live ranking command.
It requires neither credentials nor network access and does not generate media.

## Commands

The existing capability evaluator owns all entrypoints:

```sh
python3 -B scripts/evaluate_live_capability.py ranking-plan --split all
python3 -B scripts/evaluate_live_capability.py ranking-rehearse --split all --output-dir .local/evaluations/contextual-ranking-01
python3 -B scripts/evaluate_live_capability.py ranking-inspect --run-dir .local/evaluations/contextual-ranking-01
python3 -B scripts/evaluate_live_capability.py ranking-compare --baseline-dir .local/evaluations/contextual-ranking-01 --candidate-dir .local/evaluations/contextual-ranking-02
```

Use a new private output directory. `--case YTMR142-001` selects a subset;
`--split development`, `holdout` and `all` select declared populations. A plan
may name a future requested model, but rehearsal only accepts `fixture/tool-model`.
The original capability `plan`, `run-live`, `grade` and `compare` commands retain
their existing corpus, prompts and behavior. Their live authorization does not
enable contextual ranking inference.

## Ownership and execution

- `domain/contextual_model_ranking.py` owns prompt v1, full candidate membership,
  input limits and strict relevance-response parsing. Expected labels, baseline
  scores, prices, rubric and outcome truth are absent from model requests.
- `application/contextual_evaluation.py` owns one inference turn per case, current
  scope/source checks and atomic run/result commits through `AgentRunStorage`.
  The response is data and cannot execute campaign commands or grant approval.
- `bootstrap/contextual_evaluation.py` explicitly composes the private evaluation
  service with `ForegroundInference`, the existing OpenRouter wire parser and
  `inference_ledger`. Native `agent_runs`, `agent_test_sources`,
  `agent_review_inference` and `agent_steps` retain evaluation state. No migration
  or parallel inference/cost journal is added.
- Foreground admission uses its existing qualified planner connection profile;
  this narrower application command permits one call at position zero. Its
  separately versioned prompt never changes planner v7/v8/v9 or instruction
  prompt bytes. Generic agent resume refuses this evaluation request kind.
- The private root accepts only the installed authored metadata/transport classes.
  The hosted/local factories install no evaluation service, HTTP route or tool.
  The authored transport uses visible descriptions, not expected labels.
- `scripts/contextual_model_evaluation.py` owns plans, source validation, batch
  stopping and reports. `capability_grading.py` independently grades relevance
  against the eight authored tasks in `contextual-model-ranking.v1.json`.
  `scripts/evaluation_artifacts.py` owns the unchanged exclusive private-file,
  checkpoint and redaction helpers shared with the existing capability runner.

The feedback loop is: authored catalog/current creatives → frozen prompt →
shared foreground reservation/dispatch/receipt → validated ranking → independent
grade. Model suggestions acquire no execution authority along this path.

## Evidence and recovery

Plans bind corpus, code revision/Python hashes, native input, prompt, model and
request-body identities. Each native run additionally pins the exact selected
settings and full encoded wire hash, which are checked against the saved ledger.
The inspector reparses retained receipts rather than trusting edited scores.
It also recomputes the pinned v1 rules grade from the complete authored population;
editing a baseline grade and rehashing the surrounding JSON cannot certify it.

Source is checked before and after inference and at finalization. Unknown billing,
over-budget usage, malformed/missing/duplicate/foreign scores or execution errors
stop subsequent cases. A structurally valid poor ranking receives a low semantic
grade and remains a completed case. No failure is silently counted as success.

An interrupted request never becomes permission for a new call. Explicit recovery
can consume an existing captured ledger receipt without a key or another dispatch.
That result remains marked recovered, and its interrupted validation interval
cannot certify aggregates. Inspection is observation only, requires current native
read ownership, and remains possible after code changes; changed source withholds
certification. An unfinished batch cannot acquire finalization by inspection.

Native evidence and manifests remain under ignored `.local` directories, with
private directory/file permissions. They contain authored data and synthetic
receipts, never a genuine key. Saved replies bind requested/resolved model,
generation, selected endpoint/routing and usage provenance. Fixture-reported costs
are explicitly synthetic, not actual provider billing evidence.
This offline v1 contract rejects an unselected resolved model; alias handling
requires a deliberate later qualification policy rather than an implicit match.

Aggregate grades require complete selected evidence, uninterrupted source checks,
known billing and a clean committed checkout. Each split must additionally contain
its entire independently declared task population; subsets do not certify a full
split or full corpus. Fixture completion never establishes real model quality,
participant outcomes, causal lift or production policy promotion.

Certification requires both outbound-attempt counters (`external_transport_calls`
and `effect_provider_calls`) as integer zeros, and a receipt-validated, independently
graded ranking for every answered case. Missing, partial or malformed counters and
missing or null rankings remain inspectable but withhold completion, certification
and aggregate grades. Missing counter evidence is reported as unknown, never zero.

## Acceptance and remaining work

Native temporary-store tests cover shared-ledger admission, no campaign/approval
changes, strict response membership, semantic poor grades, hidden labels, plan and
receipt substitutions, current authority/source denial, unknown billing, token/cost
anomalies, receipt-to-step interruption, keyless recovery and no-call inspection.
The retained full suite, contextual benchmark, demo gate and trusted/candidate
architecture ratchets remain required. No frontend/package files change.

Genuine ranking samples need a separately accepted live composition and explicit
account/sample/cost authorization. Corpus/rubric quality and model generalization
also require human assessment. Offline fixtures establish harness behavior only.
