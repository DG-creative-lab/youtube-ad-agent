"""Independent outcome examples and rejection of weakened protocol semantics."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from campaign_agent.domain.qualified_actions import (
    qualified_action_contract, qualified_outcome_projection, validate_qualified_action_contract,
)


class QualifiedActionTests(unittest.TestCase):
    def test_packaged_contract_and_mutations_cannot_relabel_existing_comparison_events(self):
        path = Path(__file__).resolve().parents[1] / 'campaign_agent/contracts/qualified-demo-action-v1.json'
        contract = json.loads(path.read_text())
        self.assertEqual(validate_qualified_action_contract(contract),
                         'c7e18911558f2a7e17642558b82861d24f8b11304dd4ac3efba53f8e54330e64')
        for key, value in [('participant_collection', True), ('participant_collection', 0),
                           ('generation_installed', True), ('observation_window_ms', 300000),
                           ('maximum_successes_per_assignment', 2), ('not_success', []),
                           ('instruction_beta_v1', 'reuse_as_conversion')]:
            with self.subTest(key=key, value=value):
                changed = deepcopy(contract)
                changed[key] = value
                with self.assertRaises(ValueError):
                    validate_qualified_action_contract(changed)
        contract['not_success'].clear()
        self.assertIn('prerecorded_playback', qualified_action_contract()['not_success'])

    def test_unknown_missing_immature_and_empty_cohorts_cannot_produce_a_point_rate(self):
        defaults = dict(successes=1, failures=0, unknown=1, population=2,
                        mature=True, manifest_complete=True, coverage_complete=False)
        partial = qualified_outcome_projection(**defaults)
        self.assertIsNone(partial['point_rate'])
        self.assertEqual(partial['missing_outcome_bounds'], [0.5, 1.0])
        self.assertEqual(partial['participant_support'], 0)
        self.assertIsNone(partial['posterior_update'])
        for changes in [dict(mature=False), dict(manifest_complete=False),
                        dict(successes=0, failures=0, unknown=0, population=0)]:
            with self.subTest(changes=changes):
                result = qualified_outcome_projection(**(defaults | changes))
                self.assertIsNone(result['point_rate'])
                self.assertIsNone(result['missing_outcome_bounds'])
        complete = qualified_outcome_projection(**(defaults | dict(failures=1, unknown=0, coverage_complete=True)))
        self.assertEqual(complete['point_rate'], 0.5)
        self.assertEqual(complete['missing_outcome_bounds'], [0.5, 0.5])
        self.assertEqual(complete['evidence_authority'], 'none_projection_only')
        self.assertIsNone(complete['posterior_update'])

    def test_incoherent_boolean_negative_and_false_complete_counts_fail(self):
        defaults = dict(successes=1, failures=0, unknown=1, population=2,
                        mature=True, manifest_complete=True, coverage_complete=False)
        for changes in [dict(successes=True), dict(population=3), dict(failures=-1),
                        dict(mature=1), dict(coverage_complete=True)]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                qualified_outcome_projection(**(defaults | changes))
