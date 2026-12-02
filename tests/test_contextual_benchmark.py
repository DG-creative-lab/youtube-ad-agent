"""Independent native relevance and truthful synthetic evaluation evidence."""
from copy import deepcopy
import json
from math import log2
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from campaign_agent.application import contextual_ranking
from campaign_agent.domain.contextual_allocation import simulation_input, rules_ranking
from scripts import evaluate_youtube_contextual as evaluation


class ContextualBenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus = json.loads(evaluation.CORPUS.read_text())
        cls.task = cls.corpus['tasks'][2]
        cls.result = evaluation.task_result(cls.task)
        cls.frozen = cls.result['recommendation']['input']
        cls.topics = cls.task['video_topics']

    def test_six_development_and_held_out_cases_use_real_native_ranker(self):
        real = contextual_ranking.rank_contextual_input
        with patch.object(contextual_ranking, 'rank_contextual_input', wraps=real) as rank:
            results = [evaluation.task_result(t) for t in self.corpus['tasks']]
        self.assertEqual(rank.call_count, 12)  # each genuine command is replayed
        self.assertEqual([r['split'] for r in results].count('held_out'), 3)
        for result in results:
            self.assertTrue(result['native_state_unchanged'])
            self.assertEqual(result['rules_relevance']['precision_at_1'], 1)
            self.assertEqual(result['rules_relevance']['ndcg_at_3'], 1)
            self.assertEqual(result['fixture_conformance']['ndcg_at_3'], 1)
            native = result['native_ranking']
            self.assertEqual(len(native['input']['creatives']), 2)
            self.assertEqual(native['authority'], 'none')
            self.assertEqual(native['approval'], 'not_granted')

    def test_wrong_valid_ranking_is_rejected_by_independent_grader(self):
        ranking = deepcopy(self.result['recommendation']['fixture'])
        cells = {c['id']: c for c in self.frozen['candidates']}
        for row in ranking['scores']:
            cell = cells[row['cell_id']]
            row['fit'] = 0 if [cell['video_id'], cell['context']] in self.task['positive_pairs'] else 100
        grade = evaluation.grade_ranking(self.frozen, ranking, self.task['positive_pairs'])
        self.assertEqual(grade['precision_at_1'], 0)
        self.assertEqual(grade['ndcg_at_3'], 0)

    def test_missing_positive_remains_in_the_ideal_relevance_denominator(self):
        frozen = deepcopy(self.frozen)
        frozen['candidates'] = [c for c in frozen['candidates'] if c['video_id'] != 'BENCH000002']
        frozen['id'] = 'simulation_input_' + evaluation.digest({
            k: v for k, v in frozen.items() if k != 'id'})
        grade = evaluation.grade_ranking(frozen, rules_ranking(frozen), self.task['positive_pairs'])
        self.assertEqual(grade['precision_at_1'], 1)
        self.assertAlmostEqual(grade['ndcg_at_3'], 1 / (1 + 1 / log2(3)))
        self.assertEqual(grade['positive_candidates'], 2)

    def test_omitted_best_video_cannot_certify_trials_or_shrink_the_oracle(self):
        real = contextual_ranking.contextual_input
        def omit_video(**kwargs):
            kwargs['catalog_rows'] = [r for r in kwargs['catalog_rows'] if r['video_id'] != 'BENCH000002']
            return real(**kwargs)
        identity = evaluation.source_state() | {'dirty': False}
        with patch.object(contextual_ranking, 'contextual_input', side_effect=omit_video), \
             patch.object(evaluation, 'source_state', return_value=identity), \
             patch.object(evaluation, 'IMPORTED_SOURCE', identity), \
             patch.object(evaluation, 'simulate', wraps=evaluation.simulate) as simulate:
            report = evaluation.run()
        self.assertFalse(report['certified'])
        self.assertFalse(report['passed'])
        self.assertEqual(report['execution_error'], 'ValueError')
        self.assertEqual(len(report['trials']), 0)
        self.assertEqual(report['not_run_trials'], 576)
        self.assertFalse(report['decision']['complete_held_out_comparison'])
        simulate.assert_not_called()

    def test_authored_negative_rows_and_current_creatives_are_required_independently(self):
        real = contextual_ranking.contextual_input
        for omitted in ('negative_video', 'creative'):
            def omit(**kwargs):
                if omitted == 'negative_video':
                    kwargs['catalog_rows'] = [r for r in kwargs['catalog_rows']
                                              if r['video_id'] != 'BENCH000099']
                else:
                    kwargs['package'] = deepcopy(kwargs['package'])
                    kwargs['package']['groups'] = [g for g in kwargs['package']['groups']
                                                    if g['context'] != 'audiobook']
                return real(**kwargs)
            with self.subTest(omitted=omitted), \
                 patch.object(contextual_ranking, 'contextual_input', side_effect=omit), \
                 self.assertRaisesRegex(ValueError, 'candidate membership'):
                evaluation.task_result(self.corpus['tasks'][0])

    def test_simulation_adapter_cannot_drop_candidates_after_native_validation(self):
        real = evaluation.simulation_input
        def omit(*args, **kwargs):
            frozen = real(*args, **kwargs)
            frozen['candidates'] = [c for c in frozen['candidates'] if c['video_id'] != 'BENCH000002']
            frozen['id'] = 'simulation_input_' + evaluation.digest({
                k: v for k, v in frozen.items() if k != 'id'})
            return frozen
        with patch.object(evaluation, 'simulation_input', side_effect=omit), \
             self.assertRaisesRegex(ValueError, 'candidate membership'):
            evaluation.task_result(self.task)

    def test_missing_price_rebuild_cannot_drop_previously_validated_candidates(self):
        real = evaluation.simulation_input
        def omit_only_missing_prices(native, costs):
            frozen = real(native, costs)
            if all(cost is None for cost in costs.values()):
                frozen['candidates'] = [c for c in frozen['candidates']
                                        if c['video_id'] != 'BENCH000002']
                frozen['id'] = 'simulation_input_' + evaluation.digest({
                    k: v for k, v in frozen.items() if k != 'id'})
            return frozen
        identity = evaluation.source_state() | {'dirty': False}
        with patch.object(evaluation, 'simulation_input', side_effect=omit_only_missing_prices), \
             patch.object(evaluation, 'source_state', return_value=identity), \
             patch.object(evaluation, 'IMPORTED_SOURCE', identity):
            report = evaluation.run()
        self.assertFalse(report['passed'])
        self.assertFalse(report['certified'])
        self.assertEqual(report['execution_error'], 'ValueError')
        self.assertEqual(len(report['tasks']), 6)
        self.assertEqual(len(report['trials']), 384)
        self.assertEqual(report['not_run_trials'], 192)
        self.assertFalse(any(t['scenario'] == 'missing-cost' for t in report['trials']))
        self.assertTrue(all(not s['certified'] for s in report['summary']))
        self.assertFalse(report['decision']['complete_held_out_comparison'])

    def test_native_wrong_ranking_is_observable_not_a_self_graded_fixture(self):
        real = contextual_ranking.rank_contextual_input
        def wrong(frozen):
            result = real(frozen)
            for pair in result['pairs']:
                pair['fit'] = 100 - pair['fit']
            result['id'] = 'contextual_ranking_' + evaluation.digest({
                k: v for k, v in result.items() if k != 'id'})
            return result
        with patch.object(contextual_ranking, 'rank_contextual_input', side_effect=wrong):
            result = evaluation.task_result(self.task)
        self.assertEqual(result['rules_relevance']['precision_at_1'], 0)
        self.assertEqual(result['fixture_conformance']['precision_at_1'], 1)

    def test_truth_labels_do_not_enter_ranker_or_allocator_and_native_ids_replay(self):
        self.assertEqual(evaluation.task_result(self.task)['recommendation']['input'], self.frozen)
        inputs = json.dumps([self.result['native_ranking']['input'], self.frozen,
                             self.result['recommendation']['fixture']])
        for hidden in ('positive_pairs', 'video_topics', 'arrival_probability',
                       'matched_video_editing', 'matched_audiobook', 'unknown_fraction'):
            self.assertNotIn(hidden, inputs)
        native_ids = {p['id'] for p in self.result['native_ranking']['pairs']}
        self.assertEqual({c['id'] for c in self.frozen['candidates']}, native_ids)
        self.assertEqual(self.frozen['source_native_input_id'], self.result['native_ranking']['input']['id'])
        self.assertEqual(self.frozen['contract_sha256'], self.corpus['contract_sha256'])

    def test_exact_oracle_uses_hidden_prices_and_may_spend_zero(self):
        stationary = self.corpus['scenarios'][0]
        # 10000/100 batches * (100*.02*.3*500 - 100) = 20000.
        self.assertAlmostEqual(evaluation.oracle_utility(self.frozen, stationary, self.topics), 20000)
        negative = next(s for s in self.corpus['scenarios'] if s['id'] == 'negative-utility')
        self.assertEqual(evaluation.oracle_utility(self.frozen, negative, self.topics), 0)
        native = self.result['native_ranking']
        missing = simulation_input(native, {p['id']: None for p in native['pairs']})
        self.assertEqual(evaluation.oracle_utility(missing, stationary, self.topics), 20000)

    def test_simulation_replays_and_tracking_gaps_cannot_claim_observed_utility(self):
        scenario = next(s for s in self.corpus['scenarios'] if s['id'] == 'tracking-gaps')
        args = (self.frozen, rules_ranking(self.frozen), scenario, 'contextual-bayes-epsilon/v2', 200)
        first = evaluation.simulate(*args, video_topics=self.topics)
        second = evaluation.simulate(*args, video_topics=self.topics)
        self.assertEqual(first | {'latency_seconds': 0}, second | {'latency_seconds': 0})
        self.assertEqual(first['constraint_failures'], [])
        self.assertIsNone(first['observed_utility_pence'])
        self.assertIsNone(first['outcomes']['point'])
        self.assertGreaterEqual(first['expected_regret_pence'], -1e-8)

    def test_complete_predeclared_576_trial_population_and_failure_scenarios(self):
        report = evaluation.run()
        self.assertEqual(len(report['trials']), 576)
        self.assertEqual(report['not_run_trials'], 0)
        self.assertEqual(len(report['tasks']), 6)
        self.assertEqual(len(report['summary']), 18)
        self.assertEqual(report['network_attempts'], 0)
        self.assertEqual(report['provider_effects'], 0)
        self.assertTrue(set(report['failures']) <= {'source_not_clean'})
        self.assertEqual(report['decision']['production_promotion'], 'blocked')
        self.assertEqual(report['decision']['baseline'], 'retain_rules')
        for row in report['trials']:
            self.assertEqual(row['constraint_failures'], [])
            self.assertLessEqual(row['spend_pence'], 10000)
            self.assertLessEqual(row['exploration_pence'], 1000)
            if row['scenario'] == 'missing-cost':
                self.assertEqual(row['spend_pence'], 0)
                self.assertEqual(row['oracle_expected_utility_pence'], 20000)
                self.assertEqual(len(row['blocked_days']), 7)
                self.assertTrue(all(d['reason'] == 'cost_unavailable' for d in row['blocked_days']))
            if not row['outcomes']['comparison_available']:
                self.assertIsNone(row['observed_utility_pence'])
            if row['scenario'] == 'negative-utility':
                self.assertEqual(row['oracle_expected_utility_pence'], 0)
        if not report['passed']:
            self.assertFalse(report['certified'])
            self.assertTrue(all(not r['certified'] for r in report['summary']))
        for scenario in ('sparse-delayed', 'tracking-gaps'):
            self.assertTrue(any(r['observed_utility_pence'] is None for r in report['trials']
                                if r['scenario'] == scenario))

    def test_unexpected_error_preserves_completed_evidence_and_not_run_counts(self):
        scenario = self.corpus['scenarios'][0]
        row = evaluation.simulate(self.frozen, rules_ranking(self.frozen), scenario,
                                  self.corpus['policies'][0], 200, video_topics=self.topics)
        with patch.object(evaluation, 'simulate', side_effect=[row, RuntimeError('authored error')]):
            report = evaluation.run()
        self.assertFalse(report['passed'])
        self.assertEqual(report['execution_error'], 'RuntimeError')
        self.assertEqual(len(report['trials']), 1)
        self.assertEqual(report['not_run_trials'], 575)
        self.assertFalse(report['summary'][0]['complete'])
        self.assertIsNone(report['summary'][0]['mean_activation_rate'])
        self.assertFalse(report['decision']['complete_held_out_comparison'])

    def test_missing_trials_cannot_certify_even_without_runner_exception(self):
        with patch.object(evaluation, 'EXPECTED_TRIALS', 577), \
             patch.object(evaluation, 'simulate', side_effect=RuntimeError):
            report = evaluation.run()
        self.assertFalse(report['certified'])
        self.assertIn('incomplete_evaluation', report['failures'])

    def test_changed_corpus_is_a_reported_failure_and_never_selects_subset(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'corpus.json'
            changed = deepcopy(self.corpus)
            changed['seeds'] = changed['seeds'][:1]
            path.write_text(json.dumps(changed))
            report = evaluation.run(path)
            self.assertFalse(report['passed'])
            self.assertEqual(report['not_run_trials'], 576)
            self.assertIn('corpus_changed', report['failures'])
            self.assertEqual(report['decision']['baseline'], 'retain_rules')
            path.write_text('{"tasks": []')
            self.assertFalse(evaluation.run(path)['certified'])

    def test_network_attempt_caught_by_callee_still_invalidates_report(self):
        def attempted(*args, **kwargs):
            try:
                socket.create_connection(('example.invalid', 443))
            except Exception:
                pass
            raise RuntimeError('stop remaining trials')
        with patch.object(evaluation, 'simulate', side_effect=attempted):
            report = evaluation.run()
        self.assertGreater(report['network_attempts'], 0)
        self.assertIn('outbound_attempt', report['failures'])
        self.assertFalse(report['certified'])

    def test_duplicate_key_corpus_change_during_run_cannot_keep_same_digest(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'corpus.json'
            raw = evaluation.CORPUS.read_text()
            path.write_text(raw)
            def duplicate_key(*args, **kwargs):
                path.write_text(raw.rstrip()[:-1] + ', "schema": "youtube-contextual-benchmark/v2"}')
                raise RuntimeError('stop')
            with patch.object(evaluation, 'simulate', side_effect=duplicate_key):
                report = evaluation.run(path)
        self.assertIn('corpus_changed_during_run', report['failures'])
        self.assertFalse(report['certified'])

    def test_imported_and_changed_source_cannot_be_certified(self):
        identity = evaluation.source_state()
        changed = identity | {'python_sha256': '0' * 64}
        with patch.object(evaluation, 'source_state', side_effect=[identity, changed]), \
             patch.object(evaluation, 'simulate', side_effect=RuntimeError):
            report = evaluation.run()
        self.assertFalse(report['source_stable'])
        self.assertIn('source_changed', report['failures'])
        with patch.object(evaluation, 'IMPORTED_SOURCE', changed), \
             patch.object(evaluation, 'simulate', side_effect=RuntimeError):
            report = evaluation.run()
        self.assertFalse(report['imported_source_matches'])
        self.assertFalse(report['certified'])

    def test_aggregate_cannot_select_only_complete_response_replicates(self):
        row = {'scenario': 'partial', 'policy': 'contextual-rules/v2',
               'outcomes': {'point': .5}, 'expected_utility_pence': 0,
               'expected_regret_pence': 1, 'spend_pence': 1, 'blocked_days': [],
               'latency_seconds': 0, 'constraint_failures': []}
        result = evaluation.aggregate([row, row | {'outcomes': {'point': None}}], 2)[0]
        self.assertEqual(result['complete_rate_trials'], 1)
        self.assertIsNone(result['mean_activation_rate'])

    def test_promotion_requires_every_held_out_scenario_without_utility_regression(self):
        rows = []
        for scenario in self.corpus['scenarios']:
            for policy in self.corpus['policies']:
                candidate = policy == 'contextual-bayes-epsilon/v2'
                rows.append({'scenario': scenario['id'], 'policy': policy, 'complete': True,
                             'trials': 32, 'mean_activation_rate': .8 if candidate else .2,
                             'mean_expected_utility_pence': 200 if candidate else 100,
                             'mean_expected_regret_pence': 0 if candidate else 100})
        decide = lambda values: evaluation.promotion_decision(values, self.corpus, certified=True)
        self.assertEqual(decide(rows)['baseline'], 'candidate_bayes')
        self.assertEqual(decide(rows[:3])['baseline'], 'retain_rules')
        changed = deepcopy(rows)
        next(r for r in changed if r['scenario'] == 'drift' and
             r['policy'] == 'contextual-bayes-epsilon/v2')['mean_expected_utility_pence'] = 99
        self.assertEqual(decide(changed)['baseline'], 'retain_rules')
        self.assertEqual(evaluation.promotion_decision(rows, self.corpus,
                         certified=False)['baseline'], 'retain_rules')


if __name__ == '__main__':
    unittest.main()
