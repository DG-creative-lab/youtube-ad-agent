"""Zero-provider contextual ranking and allocation benchmark.

Authored ranking responses test conformance, not LLM quality. Truth and expected
rankings stay in this evaluator, outside the native recommendation command.
"""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from math import log2
from pathlib import Path
from random import Random
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))


def source_state():
    # The existing revision/dirty identity alone misses edits within a dirty tree.
    files = sorted([*ROOT.joinpath('campaign_agent').rglob('*.py'),
                    *ROOT.joinpath('scripts').rglob('*.py')])
    try:
        fingerprint = sha256(b''.join(
            str(path.relative_to(ROOT)).encode() + b'\0' + path.read_bytes()
            for path in files)).hexdigest()
        from scripts.evaluate_agent_behavior import source_identity
        return {**source_identity(), 'python_sha256': fingerprint}
    except (OSError, SyntaxError, ValueError):
        return {'revision': None, 'dirty': None, 'python_sha256': None}


# Capture before native imports: reports must describe the code actually loaded.
IMPORTED_SOURCE = source_state()
from scripts.youtube_contextual_fixture import native_campaign, native_snapshot
from scripts.evaluate_demo_release import offline_guard
from campaign_agent.domain.fingerprints import package_fingerprint as digest
from campaign_agent.domain.contextual_allocation import (DECISION_CONTRACT, REWARD,
    simulation_input, allocate_batch, rules_ranking, checked_ranking, outcome_summary, history_for)

CORPUS = ROOT / 'examples/youtube-contextual-benchmark.v2.json'
CORPUS_SHA256 = '914a48f201a0ce3c5eae8eeef274dd5feccb5d19dc178cf533767c249ef973ed'
EXPECTED_TRIALS = 576


def grade_ranking(frozen, ranking, positive_pairs):
    """Independent authored labels are never supplied to the native ranker."""
    checked_ranking(frozen, ranking)
    positives = {tuple(pair) for pair in positive_pairs}
    scores = {row['cell_id']: row['fit'] for row in ranking['scores']}
    ordered = sorted(frozen['candidates'], key=lambda cell: (-scores[cell['id']], cell['id']))
    relevant = [int((cell['video_id'], cell['context']) in positives) for cell in ordered]
    dcg = sum(value / log2(index + 2) for index, value in enumerate(relevant[:3]))
    # A missing positive must not shrink the ideal denominator with the result.
    idcg = sum(1 / log2(index + 2) for index in range(min(3, len(positives))))
    return {'precision_at_1': relevant[0] if relevant else 0,
            'ndcg_at_3': dcg / idcg if idcg else None,
            'candidate_count': len(ordered), 'positive_candidates': len(positives),
            'returned_positive_candidates': sum(relevant)}


def require_candidate_membership(candidates, expected):
    actual = [(c['video_id'], c['creative_version'], c['context']) for c in candidates]
    if len(actual) != len(expected) or set(actual) != expected:
        raise ValueError('Benchmark candidate membership differs from authored catalog and current creatives.')


def authored_ranking(frozen, native):
    """Authored response using visible text only, without expected labels or truth."""
    descriptions = {r['video_id']: r['description'].casefold()
                    for r in native['input']['placements']}
    def fit(cell):
        terms = ('video', 'editing') if cell['context'] == 'video-editing' else ('audiobook', 'production')
        return 90 if all(term in descriptions[cell['video_id']] for term in terms) else 0
    return {'schema': 'contextual-simulation-ranking/v1', 'input_id': frozen['id'],
            'provenance': 'authored_model_fixture',
            'scores': [{'cell_id': c['id'], 'fit': fit(c),
                        'reason': 'Authored text response fixture; model quality not evaluated.'}
                       for c in frozen['candidates']]}


