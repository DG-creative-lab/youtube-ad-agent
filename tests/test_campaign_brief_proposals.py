"""Grounded proposal boundaries independent of any provider or prompt wording."""
from copy import deepcopy
import unittest

from campaign_agent.domain.briefs import seed, revise


class BriefProposalTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = seed('campaign-proposal')
        self.request = 'Help editors try narration for an eight-second clip.'
        self.context = {'sources': [{'id': 'a' * 32, 'version': 2, 'kind': 'product_note',
                                    'title': 'Reviewed product', 'text': 'Generate speech from supplied text.'}]}
        self.proposal = dict(title='Try narration', task='Generate and play a narration line for the clip.',
                             clip_seconds=8, assumptions=['The viewer chooses whether to try the task.'],
                             evidence=[{'source': 'request', 'quote': 'eight-second clip'},
                                       {'source': 'knowledge:' + 'a' * 32 + ':2', 'quote': 'Generate speech'}])

    def save(self, **changes):
        return revise(self.snapshot, self.request, self.context, 'first', proposal=self.proposal | changes)

    def test_supported_interpretation_is_proposed_and_correction_stales_only_current_handoff(self):
        saved, stale = self.save()
        self.assertEqual(stale, [])
        self.assertEqual(saved['brief']['interpretation']['status'], 'proposed')
        self.assertEqual(saved['brief']['sources'][0]['version'], 2)
        self.assertEqual(saved['brief']['constraints']['clip_seconds'], 8)
        self.assertEqual(self.snapshot['brief']['task'], '')
        corrected, stale = revise(saved, 'Use six seconds.', self.context, 'second',
                                 proposal=self.proposal | {'clip_seconds': 6, 'evidence': [
                                     {'source': 'request', 'quote': 'six seconds'},
                                     {'source': 'brief', 'quote': 'Generate and play a narration line'}]})
        self.assertEqual(stale, ['Product-task handoff draft'])
        self.assertEqual(corrected['preparation_drafts'][0]['status'], 'stale')
        self.assertEqual(saved['preparation_drafts'][0]['constraints']['clip_seconds'], 8)

    def test_foreign_or_fabricated_sources_and_unsupported_fields_are_rejected(self):
        for changes in (
                {'evidence': [{'source': 'knowledge:' + 'a' * 32 + ':1', 'quote': 'Generate speech'}]},
                {'evidence': [{'source': 'other-campaign', 'quote': 'eight-second clip'}]},
                {'evidence': [{'source': 'request', 'quote': 'verified demand'}]},
                {'evidence': []}, {'clip_seconds': True}, {'task': '  '}, {'approved': True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.save(**changes)
        self.assertEqual(self.snapshot, seed('campaign-proposal'))

    def test_exact_reproposal_is_noop_and_handoff_cannot_accept_replacement_proposal(self):
        saved, _ = self.save()
        same, stale = revise(saved, self.request, self.context, 'retry', proposal=deepcopy(self.proposal))
        self.assertEqual(same, saved)
        self.assertEqual(stale, [])
        with self.assertRaises(ValueError):
            revise(saved, 'Prepare the handoff', self.context, 'other', proposal=self.proposal, prepare=True)
        prepared, _ = revise(saved, 'Please prepare it', self.context, 'handoff', prepare=True)
        self.assertEqual(prepared['brief'], saved['brief'])
        self.assertEqual([d['status'] for d in prepared['preparation_drafts']], ['superseded', 'current'])

    def test_offline_bare_request_is_not_a_task_even_with_reviewed_product_notes(self):
        for request in ('Prepare a campaign', '  Prepare  a\n campaign . \n', 'Help me'):
            with self.subTest(request=request):
                saved, stale = revise(self.snapshot, request, self.context, 'bare')
                self.assertIsNone(saved)
                self.assertEqual(stale, [])
