# Contextual ranking and allocation benchmark

Issue #140 follows merged PR #146. This is an offline research/evaluation command,
not an allocation tool in the campaign runtime. It tests the current native
read-only ranking over authored catalog rows and existing comparison creatives.
It does not install four new ad variants or change instruction-beta-v1.

The donor is gtm-agent-platform `6bdf118bc69534ca1debd0d39f01f37d567ad9ad`,
`decisioning.py` and contextual benchmark v2. Recover its full-cell/day coverage
and allocation-prefix sampling corrections. Adapt its platform identities and
reward hash to the native ranking and qualified-demo-action/v1 contract. Do not
copy platform bootstrap, storage, provider wiring or approval behavior.

## Boundaries and acceptance

- Freeze simulation input from a genuine native ranking artifact. Every row is
  explicitly authored synthetic. Bind native source identity and contract hash.
  Independently authored hypothetical prices are simulation inputs, never quotes.
- Keep truth/expected relevance in the evaluator, outside ranker and allocator
  inputs. Compare rules with an authored response fixture and experimental Bayesian
  policy; an authored response is not measured model quality.
- Traffic and response learning require the entire frozen cell/day membership,
  with separate exposure/response completeness and closed-day/maturity gates.
  Unknown/missing reports cannot refund spend, become failures or update response
  support. Simulation support is never real participant support.
- Deduplicate exact evidence; reject conflicting, foreign, changed-cost, invalid
  count and v1 allocation histories. Preserve identical conditional choices and
  probabilities across split/reordered/duplicate-history continuations.
- Seven days; synthetic GBP-pence budgets 10,000 total, 2,000/day, 1,000 exploratory;
  100 hypothetical impressions/allocation; 500 synthetic pence/success; epsilon .1.
  Missing costs block. Negative expected utility may lead the oracle to spend zero.
- Version and pin authored corpus: development and held-out relevance cases; 32
  held-out seeds × six scenarios × three policies (576 allocation trials).
  Cover stationary, drift, sparse/delayed, tracking gaps, missing costs and negative
  utility. Report expected vs observed utility and oracle regret separately.
- Suppress complete/aggregate certification on changed corpus/source, execution
  failure, missing trials, network attempts or constraint violations. Keep partial
  evidence and explicit not-run counts. No production policy promotion follows.
- Default command remains keyless, uses temporary native SQLite/media, verifies
  native tables unchanged by ranking and forbids external transport. No migration,
  route, model tool, live effects, provider costs or deployment is installed.

Implementation owners: pure synthetic policy in
`campaign_agent/domain/contextual_allocation.py`; evaluator/fixture and pinned
corpus under `scripts`/`examples`; regression tests at the respective boundaries.
The two native comparison creative contexts remain the candidates. Consequently
results are not numerically interchangeable with the donor's four-variant study.

## Run and interpret

```sh
python3 -B scripts/evaluate_youtube_contextual.py --output /tmp/youtube-contextual.json
```

Use a clean committed checkout. The report pins the target corpus, native source,
qualified-action contract and input/trace identities. Partial reports preserve
completed work and not-run counts but cannot certify complete results. Source
changes and attempted network/provider operations fail the run even if a caller
catches an exception. The normal command uses temporary authored database/media
and writes only the requested report.

Before grading or simulation, the evaluator independently checks the full
authored catalog against the native input and compares creative versions with
the saved campaign's destination references. Both native and simulation
candidates must equal that complete video/creative cross product. Inputs rebuilt
for any scenario, including missing prices, are checked again against the frozen
validated population before simulation. Missing
positives, negatives or creatives invalidate the run before a smaller oracle
can be evaluated. Ideal relevance uses all authored positives, including any
absent from a returned ranking.

Treat policy promotion as a separate decision: stationary improvement alone
cannot outweigh regressions across the predeclared scenarios. Even a passing
candidate only informs the next offline iteration; production promotion remains
blocked. The authored response fixture tests conformance, not model quality.

Allocation and cohort histories are authored simulation data. Content fingerprints
check consistency, not issuer authenticity. This stateless module has no trusted
allocation journal, atomic reservation, production-price discovery or receipt
verification, and cannot authorize real spend. A future runtime integration would
need those separately designed and tested boundaries.

## Target sampler compatibility

The target uses `allocation-prefix-sha256/v2`: pure SHA-256 namespaced draws
with rejection sampling, replacing the donor's seeded `random.Random` stream.
This preserves replay/partition invariants without importing process RNG services
into the domain or adding an architecture exception. A ten-way draw supplies
exact epsilon .1 under the pseudorandom-hash assumption; candidate selection
rejects the incomplete modulo tail. Earlier sampler receipts are rejected and
the target corpus is separately pinned. Target outcomes and allocation IDs are
therefore not a byte-for-byte reproduction of the donor benchmark.