def constraint_failures(frozen, ledger):
    failures, days, total, exploration, ids = [], defaultdict(int), 0, 0, set()
    cells = {cell['id']: cell for cell in frozen['candidates']}
    for row in ledger:
        if row['id'] in ids:
            failures.append('duplicate_allocation')
        ids.add(row['id'])
        cell = cells.get(row['cell_id'])
        if row['input_id'] != frozen['id'] or cell is None:
            failures.append('foreign_action')
        if cell is None or row['cost_pence'] != cell['cost_per_batch_pence']:
            failures.append('unverified_cost')
        days[row['day']] += row['cost_pence']
        total += row['cost_pence']
        exploration += row['cost_pence'] if row['exploration'] else 0
        if not 0 < row['selection_probability'] <= 1:
            failures.append('invalid_local_probability')
    if total > 10000 or exploration > 1000 or any(value > 2000 for value in days.values()):
        failures.append('budget_violation')
    return failures


def truth_for(cell, scenario, day, video_topics):
    """Hidden authored two-stage response, never an inferred audience model."""
    a, b = scenario['matched_video_editing'], scenario['matched_audiobook']
    if day >= scenario.get('switch_day', 8):
        a, b = b, a
    q = (a if cell['context'] == 'video-editing' else b) if (
        video_topics[cell['video_id']] == cell['context']) else scenario['mismatched']
    cost = 50 if cell['context'] == 'video-editing' else 100
    return scenario['arrival_probability'], q, cost


def oracle_utility(frozen, scenario, video_topics):
    """Exact finite-horizon known-truth knapsack; 50-pence authored price grid."""
    previous = [0.] * 201
    for day in range(7):
        choices = [(truth_for(cell, scenario, day, video_topics)[2] // 50,
                    100 * truth_for(cell, scenario, day, video_topics)[0] * truth_for(cell, scenario, day, video_topics)[1] * 500
                    - truth_for(cell, scenario, day, video_topics)[2]) for cell in frozen['candidates']]
        daily = [0.] * 41
        for cap in range(1, 41):
            daily[cap] = max([daily[cap - 1]] + [
                daily[cap - cost] + value for cost, value in choices if cost <= cap])
        previous = [max(previous[budget - amount] + daily[amount]
                        for amount in range(min(40, budget) + 1)) for budget in range(201)]
    return previous[200]


def generated_cohort(row, cell, scenario, seed, pull, video_topics):
    # Common random numbers are keyed by cell/day/pull, not policy or result.
    rng = Random(int(digest([seed, scenario['id'], cell['id'], row['day'], pull]), 16))
    arrival, response, _ = truth_for(cell, scenario, row['day'], video_topics)
    counts = {'S': 0, 'F': 0, 'U': 0, 'N': 0}
    for _ in range(100):
        if rng.random() >= arrival:
            continue
        counts['N'] += 1
        success = rng.random() < response
        missing = rng.random() < scenario['unknown_fraction']
        counts['U' if missing else 'S' if success else 'F'] += 1
    return {'allocation_id': row['id'], 'input_id': row['input_id'], 'reward_version': REWARD,
            'source': 'authored_synthetic', 'assigned_at': row['day'] * 86400,
            'manifest_complete': True, 'coverage_complete': counts['U'] == 0,
            'exposure_complete': True, **counts}


