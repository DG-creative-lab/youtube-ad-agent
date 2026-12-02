"""Experimental authored simulation only; never a provider or spend authority.

Adapted from donor decisioning v2 at 6bdf118. Native ranking identities and the
qualified-action protocol replace the donor platform's scope/reward contracts.
"""
from math import isfinite
from re import fullmatch

from campaign_agent.domain.fingerprints import package_fingerprint as digest
from campaign_agent.domain.qualified_actions import (
    GRACE_MS, QUALIFIED_ACTION_VERSION, WINDOW_MS, qualified_action_contract, qualified_outcome_projection,
)

DECISION_CONTRACT = digest(qualified_action_contract())
REWARD = QUALIFIED_ACTION_VERSION
POLICIES = ('contextual-rules/v2', 'contextual-bayes-epsilon/v2', 'contextual-recorded/v2')
SAMPLING = 'allocation-prefix-sha256/v2'
MATURITY_SECONDS = (WINDOW_MS + GRACE_MS) // 1000


class SimulationError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code.replace('_', ' '))


def check(condition, code):
    if not condition:
        raise SimulationError(code)


def integer(value, minimum=0):
    return type(value) is int and minimum <= value < 2**53


def draw_index(namespace, label, size):
    """Pure namespaced SHA-256 draw with rejection to avoid modulo bias.

    Version 2 replaces the donor's seeded random.Random stream. Every draw
    depends on the frozen allocation prefix, never mutable process RNG state.
    """
    check(integer(size, 1), 'invalid_sampling_population')
    ceiling = 2**256 - (2**256 % size)
    attempt = 0
    while True:
        value = int(digest([SAMPLING, namespace, label, attempt]), 16)
        if value < ceiling:
            return value % size
        attempt += 1


def unique(rows, key):
    found = {}
    for row in rows:
        check(type(row) is dict and type(row.get(key)) is str
              and 0 < len(row[key]) <= 200, 'invalid_evidence_identity')
        check(row[key] not in found or digest(found[row[key]]) == digest(row), 'conflicting_evidence')
        found[row[key]] = row
    return [found[key] for key in sorted(found)]


def simulation_input(native_ranking, costs_by_pair_id):
    """Attach explicit hypothetical prices to existing authored native pairs."""
    check(type(native_ranking) is dict and native_ranking.get('schema') == 'contextual-ranking/v1',
          'invalid_native_ranking')
    check(native_ranking.get('id') == 'contextual_ranking_' + digest({
        k: v for k, v in native_ranking.items() if k != 'id'}), 'native_ranking_changed')
    native = native_ranking['input']
    check(native.get('id') == 'contextual_input_' + digest({
        k: v for k, v in native.items() if k != 'id'}), 'native_input_changed')
    check(native_ranking.get('mode') == 'offline_deterministic_rules'
          and all(p['source'] == 'synthetic' for p in native['placements'])
          and digest(native_ranking.get('qualified_action_contract')) == DECISION_CONTRACT,
          'authored_simulation_only')
    pairs = native_ranking['pairs']
    expected = {(p['video_id'], c['creative_version'])
                for p in native['placements'] for c in native['creatives']}
    check(len(pairs) == len(expected)
          and {(p['video_id'], p['creative_version']) for p in pairs} == expected,
          'native_pair_coverage_changed')
    creatives = {c['creative_version']: c for c in native['creatives']}
    check(type(costs_by_pair_id) is dict
          and set(costs_by_pair_id) == {p['id'] for p in pairs}, 'simulation_prices_incomplete')
    candidates = []
    for pair in pairs:
        identity = {'input_id': native['id'], 'video_id': pair['video_id'],
                    'creative_version': pair['creative_version']}
        check(pair['id'] == 'contextual_pair_' + digest(identity)
              and pair['context'] == creatives[pair['creative_version']]['context']
              and pair['source'] == 'synthetic', 'native_pair_changed')
        cost = costs_by_pair_id[pair['id']]
        check(cost is None or integer(cost, 1), 'invalid_cost')
        check(integer(pair['fit']) and pair['fit'] <= 100, 'invalid_native_ranking')
        candidates.append({'id': pair['id'], 'video_id': pair['video_id'],
                           'creative_version': pair['creative_version'], 'context': pair['context'],
                           'cost_per_batch_pence': cost, 'native_rules_fit': pair['fit']})
    check(0 < len(candidates) <= 400 and len({c['id'] for c in candidates}) == len(candidates),
          'candidate_set_unavailable')
    frozen = {'schema': 'contextual-allocation-simulation-input/v2',
              'native_ranking_id': native_ranking['id'], 'source_native_input_id': native['id'],
              'contract_sha256': DECISION_CONTRACT, 'reward_version': REWARD,
              'source': 'authored_synthetic', 'price_authority': 'hypothetical_not_provider_quotes',
              'candidates': sorted(candidates, key=lambda c: c['id'])}
    return frozen | {'id': 'simulation_input_' + digest(frozen)}


