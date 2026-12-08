"""Frozen corpus and real command rehearsal never self-certify model quality."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import evaluate_scene_assessment as evaluation
from tests.support.brief_provider import BriefProvider


class SceneEvaluationTests(unittest.TestCase):
    def test_plan_is_keyless_bounded_and_frozen_media_cannot_be_substituted(self):
        corpus=evaluation.load_corpus()
        self.assertEqual(evaluation.plan(corpus)['cases'],['SCN-003','SCN-004','SCN-005','SCN-006'])
        with self.assertRaises(ValueError):evaluation.plan(corpus,total='0.99')
        with self.assertRaises(ValueError):evaluation.plan(corpus,model='unbounded/model')
        with patch.object(Path,'read_bytes',return_value=b'{"cases":[]}'):
            with self.assertRaisesRegex(ValueError,'changed_scene_corpus'):evaluation.load_corpus()

    def test_sampled_scene_uses_public_foreground_commands_without_labels_or_metadata_in_prompt(self):
        corpus=evaluation.load_corpus();case=corpus['cases'][3]
        provider=BriefProvider();provider.enable_vision()
        with TemporaryDirectory() as folder:
            row=evaluation.trial(Path(folder),case,corpus,'google/gemini-2.5-flash',
                'fixture-openrouter-a-key-not-a-real-secret',metadata=provider.metadata,transport=provider.transport)
        self.assertIsNone(row['error_code']);self.assertEqual(row['actual_cost_usd'],'0')
        self.assertEqual(row['result']['task_fit'],'match')  # Deliberately wrong authored adapter reply.
        self.assertEqual(len(provider.calls),1)
        parts=provider.calls[0]['messages'][1]['content']
        self.assertEqual(sum(p['type']=='image_url' for p in parts),2)
        self.assertNotIn(case['description'],parts[0]['text'])
        self.assertNotIn('expected_authored',parts[0]['text'])
        report=evaluation.summarize([row])
        self.assertEqual(report['winner'],'withheld')
        self.assertEqual(report['provisional_authored_agreement']['task_fit'],{'known':1,'agree':0})
        unknown=deepcopy(row);unknown.update(actual_cost_usd=None,billing_unknown=True,result=None)
        report=evaluation.summarize([row,unknown])
        self.assertIsNone(report['actual_cost_usd']);self.assertEqual(report['completed'],1)
        self.assertEqual(report['unknown_billing'],1)