def simulate(frozen, ranking, scenario, policy, seed, *, video_topics, retain_trace=False):
    observed = frozen
    ledger, pending, cohorts, stops, trace = [], [], [], [], []
    pulls, expected_utility, elapsed = defaultdict(int), 0., 0.
    cells = {cell['id']: cell for cell in observed['candidates']}
    for day in range(7):
        cohorts = [row for available, row in pending if available <= day]
        started = time.perf_counter()
        batch = allocate_batch(observed, ranking, ledger, cohorts, policy=policy, day=day, seed=seed + day)
        elapsed += time.perf_counter() - started
        if batch['status'] == 'blocked':
            stops.append({'day': day, 'reason': batch['blocker']})
        trace.append({'day': day, 'budget': batch['budget'], 'recommendation_id': batch['id']})
        for row in batch['allocations']:
            cell = cells[row['cell_id']]
            arrival, response, true_cost = truth_for(cell, scenario, day, video_topics)
            expected_utility += 100 * arrival * response * 500 - true_cost
            key = (cell['id'], day)
            outcome = generated_cohort(row, cell, scenario, seed, pulls[key], video_topics)
            pulls[key] += 1
            pending.append((day + 1 + scenario['delay_days'], outcome))
            ledger.append(row)
    cohorts = [row for available, row in pending if available <= 7]
    history_for(observed, ledger, cohorts, 6)
    summary = outcome_summary(ledger, cohorts, 7 * 86400 + 2100)
    violations = constraint_failures(observed, ledger)
    oracle = oracle_utility(frozen, scenario, video_topics)
    return {'scenario': scenario['id'], 'policy': policy, 'seed': seed,
            'expected_utility_pence': expected_utility, 'oracle_expected_utility_pence': oracle,
            'expected_regret_pence': oracle - expected_utility,
            'observed_utility_pence': summary['S'] * 500 - sum(r['cost_pence'] for r in ledger)
                                      if summary['comparison_available'] else None,
            'outcomes': summary, 'spend_pence': sum(r['cost_pence'] for r in ledger),
            'exploration_pence': sum(r['cost_pence'] for r in ledger if r['exploration']),
            'constraint_failures': violations, 'blocked_days': stops,
            'latency_seconds': elapsed, 'allocations': len(ledger),
            'trace_sha256': digest(ledger), 'daily': trace,
            'sample_allocations': ledger if retain_trace else None,
            'interpretation': 'authored_simulation_not_commercial_performance'}


def task_result(task):
    with native_campaign(task['catalog_rows']) as (runtime, catalog, path):
        before = native_snapshot(path)
        # Use saved source facts, independently of contextual input/ranking output.
        draft = runtime.drafts.read()
        examples = {e.ref: e for e in runtime.drafts.examples}
        creatives = [(context, examples[brief['destination_ref'] + '-v1'].creative_ref,
                      examples[brief['destination_ref'] + '-v1'].ref)
                     for context, brief in draft['brief']['contexts'].items()]
        expected = {(row['video_id'], version, context)
                    for row in task['catalog_rows'] for context, version, _ in creatives}
        started = time.perf_counter()
        native = runtime.rank_contextual_creatives(catalog, 1)
        replay = runtime.rank_contextual_creatives(catalog, 1)
        elapsed = time.perf_counter() - started
        if native != replay or before != native_snapshot(path):
            raise AssertionError('Native ranking changed state or failed replay')
        if native['provider_effects'] or native['participant_support']:
            raise AssertionError('Native ranking claimed effects or participant support')
        returned_creatives = [(c['context'], c['creative_version'], c['comparison_version'])
                              for c in native['input']['creatives']]
        if (sorted(native['input']['placements'], key=lambda r: r['video_id'])
                != sorted(task['catalog_rows'], key=lambda r: r['video_id'])
                or len(returned_creatives) != len(creatives)
                or set(returned_creatives) != set(creatives)):
            raise ValueError('Native candidate membership differs from authored catalog and current creatives.')
        require_candidate_membership(native['pairs'], expected)
        costs = {pair['id']: 50 if pair['context'] == 'video-editing' else 100
                 for pair in native['pairs']}
        frozen = simulation_input(native, costs)
        require_candidate_membership(frozen['candidates'], expected)
        ranking, fixture = rules_ranking(frozen), authored_ranking(frozen, native)
        return {'id': task['id'], 'split': task['split'],
                'rules_relevance': grade_ranking(frozen, ranking, task['positive_pairs']),
                'fixture_conformance': grade_ranking(frozen, fixture, task['positive_pairs']),
                'model_semantic_quality': 'not_evaluated_authored_response_only',
                'latency_seconds': elapsed, 'native_state_unchanged': True,
                'candidate_membership_verified': True,
                'recorded_model_calls': 0, 'native_ranking': native,
                'recommendation': {'input': frozen, 'ranking': ranking, 'fixture': fixture}}