def checked_input(frozen):
    check(type(frozen) is dict and set(frozen) == {'schema', 'native_ranking_id',
          'source_native_input_id', 'contract_sha256', 'reward_version', 'source',
          'price_authority', 'candidates', 'id'}
          and frozen.get('schema') == 'contextual-allocation-simulation-input/v2'
          and frozen.get('id') == 'simulation_input_' + digest({k: v for k, v in frozen.items() if k != 'id'})
          and frozen.get('contract_sha256') == DECISION_CONTRACT
          and frozen.get('reward_version') == REWARD
          and frozen.get('source') == 'authored_synthetic'
          and frozen.get('price_authority') == 'hypothetical_not_provider_quotes', 'simulation_input_changed')
    candidates = frozen.get('candidates')
    check(type(candidates) is list and 0 < len(candidates) <= 400, 'candidate_set_unavailable')
    seen = set()
    for cell in candidates:
        check(type(cell) is dict and set(cell) == {'id', 'video_id', 'creative_version', 'context',
              'cost_per_batch_pence', 'native_rules_fit'}
              and all(type(cell[k]) is str and 0 < len(cell[k]) <= 200
                      for k in ('id', 'video_id', 'creative_version', 'context'))
              and cell['id'] not in seen and integer(cell['native_rules_fit'])
              and cell['native_rules_fit'] <= 100
              and (cell['cost_per_batch_pence'] is None or integer(cell['cost_per_batch_pence'], 1)),
              'invalid_simulation_candidate')
        seen.add(cell['id'])
    return frozen


def rules_ranking(frozen):
    checked_input(frozen)
    return {'schema': 'contextual-simulation-ranking/v1', 'input_id': frozen['id'],
            'provenance': 'deterministic_rules', 'scores': [
                {'cell_id': c['id'], 'fit': c['native_rules_fit'],
                 'reason': 'Frozen native text relevance; not response probability.'}
                for c in frozen['candidates']]}


def checked_ranking(frozen, ranking):
    checked_input(frozen)
    check(type(ranking) is dict and set(ranking) == {'schema', 'input_id', 'provenance', 'scores'}
          and ranking['schema'] == 'contextual-simulation-ranking/v1'
          and ranking['input_id'] == frozen['id']
          and ranking['provenance'] in ('deterministic_rules', 'authored_model_fixture'), 'invalid_ranking')
    check(type(ranking['scores']) is list and len(ranking['scores']) <= 400, 'invalid_ranking')
    scores = {}
    for row in ranking['scores']:
        check(type(row) is dict and set(row) == {'cell_id', 'fit', 'reason'}
              and type(row['cell_id']) is str and row['cell_id'] not in scores
              and integer(row['fit']) and row['fit'] <= 100
              and type(row['reason']) is str and 0 < len(row['reason']) <= 280, 'invalid_ranking')
        scores[row['cell_id']] = row
    check(set(scores) == {c['id'] for c in frozen['candidates']}, 'ranking_candidate_changed')
    if ranking['provenance'] == 'deterministic_rules':
        check(all(scores[c['id']]['fit'] == c['native_rules_fit'] for c in frozen['candidates']),
              'rules_ranking_changed')
    return scores


