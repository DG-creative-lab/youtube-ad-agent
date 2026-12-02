"""Known synthetic counts, complete membership and allocation continuation invariants."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from campaign_agent.domain.contextual_allocation import (
    DECISION_CONTRACT, POLICIES, REWARD, SAMPLING, SimulationError, allocate_batch,
    beliefs_for, draw_index, history_for, outcome_summary, rules_ranking, simulation_input, summarize_cohort,
)
from campaign_agent.domain.contextual_ranking import contextual_input, rank_contextual_input
from campaign_agent.domain.fingerprints import package_fingerprint as digest


def native_ranking():
    package = {'groups': [
        {'context': context, 'title': title, 'creative_version': context + '-creative-v1',
         'comparison_version': context + '-comparison-v1',
         'content': {'preview_sha256': digest(context), 'takes': [{'sha256': digest(title)}]}}
        for context, title in [('video-editing', 'Video editing'), ('audiobook', 'Audiobook production')]]}
    rows = [{'video_id': video, 'description': text, 'source': 'synthetic',
             'source_reference': 'authored independent test catalog'} for video, text in [
                 ('SAMPLE00001', 'Video editing tutorial'), ('SAMPLE00002', 'Audiobook production tutorial')]]
    return rank_contextual_input(contextual_input(
        scope={'client_id': 'authored-client', 'brand_id': 'authored-brand'},
        campaign={'campaign_id': 'authored-campaign', 'revision': 1}, catalog_id='c' * 32,
        catalog_rows=rows, package=package))


def frozen_input():
    ranking = native_ranking()
    return simulation_input(ranking, {p['id']: 50 if p['context'] == 'video-editing' else 100
                                     for p in ranking['pairs']})


class ContextualAllocationTests(unittest.TestCase):
    def setUp(self):
        self.frozen = frozen_input()
        self.ranking = rules_ranking(self.frozen)
        self.first = self.allocate()
        self.ledger = self.first['allocations']

    def allocate(self, ledger=None, cohorts=None, day=0, seed=31, frozen=None, ranking=None):
        return allocate_batch(frozen or self.frozen, ranking or self.ranking,
                              ledger or [], cohorts or [], policy=POLICIES[1], day=day, seed=seed)

    def cohort(self, allocation=None, **changes):
        allocation = allocation or self.ledger[0]
        return {'allocation_id': allocation['id'], 'input_id': self.frozen['id'],
                'reward_version': REWARD, 'source': 'authored_synthetic',
                'assigned_at': allocation['day'] * 86400, 'S': 1, 'F': 1, 'U': 0, 'N': 2,
                'manifest_complete': True, 'coverage_complete': True, 'exposure_complete': True, **changes}

    def issue(self, name, **changes):
        row = self.ledger[0] | {'decision_id': 'decision_' + digest(name), **changes}
        row['id'] = 'allocation_' + digest({k: v for k, v in row.items() if k != 'id'})
        return row

    def assert_error(self, code, callback):
        with self.assertRaises(SimulationError) as error:
            callback()
        self.assertEqual(error.exception.code, code)

    def test_namespaced_sampler_rejects_biased_tail_instead_of_using_modulo(self):
        with patch('campaign_agent.domain.contextual_allocation.digest', side_effect=['f' * 64, '0' * 64]):
            self.assertEqual(draw_index('authored-prefix', 'candidate', 10), 0)
        self.assertEqual(draw_index('authored-prefix', 'candidate', 10),
                         draw_index('authored-prefix', 'candidate', 10))

    def test_freeze_binds_native_source_current_pairs_prices_and_qualified_contract(self):
        native = native_ranking()
        self.assertEqual(self.frozen, frozen_input())
        self.assertEqual(self.frozen['contract_sha256'], DECISION_CONTRACT)
        self.assertEqual({c['id'] for c in self.frozen['candidates']}, {p['id'] for p in native['pairs']})
        self.assertNotIn('arrival_probability', str(self.frozen))
        self.assertNotIn('positive_pairs', str(self.frozen))
        prices = {p['id']: 50 for p in native['pairs']}
        self.assertNotEqual(simulation_input(native, prices)['id'], self.frozen['id'])
        self.assert_error('simulation_prices_incomplete', lambda: simulation_input(native, {}))
        self.assert_error('invalid_cost', lambda: simulation_input(native, dict.fromkeys(prices, True)))
        changed = deepcopy(native);changed['pairs'].pop()
        self.assert_error('native_ranking_changed', lambda: simulation_input(changed, prices))
        changed['id'] = 'contextual_ranking_' + digest({k: v for k, v in changed.items() if k != 'id'})
        self.assert_error('native_pair_coverage_changed', lambda: simulation_input(changed, prices))
        changed = deepcopy(native)
        changed['input']['placements'][0]['source'] = 'licensed'
        changed['input']['id'] = 'contextual_input_' + digest({
            k: v for k, v in changed['input'].items() if k != 'id'})
        changed['id'] = 'contextual_ranking_' + digest({k: v for k, v in changed.items() if k != 'id'})
        self.assert_error('authored_simulation_only', lambda: simulation_input(changed, prices))

    def test_ranking_cannot_add_foreign_duplicate_missing_scores_or_claim_authority(self):
        for change in [lambda r: r['scores'].pop(),
                       lambda r: r['scores'].append(deepcopy(r['scores'][0])),
                       lambda r: r['scores'][0].update(cell_id='foreign'),
                       lambda r: r['scores'][0].update(fit=True),
                       lambda r: r.update(authority='approved')]:
            ranking = deepcopy(self.ranking);change(ranking)
            with self.subTest(ranking=ranking), self.assertRaises(SimulationError):
                self.allocate(ranking=ranking)
        self.assert_error('ranking_policy_mismatch', lambda: allocate_batch(
            self.frozen, self.ranking, [], [], policy=POLICIES[2], day=0, seed=0))

    def test_missing_reports_never_refund_exploration_or_create_population_rates(self):
        self.assertEqual(self.first['budget']['total_pence'], 1000)
        self.assertEqual(self.first['budget']['exploration_pence'], 1000)
        blocked = self.allocate(self.ledger, day=1)
        self.assertEqual(blocked['allocations'], [])
        self.assertEqual(blocked['budget']['total_pence'], 1000)
        self.assertEqual(blocked['blocker'], 'insufficient_evidence_exploration_exhausted')
        self.assertIsNone(blocked['historical_outcomes']['N'])
        self.assertIsNone(blocked['historical_outcomes']['point'])
        self.assertEqual(blocked['real_participant_support'], 0)
        self.assertEqual(blocked['authority'], 'none')
        self.assertEqual(blocked['budget']['authority'], 'simulation_only')

    def test_unknown_prices_block_without_substituting_a_free_cost(self):
        ranking = native_ranking()
        missing = simulation_input(ranking, {p['id']: None for p in ranking['pairs']})
        result = self.allocate(frozen=missing, ranking=rules_ranking(missing))
        self.assertEqual(result['allocations'], [])
        self.assertEqual(result['blocker'], 'cost_unavailable')
        self.assertEqual(result['budget']['total_pence'], 0)

    def test_no_relevant_pairs_block_instead_of_exploring_irrelevant_inventory(self):
        native = native_ranking()
        for pair in native['pairs']:
            pair['fit'] = 0
        native['id'] = 'contextual_ranking_' + digest({k: v for k, v in native.items() if k != 'id'})
        frozen = simulation_input(native, {p['id']: 50 for p in native['pairs']})
        result = self.allocate(frozen=frozen, ranking=rules_ranking(frozen))
        self.assertEqual(result['blocker'], 'no_relevant_candidates')
        self.assertEqual(result['allocations'], [])
        self.assertEqual(result['budget']['total_pence'], 0)

    def test_complete_mature_cohorts_resume_with_separate_daily_and_total_caps(self):
        history = self.ledger[:]
        cohorts = [self.cohort(r) for r in history]
        for day in range(1, 7):
            batch = self.allocate(history, cohorts, day=day)
            self.assertLessEqual(batch['budget']['today_pence'], 2000)
            self.assertLessEqual(batch['budget']['total_pence'], 10000)
            self.assertEqual(batch['budget']['exploration_pence'], 1000)
            history += batch['allocations']
            cohorts += [self.cohort(r) for r in batch['allocations']]
        self.assertEqual(sum(r['cost_pence'] for r in history), 10000)

    def test_response_and_traffic_require_full_closed_cell_day_membership_separately(self):
        first, second = self.issue('first'), self.issue('second')
        cell = first['cell_id']
        ledger = [first, second]
        normal = [self.cohort(first), self.cohort(second)]
        empty = lambda rows, now=86400: beliefs_for(self.frozen, ledger, rows, now)[cell]
        self.assertEqual(empty(normal, 86399)['support'], 0)
        self.assertEqual(empty(normal[:1])['support'], 0)
        self.assertEqual(empty(normal[:1])['traffic_impressions'], 0)
        complete = empty(normal)
        self.assertEqual((complete['alpha'], complete['beta'], complete['support']), (3, 3, 4))
        self.assertEqual((complete['traffic_impressions'], complete['traffic_arrivals']), (200, 4))
        unknown = [normal[0], self.cohort(second, S=0, F=0, U=2, coverage_complete=False)]
        self.assertEqual(empty(unknown)['support'], 0)
        self.assertEqual(empty(unknown)['traffic_arrivals'], 4)
        for flag in ('manifest_complete', 'exposure_complete'):
            rows = deepcopy(normal);rows[1][flag] = False
            with self.subTest(flag=flag):
                self.assertEqual(empty(rows)['traffic_impressions'], 0)
                self.assertEqual(empty(rows)['support'], 0 if flag == 'manifest_complete' else 4)

    def test_empty_arrivals_support_exposure_estimation_without_response_learning(self):
        first = self.ledger[0]
        b = beliefs_for(self.frozen, [first], [self.cohort(S=0, F=0, N=0)], 86400)[first['cell_id']]
        self.assertEqual((b['traffic_impressions'], b['traffic_arrivals']), (100, 0))
        self.assertEqual(b['support'], 0)
        self.assertIsNone(b['posterior_mean'])

    def test_high_arrival_partial_day_cannot_change_estimates_or_conditional_choices(self):
        older = self.ledger[0]
        high = self.issue('high', day=1, exploration=False)
        missing = self.issue('missing', day=1, exploration=False)
        history = self.ledger + [high, missing]
        complete = [self.cohort(r) for r in self.ledger]
        partial = complete + [self.cohort(high, S=50, F=50, N=100)]
        before = self.allocate(history, complete, day=2)
        after = self.allocate(history, partial, day=2)
        self.assertEqual(before['allocations'], after['allocations'])
        b = after['beliefs'][older['cell_id']]
        self.assertGreater(b['partial_reported_arrivals'], b['traffic_arrivals'])
        self.assertEqual(before['beliefs'][older['cell_id']]['traffic_arrivals'], b['traffic_arrivals'])

    def test_split_reordered_and_duplicate_histories_preserve_exact_draws_and_probabilities(self):
        older, rows = self.ledger[:1], [self.cohort()]
        seen = set()
        for seed in range(32):
            full = self.allocate(older, rows, day=1, seed=seed)
            for count in (1, 4, 7):
                if count >= len(full['allocations']):
                    continue
                prefix = older + full['allocations'][:count]
                resumed = self.allocate(prefix, rows, day=1, seed=seed)
                canonical = self.allocate(list(reversed(prefix)) + older, rows + rows, day=1, seed=seed)
                self.assertEqual(resumed['allocations'], full['allocations'][count:])
                self.assertEqual(canonical['allocations'], resumed['allocations'])
            first = full['allocations'][0]
            seen.add(first['exploration'])
            relevant = sum(c['native_rules_fit'] > 0 for c in self.frozen['candidates'])
            self.assertAlmostEqual(first['selection_probability'], .1 / (relevant - 1)
                                   if first['exploration'] else .9)
        self.assertEqual(seen, {False, True})

    def test_exact_evidence_deduplication_conflicts_and_receipt_content_fences(self):
        first, row = self.ledger[0], self.cohort()
        allocations, cohorts, *_ = history_for(self.frozen, [first] * 2, [row] * 2, 1)
        self.assertEqual((len(allocations), len(cohorts)), (1, 1))
        self.assert_error('conflicting_evidence', lambda: history_for(
            self.frozen, [first], [row, row | {'S': 2, 'F': 0}], 1))
        self.assert_error('allocation_receipt_changed', lambda: history_for(
            self.frozen, [first | {'exploration': False}], [], 1))

    def test_version_foreign_input_invalid_count_and_unknown_as_complete_are_rejected(self):
        first, row = self.ledger[0], self.cohort()
        for change in ({'policy_version': 'contextual-bayes-epsilon/v1'}, {'input_id': 'foreign'},
                       {'sampling': 'allocation-prefix-sha256/v1'}, {'reward_version': 'instruction-beta-v1'},
                       {'cost_pence': True}, {'decision_seed': True}):
            with self.subTest(change=change), self.assertRaises(SimulationError):
                history_for(self.frozen, [first | change], [], 1)
        for change in ({'source': 'participant'}, {'reward_version': 'instruction-beta-v1'},
                       {'S': True}, {'N': 3}, {'assigned_at': 1},
                       {'S': 0, 'F': 0, 'U': 2}):
            with self.subTest(change=change), self.assertRaises(SimulationError):
                history_for(self.frozen, [first], [row | change], 1)

    def test_missing_immature_unknown_and_empty_outcomes_cannot_certify_point_rates(self):
        first, row = self.ledger[0], self.cohort()
        self.assertIsNone(summarize_cohort(row, 2099)['point'])
        self.assertEqual(summarize_cohort(row, 2100)['point'], .5)
        unknown = self.cohort(S=1, F=0, U=1, coverage_complete=False)
        self.assertEqual(summarize_cohort(unknown, 2100)['bounds'], [.5, 1.])
        self.assertFalse(summarize_cohort(unknown, 2100)['simulation_posterior_eligible'])
        partial = outcome_summary(self.ledger, [row], 86400)
        self.assertIsNone(partial['point']);self.assertIsNone(partial['bounds'])
        self.assertEqual(outcome_summary([first], [row], 86400)['point'], .5)
        for change in ({'manifest_complete': False}, {'S': 0, 'F': 0, 'N': 0}):
            self.assertIsNone(summarize_cohort(row | change, 86400)['point'])


if __name__ == '__main__':
    unittest.main()