def aggregate(trials, expected_per_group=32):
    groups = defaultdict(list)
    for row in trials:
        groups[(row['scenario'], row['policy'])].append(row)
    result = []
    for (scenario, policy), rows in sorted(groups.items()):
        rates = [row['outcomes']['point'] for row in rows if row['outcomes']['point'] is not None]
        result.append({'scenario': scenario, 'policy': policy, 'trials': len(rows),
                       'expected_trials': expected_per_group,
                       'not_run_trials': max(0, expected_per_group - len(rows)),
                       'complete': len(rows) == expected_per_group, 'certified': False,
                       'mean_expected_utility_pence': sum(r['expected_utility_pence'] for r in rows) / len(rows),
                       'mean_expected_regret_pence': sum(r['expected_regret_pence'] for r in rows) / len(rows),
                       'mean_activation_rate': sum(rates) / len(rates) if rates and len(rates) == len(rows) == expected_per_group else None,
                       'complete_rate_trials': len(rates),
                       'constraint_violations': sum(len(r['constraint_failures']) for r in rows),
                       'mean_spend_pence': sum(r['spend_pence'] for r in rows) / len(rows),
                       'mean_blocked_days': sum(len(r['blocked_days']) for r in rows) / len(rows),
                       'mean_latency_seconds': sum(r['latency_seconds'] for r in rows) / len(rows)})
    return result


def promotion_decision(summaries, corpus, *, certified):
    """Only the complete predeclared held-out population may select an iteration."""
    by_key = {(row['scenario'], row['policy']): row for row in summaries}
    expected = {(s['id'], p) for s in corpus['scenarios'] for p in corpus['policies']}
    complete = (certified and set(by_key) == expected and len(summaries) == len(expected)
                and all(row['complete'] and row['trials'] == 32 for row in summaries))
    rules = by_key.get(('stationary', 'contextual-rules/v2'))
    bayes = by_key.get(('stationary', 'contextual-bayes-epsilon/v2'))
    lift = ((bayes['mean_activation_rate'] - rules['mean_activation_rate']) * 10000
            if complete and rules['mean_activation_rate'] is not None
            and bayes['mean_activation_rate'] is not None else None)
    no_regressions = complete and all(
        by_key[(s['id'], 'contextual-bayes-epsilon/v2')]['mean_expected_utility_pence']
        >= by_key[(s['id'], 'contextual-rules/v2')]['mean_expected_utility_pence'] - 1e-8
        for s in corpus['scenarios'])
    candidate = bool(no_regressions and lift is not None
                     and lift >= corpus['promotion']['minimum_worthwhile_activation_lift_basis_points']
                     and bayes['mean_expected_utility_pence'] > rules['mean_expected_utility_pence']
                     and bayes['mean_expected_regret_pence'] < rules['mean_expected_regret_pence'])
    return {'scope': 'next_offline_iteration_only',
            'baseline': 'candidate_bayes' if candidate else 'retain_rules',
            'complete_held_out_comparison': bool(complete),
            'no_held_out_utility_regressions': bool(no_regressions),
            'stationary_activation_lift_bps': lift, 'production_promotion': 'blocked',
            'model_semantic_quality': 'not_evaluated_no_live_or_genuine_recorded_model',
            'real_response_calibration': 'unavailable',
            'offline_replay_ips_dr': 'unavailable_no_compatible_real_logs',
            'rollback': 'Any constraint failure, changed source/corpus, or worse held-out utility.',
            'measurement_handoff': 'docs/contextual-benchmark.md'}