def history_for(frozen, allocations, cohorts, day):
    checked_input(frozen)
    check(integer(day) and day < 7, 'planning_period_exhausted')
    check(type(allocations) is list and len(allocations) <= 10000
          and type(cohorts) is list and len(cohorts) <= 10000, 'evidence_limit')
    allocations = unique(allocations, 'id')
    cells = {cell['id']: cell for cell in frozen['candidates']}
    daily, spend, exploration = {}, 0, 0
    for row in allocations:
        check(set(row) == {'input_id', 'cell_id', 'day', 'sampling', 'decision_id',
              'reward_version', 'policy_version', 'ranking_sha256', 'decision_seed',
              'cost_pence', 'impressions', 'exploration', 'selection_probability', 'id'},
              'invalid_allocation')
        check(row['input_id'] == frozen['id'] and row['cell_id'] in cells
              and row['reward_version'] == REWARD and row['policy_version'] in POLICIES
              and row.get('sampling') == SAMPLING
              and type(row.get('decision_id')) is str
              and fullmatch(r'decision_[0-9a-f]{64}', row['decision_id'])
              and type(row['ranking_sha256']) is str and fullmatch(r'[0-9a-f]{64}', row['ranking_sha256'])
              and integer(row['decision_seed']), 'allocation_version_changed')
        check(integer(row['day']) and row['day'] <= day and row['impressions'] == 100
              and type(row['impressions']) is int and type(row['exploration']) is bool, 'invalid_allocation')
        check(integer(row['cost_pence'], 1)
              and row['cost_pence'] == cells[row['cell_id']]['cost_per_batch_pence'], 'allocation_cost_changed')
        probability = row['selection_probability']
        check(type(probability) in (float, int) and isfinite(probability)
              and 0 < probability <= 1, 'invalid_selection_probability')
        check(row['id'] == 'allocation_' + digest({k: v for k, v in row.items() if k != 'id'}),
              'allocation_receipt_changed')
        daily[row['day']] = daily.get(row['day'], 0) + row['cost_pence']
        spend += row['cost_pence']
        exploration += row['cost_pence'] if row['exploration'] else 0
    check(spend <= 10000 and exploration <= 1000 and all(value <= 2000 for value in daily.values()),
          'budget_exhausted_or_invalid')
    known = {row['id']: row for row in allocations}
    cohorts = unique(cohorts, 'allocation_id')
    for row in cohorts:
        check(set(row) == {'allocation_id', 'input_id', 'reward_version', 'source',
              'assigned_at', 'S', 'F', 'U', 'N', 'manifest_complete', 'coverage_complete',
              'exposure_complete'}, 'invalid_outcome_counts')
        check(row['allocation_id'] in known and row['input_id'] == frozen['id']
              and row['reward_version'] == REWARD and row['source'] == 'authored_synthetic',
              'outcome_lineage_changed')
        check(all(integer(row[key]) for key in ('S', 'F', 'U', 'N', 'assigned_at'))
              and row['S'] + row['F'] + row['U'] == row['N'] <= 100
              and row['assigned_at'] == known[row['allocation_id']]['day'] * 86400,
              'invalid_outcome_counts')
        check(type(row['manifest_complete']) is bool and type(row['coverage_complete']) is bool
              and type(row['exposure_complete']) is bool
              and not (row['coverage_complete'] and row['U']),
              'invalid_outcome_coverage')
    return allocations, cohorts, daily, spend, exploration


def summarize_cohort(row, now):
    check(integer(now), 'invalid_observation_time')
    mature = now >= row['assigned_at'] + MATURITY_SECONDS
    projection = qualified_outcome_projection(
        successes=row['S'], failures=row['F'], unknown=row['U'], population=row['N'],
        mature=mature, manifest_complete=row['manifest_complete'],
        coverage_complete=row['coverage_complete'])
    return {'point': projection['point_rate'], 'bounds': projection['missing_outcome_bounds'],
            'simulation_posterior_eligible': projection['cohort_complete'], 'mature': mature,
            'real_participant_support': 0}


def outcome_summary(allocations, cohorts, now):
    check(integer(now), 'invalid_observation_time')
    allocations, cohorts = unique(allocations, 'id'), unique(cohorts, 'allocation_id')
    check({row['allocation_id'] for row in cohorts} <= {row['id'] for row in allocations},
          'outcome_lineage_changed')
    for row in cohorts:
        summarize_cohort(row, now)
    observed = {row['allocation_id']: row for row in cohorts}
    covered = {row['id'] for row in allocations} == set(observed)
    s, f, u, n = (sum(row[key] for row in cohorts) for key in ('S', 'F', 'U', 'N'))
    population_known = covered and all(row['manifest_complete'] for row in cohorts)
    known = population_known and n > 0 and all(now >= row['assigned_at'] + MATURITY_SECONDS for row in cohorts)
    complete = known and u == 0 and all(row['coverage_complete'] for row in cohorts)
    return {'S': s, 'F': f, 'U': u, 'N': n if population_known else None, 'reported_N': n,
            'counts_scope': 'complete_manifest' if population_known else 'reported_rows_only',
            'all_allocations_reported': covered,
            'point': s / n if complete else None,
            'bounds': [s / n, (s + u) / n] if known else None,
            'comparison_available': complete}