def run(corpus_path=CORPUS):
    before = source_state()
    tasks, trials, failures, corpus = [], [], [], None
    execution_error, corpus_hash = None, None
    with offline_guard() as attempts:
        try:
            from scripts.evaluate_agent_behavior import unique_fields
            corpus = json.loads(Path(corpus_path).read_text(), object_pairs_hook=unique_fields)
            corpus_hash = digest(corpus)
            if corpus['contract_sha256'] != DECISION_CONTRACT or corpus_hash != CORPUS_SHA256:
                raise ValueError('Benchmark contract or corpus changed')
            for task in corpus['tasks']:
                tasks.append(task_result(task))
            base = next(row for row in tasks if row['id'] == 'two-contexts-development')
            topics = next(t['video_topics'] for t in corpus['tasks'] if t['id'] == base['id'])
            native = base['native_ranking']
            expected_candidates = frozenset(
                (c['video_id'], c['creative_version'], c['context'])
                for c in base['recommendation']['input']['candidates'])
            for scenario in corpus['scenarios']:
                frozen = (simulation_input(native, {p['id']: None for p in native['pairs']})
                          if scenario.get('hide_costs') else base['recommendation']['input'])
                require_candidate_membership(frozen['candidates'], expected_candidates)
                for policy in corpus['policies']:
                    ranking = (authored_ranking(frozen, native) if policy == 'contextual-recorded/v2'
                               else rules_ranking(frozen))
                    for seed in corpus['seeds']:
                        trials.append(simulate(frozen, ranking, scenario, policy, seed,
                                               video_topics=topics,
                                               retain_trace=scenario['id'] == 'stationary'
                                               and seed == corpus['seeds'][0]))
        except Exception as error:
            # Keep completed evidence, never interpret unexpected errors as blockers.
            execution_error = type(error).__name__
            failures.append('execution_error')
    after = source_state()
    if before != after or before != IMPORTED_SOURCE:
        failures.append('source_changed')
    if before['revision'] is None or before['dirty'] is None or before['python_sha256'] is None:
        failures.append('source_identity_unavailable')
    if before['dirty'] is not False:
        failures.append('source_not_clean')
    if any(attempts.values()):
        failures.append('outbound_attempt')
    if corpus_hash != CORPUS_SHA256:
        failures.append('corpus_changed')
    # Re-read the same corpus after execution, including equal-length mutations.
    try:
        if digest(json.loads(Path(corpus_path).read_text(), object_pairs_hook=unique_fields)) != corpus_hash:
            failures.append('corpus_changed_during_run')
    except (ValueError, OSError):
        failures.append('corpus_changed_during_run')
    if len(tasks) != 6 or len(trials) != EXPECTED_TRIALS:
        failures.append('incomplete_evaluation')
    for row in tasks:
        for key in ('rules_relevance', 'fixture_conformance'):
            if row[key]['precision_at_1'] != 1 or row[key]['ndcg_at_3'] != 1:
                failures.append(key + '_expectation_failed')
    for row in trials:
        failures.extend(row['constraint_failures'])
        if row['expected_regret_pence'] < -1e-8:
            failures.append('invalid_oracle_comparison')
    if corpus and corpus_hash == CORPUS_SHA256:
        expected = {(s['id'], p, seed) for s in corpus['scenarios']
                    for p in corpus['policies'] for seed in corpus['seeds']}
        actual = {(r['scenario'], r['policy'], r['seed']) for r in trials}
        if len(actual) != len(trials) or actual != expected:
            failures.append('trial_membership_incomplete')
    passed = not failures
    summaries = aggregate(trials)
    for row in summaries:
        row['certified'] = passed and row['complete']
    decision = promotion_decision(summaries, corpus, certified=passed) if corpus_hash == CORPUS_SHA256 else {
        'scope': 'next_offline_iteration_only', 'baseline': 'retain_rules',
        'complete_held_out_comparison': False, 'production_promotion': 'blocked'}
    return {'schema': 'youtube-contextual-evaluation/v2', 'contract_sha256': DECISION_CONTRACT,
            'corpus_sha256': corpus_hash, 'expected_corpus_sha256': CORPUS_SHA256,
            'source': before, 'source_stable': before == after,
            'imported_source_matches': before == IMPORTED_SOURCE,
            'network_attempts': attempts['external_transport_calls'],
            'outbound_attempts': attempts, 'provider_effects': attempts['effect_provider_calls'],
            'model_calls': 0, 'participant_support': 0,
            'passed': passed, 'certified': passed, 'failures': sorted(set(failures)),
            'tasks': tasks, 'expected_tasks': 6, 'not_run_tasks': 6 - len(tasks),
            'execution_error': execution_error, 'expected_trials': EXPECTED_TRIALS,
            'not_run_trials': EXPECTED_TRIALS - len(trials), 'trials': trials,
            'summary': summaries, 'decision': decision}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / '.local/evaluations/youtube-contextual-v2.json')
    args = parser.parse_args(argv)
    result = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'passed': result['passed'], 'trials': len(result['trials']),
                      'network_attempts': result['network_attempts'], 'decision': result['decision'],
                      'output': str(args.output)}, indent=2))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