def beliefs_for(frozen, allocations, cohorts, now):
    check(integer(now), 'invalid_observation_time')
    allocations, cohorts, *_ = history_for(frozen, allocations, cohorts, min(now // 86400, 6))
    by_id = {row['id']: row for row in allocations}
    observed = {row['allocation_id']: row for row in cohorts}
    result = {cell['id']: {'partial_reported_impressions': 0, 'partial_reported_arrivals': 0,
                          'partial_counts_scope': 'available_mature_reports_only_not_estimation',
                          'traffic_impressions': 0, 'traffic_arrivals': 0, 'traffic_cohort_ids': [],
                          'alpha': 1, 'beta': 1, 'support': 0, 'cohort_ids': []}
              for cell in frozen['candidates']}
    for row in cohorts:
        allocation = by_id[row['allocation_id']]
        belief = result[allocation['cell_id']]
        # Partial reported counts are visible, but never used for valuation.
        if now >= row['assigned_at'] + MATURITY_SECONDS:
            belief['partial_reported_impressions'] += allocation['impressions']
            belief['partial_reported_arrivals'] += row['N']
    # Both traffic estimation and response learning use the full frozen
    # cell/day membership. A high-arrival subset must not steer allocation.
    groups = {}
    for allocation in allocations:
        groups.setdefault((allocation['cell_id'], allocation['day']), []).append(allocation['id'])
    for (cell_id, day), members in groups.items():
        if now < (day + 1) * 86400 or any(member not in observed for member in members):
            continue
        rows = [observed[member] for member in members]
        belief = result[cell_id]
        cohort_id = 'cohort_' + digest({
            'input_id': frozen['id'], 'cell_id': cell_id, 'day': day, 'members': sorted(members)})
        if all(row['manifest_complete'] and row['exposure_complete']
               and now >= row['assigned_at'] + MATURITY_SECONDS for row in rows):
            belief['traffic_impressions'] += sum(by_id[member]['impressions'] for member in members)
            belief['traffic_arrivals'] += sum(row['N'] for row in rows)
            belief['traffic_cohort_ids'].append(cohort_id)
        if (not all(row['manifest_complete'] and row['coverage_complete'] and row['U'] == 0
                    and now >= row['assigned_at'] + MATURITY_SECONDS for row in rows)
                or sum(row['N'] for row in rows) == 0):
            continue
        belief['alpha'] += sum(row['S'] for row in rows)
        belief['beta'] += sum(row['F'] for row in rows)
        belief['support'] += sum(row['N'] for row in rows)
        belief['cohort_ids'].append(cohort_id)
    for belief in result.values():
        a, b = belief['alpha'], belief['beta']
        belief['posterior_mean'] = a / (a + b) if belief['support'] else None
        belief['posterior_sd'] = (a * b / ((a + b) ** 2 * (a + b + 1))) ** .5 if belief['support'] else None
        belief['cohort_ids'].sort()
        belief['traffic_cohort_ids'].sort()
    return result


def allocate_batch(frozen, ranking, allocations, cohorts, *, policy, day, seed):
    check(policy in POLICIES and integer(seed), 'unsupported_decision_policy')
    scores = checked_ranking(frozen, ranking)
    check((policy == 'contextual-recorded/v2') == (ranking.get('provenance') == 'authored_model_fixture'),
          'ranking_policy_mismatch')
    allocations, cohorts, daily, spend, exploration = history_for(frozen, allocations, cohorts, day)
    beliefs = beliefs_for(frozen, allocations, cohorts, day * 86400)
    planned, today, stop_reason = [], daily.get(day, 0), None
    issued_fingerprints = [digest(row) for row in allocations]
    supported = {cell: {key: b[key] for key in ('alpha', 'beta', 'traffic_impressions', 'traffic_arrivals')}
                 for cell, b in beliefs.items()}
    rejected = [{'cell_id': cell['id'], 'reason': 'cost_unavailable'} for cell in frozen['candidates']
                if cell['cost_per_batch_pence'] is None]
    while today < 2000 and spend < 10000:
        eligible = [cell for cell in frozen['candidates'] if scores[cell['id']]['fit'] > 0
                    and cell['cost_per_batch_pence'] is not None
                    and cell['cost_per_batch_pence'] <= min(2000 - today, 10000 - spend)]
        known = [cell for cell in eligible if beliefs[cell['id']]['support'] > 0
                 and beliefs[cell['id']]['traffic_impressions'] > 0]
        def value(cell):
            b = beliefs[cell['id']]
            if policy != 'contextual-bayes-epsilon/v2':
                return scores[cell['id']]['fit']
            qualified = 100 * b['traffic_arrivals'] / b['traffic_impressions'] * b['alpha'] / (b['alpha'] + b['beta'])
            return (500 * qualified - cell['cost_per_batch_pence']) / cell['cost_per_batch_pence']
        known = [cell for cell in known if value(cell) > 0]
        greedy = sorted(known, key=lambda cell: (-value(cell), cell['id']))[0] if known else None
        alternatives = [cell for cell in eligible if cell != greedy
                        and cell['cost_per_batch_pence'] <= 1000 - exploration]
        if greedy is None and not alternatives:
            relevant = [cell for cell in frozen['candidates'] if scores[cell['id']]['fit'] > 0]
            if not relevant:
                stop_reason = 'no_relevant_candidates'
            elif all(cell['cost_per_batch_pence'] is None for cell in relevant):
                stop_reason = 'cost_unavailable'
            elif not eligible:
                stop_reason = 'no_affordable_candidate'
            elif not any(beliefs[cell['id']]['support'] for cell in eligible):
                stop_reason = 'insufficient_evidence_exploration_exhausted'
            elif not any(beliefs[cell['id']]['support'] and beliefs[cell['id']]['traffic_impressions']
                         for cell in eligible):
                stop_reason = 'complete_traffic_evidence_unavailable'
            else:
                stop_reason = 'nonpositive_expected_utility_or_insufficient_exploration_budget'
            break
        epsilon = .1 if alternatives and greedy else 1 if alternatives else 0
        # A per-allocation namespace resumes identically across call partitions.
        # Raw/partial traffic is deliberately excluded from the decision basis.
        decision_id = 'decision_' + digest({
            'sampling': SAMPLING, 'input_id': frozen['id'], 'policy': policy, 'day': day,
            'seed': seed, 'ranking_sha256': digest(ranking), 'supported': supported,
            'issued_fingerprints': sorted(issued_fingerprints)})
        exploring = bool(epsilon == 1 or (epsilon == .1 and draw_index(decision_id, 'epsilon', 10) == 0))
        selected = alternatives[draw_index(decision_id, 'candidate', len(alternatives))] if exploring else greedy
        probability = epsilon / len(alternatives) if exploring else 1 - epsilon
        cost = selected['cost_per_batch_pence']
        row = {'input_id': frozen['id'], 'cell_id': selected['id'], 'day': day,
               'sampling': SAMPLING, 'decision_id': decision_id,
               'reward_version': REWARD, 'policy_version': policy,
               'ranking_sha256': digest(ranking), 'decision_seed': seed,
               'cost_pence': cost, 'impressions': 100, 'exploration': exploring,
               'selection_probability': probability}
        row['id'] = 'allocation_' + digest(row)
        planned.append(row)
        issued_fingerprints.append(digest(row))
        spend, today = spend + cost, today + cost
        exploration += cost if exploring else 0
    summary = outcome_summary(allocations, cohorts, day * 86400)
    stop_reason = stop_reason or ('total_budget_exhausted' if spend >= 10000 else 'daily_budget_exhausted')
    payload = {'schema': 'contextual-allocation-simulation/v2', 'input': frozen, 'ranking': ranking,
               'policy_version': policy, 'reward_version': REWARD, 'day': day, 'seed': seed,
               'status': 'reviewable' if planned else 'blocked',
               'blocker': None if planned else stop_reason, 'stop_reason': stop_reason,
               'approval': 'not_granted', 'authority': 'none', 'mode': 'offline_authored',
               'evidence_class': 'authored_synthetic_only', 'real_participant_support': 0,
               'live_blockers': ['no_runtime_allocation_command', 'synthetic_prices_and_outcomes_only',
                                 'real_participant_measurement_not_installed'],
               'allocations': planned, 'beliefs': beliefs, 'rejected_candidates': rejected,
               'budget': {'currency': 'GBP', 'total_pence': spend, 'today_pence': today,
                          'exploration_pence': exploration, 'authority': 'simulation_only'},
               'historical_outcomes': summary,
               'outcome_comparison_available': summary['comparison_available'],
               'provider_effects': 0, 'response_calibration': 'unavailable_no_real_outcomes',
               'offline_replay_ips_dr': 'unavailable_no_compatible_real_logs'}
    return payload | {'id': 'recommendation_' + digest(payload)}
