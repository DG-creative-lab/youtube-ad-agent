from contextlib import closing
import sqlite3
import unittest
from unittest.mock import patch

from campaign_agent.access import LOCAL_BRAND
from campaign_agent.adapters.google_ads_sandbox import GoogleAdsSandbox
from campaign_agent.bootstrap.runtime import create_simulated_setup as SimulatedCampaignSetup
from campaign_agent.bootstrap.runtime import create_setup
from campaign_agent.adapters.sqlite_setup_delivery import verified_viewer_link
from campaign_agent.campaign_setup import SetupProviderError
from scripts.campaign_drafts import PackageConflict
import test_placement_planner as fixtures
from legacy_comparison_examples import LEGACY_EXAMPLES


MANAGER = '1111111111'
ACCOUNT = '2222222222'
TARGETS = ('EDIT_TARGET', 'BOOK_TARGET')
CREATIVE_VIDEOS = ('EDIT_AD0001', 'BOOK_AD0001')
CONTEXTS = ('video-editing', 'audiobook')
GROUP_NAMES = ('Video editing', 'Audiobook production')
LOGO = b'\x89PNG\r\n\x1a\nfixture'


class GoogleAdsSandboxTests(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.PlacementPlannerTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        # This suite freezes pre-migration approval/setup receipt identities.
        self.case.runtime = self.case.reopen(examples=LEGACY_EXAMPLES)
        self.drafts = self.case.runtime.drafts
        self.native_campaign = None
        self.ad_destinations = []
        self.mutations = []
        self.test_account = True
        self.manager_currency = 'GBP'
        self.client_currency = 'GBP'
        self.lose_receipt = False
        self.swap_targets = False
        self.edit_during_validation = False
        catalog = self.case.runtime.planner.catalogs.register('Approved test metadata', [
            {**row, 'video_id': target, 'source': 'creator_supplied', 'source_reference': 'Authored test fixture'}
            for row, target in zip(fixtures.CATALOG, TARGETS)
        ])
        self.case.finish(self.case.start(catalog=catalog))
        review = self.drafts.review_package(self.drafts.campaign_id, 2)
        self.reference = self.drafts.campaign_id, 2, review['fingerprint']
        self.drafts.approve_package(*self.reference)
        self.creatives = {
            group['creative_version']: {'video_id': video, 'destination': f'https://example.com/{context}',
                                        'headline': 'Sandbox video ad', 'long_headline': 'Sandbox validation video',
                                        'description': 'Test setup'}
            for group, video, context in zip(review['package']['groups'], CREATIVE_VIDEOS, CONTEXTS)
        }
        self.provider = GoogleAdsSandbox(MANAGER, ACCOUNT, self.creatives, LOGO, self.post)
        self.setup = create_setup(self.drafts, self.provider)

    def post(self, account, endpoint, body):
        if endpoint == 'googleAds:mutate':
            self.assertEqual(account, ACCOUNT)
            self.mutations.append(body)
            if body['validateOnly']:
                if self.edit_during_validation:
                    self.edit_draft()
                return {}, 'validate-fixture'
            self.native_campaign = body['mutateOperations'][1]['campaignOperation']['create']['name']
            self.ad_destinations = [op['adGroupAdOperation']['create']['ad']['finalUrls']
                                    for op in body['mutateOperations'] if 'adGroupAdOperation' in op]
            if self.lose_receipt:
                raise SetupProviderError('Lost the creation response')
            results = [{} for _ in body['mutateOperations']]
            results[1] = {'campaignResult': {'resourceName': f'customers/{ACCOUNT}/campaigns/101'}}
            return {'mutateOperationResponses': results}, 'create-fixture'
        self.assertEqual(endpoint, 'googleAds:searchStream')
        query = body['query']
        if 'FROM customer_client ' in query:
            self.assertEqual(account, MANAGER)
            rows = [{'customerClient': {'id': ACCOUNT, 'level': '1', 'testAccount': True}}]
        elif query.endswith('FROM customer'):
            rows = [{'customer': {'id': account, 'testAccount': self.test_account, 'manager': account == MANAGER,
                                  'timeZone': 'Europe/London',
                                  'currencyCode': self.manager_currency if account == MANAGER else self.client_currency}}]
        else:
            self.assertEqual(account, ACCOUNT)
            rows = self.campaign_rows(query)
        return [{'results': rows}], 'read-fixture'

    def campaign_rows(self, query):
        if 'FROM campaign ' in query:
            if self.native_campaign is None:
                return []
            self.assertIn(self.native_campaign, query)
            return [{'campaign': {'id': '101', 'name': self.native_campaign, 'status': 'PAUSED',
                                  'advertisingChannelType': 'DEMAND_GEN'},
                     'campaignBudget': {'amountMicros': '10000000'}, 'customer': {'currencyCode': 'GBP'}}]
        if 'FROM ad_group ' in query:
            return [{'adGroup': {'id': str(index), 'name': name, 'status': 'ENABLED',
                                 'demandGenAdGroupSettings': {'channelControls': {
                                     'selectedChannels': {'youtubeInStream': True, 'youtubeShorts': False},
                                 }}}} for index, name in enumerate(GROUP_NAMES, 201)]
        if 'FROM ad_group_ad ' in query:
            return [
                {'adGroup': {'id': str(index)}, 'adGroupAd': {'status': 'ENABLED', 'ad': {
                    'id': str(index + 100), 'finalUrls': self.ad_destinations[index - 201],
                    'demandGenVideoResponsiveAd': {
                        'videos': [{'asset': f'customers/{ACCOUNT}/assets/{index + 200}'}],
                        'logoImages': [{'asset': f'customers/{ACCOUNT}/assets/500'}],
                        'businessName': {'text': 'Campaign Setup Sandbox'},
                        'headlines': [{'text': 'Sandbox video ad'}], 'longHeadlines': [{'text': 'Sandbox validation video'}],
                        'descriptions': [{'text': 'Test setup'}],
                    },
                }}} for index, context in enumerate(CONTEXTS, 201)
            ]
        if 'FROM ad_group_criterion ' in query:
            placements = reversed(TARGETS) if self.swap_targets else TARGETS
            return [{'adGroup': {'id': str(index)}, 'adGroupCriterion': {'type': 'YOUTUBE_VIDEO', 'status': 'ENABLED',
                                                                       'youtubeVideo': {'videoId': video}}}
                    for index, video in enumerate(placements, 201)]
        if 'FROM asset ' in query:
            logo_name = self.mutations[0]['mutateOperations'][2]['assetOperation']['create']['name']
            return [{'asset': {'resourceName': f'customers/{ACCOUNT}/assets/500', 'name': logo_name, 'type': 'IMAGE'}},
                    *[{'asset': {'resourceName': f'customers/{ACCOUNT}/assets/{index}', 'type': 'YOUTUBE_VIDEO',
                                 'youtubeVideoAsset': {'youtubeVideoId': video}}}
                      for index, video in enumerate(CREATIVE_VIDEOS, 401)]]
        self.fail('Unexpected GAQL query: ' + query)

    def edit_draft(self):
        current = self.drafts.read()
        self.drafts.save({'campaign_id': current['campaign_id'], 'revision': current['revision'],
                          'placements': current['placements'][:1]})

    def test_approves_the_validated_payload_and_reads_back_both_groups(self):
        self.manager_currency = 'USD'
        preview = self.setup.validate(*self.reference)
        self.assertEqual(preview['validation_request_id'], 'validate-fixture')
        # Fixed from the pre-migration implementation. The operation must still
        # match an existing approval and the campaign name used for read-back.
        self.assertEqual(self.reference[2], '4d448a38a639a8c4de81df79c705cf51e0d6f45b0f1e23da5a13c6c378debf47')
        self.assertEqual(preview['id'], '14f29acc4a432f8cea76cf27712eae558057e20be7560b6d9f2ac3cb69ed31c9')
        self.assertEqual(preview['plan']['expected_readback']['name'],
                         'Campaign Agent Sandbox 96dca84f8921b42119f0c080')
        self.assertIsNone(self.case.runtime.setup.read(*self.reference))
        self.assertIsNone(preview['approval'])
        self.assertIsNone(self.native_campaign)
        self.assertEqual(len(self.mutations), 1)
        with self.assertRaises(PackageConflict):
            self.setup.create(*self.reference, '0' * 64)
        verified = self.setup.create(*self.reference, preview['id'])
        self.assertEqual(verified['status'], 'verified')
        self.assertEqual([row['ad_id'] for row in verified['readback']['groups']], ['301', '302'])
        validation, creation = self.mutations
        self.assertEqual(validation, {**creation, 'validateOnly': True})
        self.assertIs(creation['validateOnly'], False)
        self.assertIs(creation['partialFailure'], False)
        operations = creation['mutateOperations']
        self.assertEqual(operations[1]['campaignOperation']['create']['status'], 'PAUSED')
        placements = [op['adGroupCriterionOperation']['create'] for op in operations if 'adGroupCriterionOperation' in op]
        self.assertEqual([(row['adGroup'].rsplit('/', 1)[-1], row['youtubeVideo']['videoId'], row['negative'])
                          for row in placements], [('-4', TARGETS[0], False), ('-6', TARGETS[1], False)])
        self.assertEqual(self.setup.create(*self.reference, preview['id']), verified)
        self.assertEqual(len(self.mutations), 2)

    def test_different_destination_in_readback_keeps_the_ad_link_unavailable(self):
        self.provider.viewer_origin = 'https://viewer.example.com'
        preview = self.setup.validate(*self.reference)
        link = preview['viewer_links'][0]
        campaign_rows = self.campaign_rows

        def replace_destination(query):
            rows = campaign_rows(query)
            if 'FROM ad_group_ad ' in query:
                rows[0]['adGroupAd']['ad']['finalUrls'] = ['https://viewer.example.com/viewer']
            return rows

        with patch.object(self, 'campaign_rows', side_effect=replace_destination):
            result = self.setup.create(*self.reference, preview['id'])
        self.assertEqual(result['status'], 'mismatch')
        with closing(sqlite3.connect(self.drafts.path)) as db:
            self.assertIsNone(verified_viewer_link(db, LOCAL_BRAND, link['id']))

    def test_migrates_existing_setup_and_keeps_provider_accounts_separate(self):
        simulator = self.case.runtime.setup
        preview = simulator.validate(*self.reference)
        verified = simulator.create(*self.reference, preview['id'])
        self.assertEqual(verified['status'], 'verified')

        with closing(sqlite3.connect(self.drafts.path)) as db, db:
            db.execute('ALTER TABLE campaign_setups RENAME TO setup_fixture')
            db.execute('''CREATE TABLE campaign_setups (
                client_id TEXT NOT NULL, brand_id TEXT NOT NULL, campaign_id TEXT NOT NULL,
                revision INTEGER NOT NULL, fingerprint TEXT NOT NULL, snapshot TEXT NOT NULL,
                PRIMARY KEY (client_id, brand_id, campaign_id, revision, fingerprint)
            )''')
            db.execute('''INSERT INTO campaign_setups
                          SELECT client_id, brand_id, campaign_id, revision, fingerprint, snapshot FROM setup_fixture''')
            db.execute('DROP TABLE setup_fixture')

        sandbox = create_setup(self.drafts, self.provider)
        self.assertIsNone(sandbox.read(*self.reference))
        sandbox_preview = sandbox.validate(*self.reference)
        self.assertEqual(sandbox.read(*self.reference), sandbox_preview)
        with self.assertRaises(PackageConflict):
            sandbox.create(*self.reference, verified['id'])
        self.assertEqual(len(self.mutations), 1)

        other_provider = SimulatedCampaignSetup(self.drafts.path)
        other_provider.account_id = 'other-offline-account'
        other_setup = create_setup(self.drafts, other_provider)
        self.assertIsNone(other_setup.read(*self.reference))
        other_preview = other_setup.validate(*self.reference)
        self.assertNotEqual(other_preview['id'], verified['id'])
        with self.assertRaises(PackageConflict):
            other_setup.create(*self.reference, verified['id'])
        self.assertEqual(other_setup.read(*self.reference), other_preview)
        self.assertEqual(simulator.create(*self.reference, verified['id']), verified)

    def test_target_account_must_use_gbp(self):
        self.client_currency = 'USD'
        with self.assertRaisesRegex(SetupProviderError, 'GBP'):
            self.setup.validate(*self.reference)
        self.assertEqual(self.mutations, [])
        self.assertIsNone(self.setup.read(*self.reference))

    def _consent_change_during_preflight(self, query_fragment, *, expire=False, renew=False):
        preview = self.setup.validate(*self.reference)
        grant = self.drafts.review_package(*self.reference[:2])['approval']
        now = [__import__('time').time()]
        self.drafts.approval_clock = lambda: now[0]
        post = self.provider.post
        reached = []
        def transport(account, endpoint, body):
            result = post(account, endpoint, body)
            if (not reached and endpoint == 'googleAds:searchStream'
                    and query_fragment in body['query']):
                reached.append(body['query'])
                if expire:
                    now[0] += 604800
                else:
                    self.drafts.revoke_package(*self.reference, grant['id'], 'b' * 32)
                    if renew:
                        self.drafts.approve_package(*self.reference, operation_id='d' * 32,
                                                    expected_approval_id=grant['id'])
            return result
        with patch.object(self.provider, 'post', side_effect=transport):
            reason = 'expired' if expire else 'approval changed' if renew else 'revoked'
            with self.assertRaisesRegex(PackageConflict, reason):
                self.setup.create(*self.reference, preview['id'])
        self.assertTrue(reached)
        self.assertIsNone(self.native_campaign)
        self.assertTrue(all(body['validateOnly'] for body in self.mutations))
        saved = self.setup.read(*self.reference)
        self.assertEqual(saved['status'], 'validated')
        self.assertIsNone(saved['approval'])
        self.assertIsNone(saved['receipt'])
        head = self.drafts.review_package(*self.reference[:2])['approval_state']['head_id']
        fresh = self.drafts.approve_package(*self.reference, operation_id='c' * 32, expected_approval_id=head)
        self.assertTrue(fresh['approval'])
        self.assertEqual(self.setup.create(*self.reference, preview['id'])['status'], 'verified')
        self.assertEqual(sum(not body['validateOnly'] for body in self.mutations), 1)

    def test_revocation_during_account_preflight_blocks_mutation(self):
        self._consent_change_during_preflight('FROM customer')

    def test_revocation_during_existing_campaign_query_blocks_mutation(self):
        self._consent_change_during_preflight('FROM campaign ')

    def test_expiry_during_provider_preflight_blocks_mutation(self):
        self._consent_change_during_preflight('FROM customer', expire=True)

    def test_reapproval_during_preflight_cannot_retarget_the_original_reservation(self):
        self._consent_change_during_preflight('FROM campaign ', renew=True)

    def test_lost_receipt_recovers_by_name_and_detects_swapped_placements(self):
        preview = self.setup.validate(*self.reference)
        self.lose_receipt = True
        self.assertEqual(self.setup.create(*self.reference, preview['id'])['status'], 'unknown')
        reopened = create_setup(self.case.reopen().drafts, self.provider)
        self.swap_targets = True
        observed = reopened.reconcile(*self.reference, preview['id'])
        self.assertEqual(observed['status'], 'mismatch')
        self.assertEqual(observed['readback']['campaign_id'], '101')
        self.assertEqual([group['placements'] for group in observed['readback']['configuration']['groups']],
                         [[TARGETS[1]], [TARGETS[0]]])
        self.assertEqual(len(self.mutations), 2)

    def test_test_account_flag_is_required_at_validation_and_dispatch(self):
        self.test_account = False
        with self.assertRaisesRegex(SetupProviderError, 'test account'):
            self.setup.validate(*self.reference)
        self.assertEqual(self.mutations, [])
        self.assertIsNone(self.setup.read(*self.reference))
        self.test_account = True
        preview = self.setup.validate(*self.reference)
        self.test_account = False
        with self.assertRaisesRegex(SetupProviderError, 'test account'):
            self.setup.create(*self.reference, preview['id'])
        self.assertEqual(self.setup.read(*self.reference)['status'], 'validated')
        self.assertEqual(len(self.mutations), 1)
        self.assertIs(self.mutations[0]['validateOnly'], True)

    def test_edit_during_remote_validation_prevents_approval(self):
        self.edit_during_validation = True
        with self.assertRaisesRegex(PackageConflict, 'package has changed'):
            self.setup.validate(*self.reference)
        self.assertIsNone(self.setup.read(*self.reference))
        self.assertEqual(len(self.mutations), 1)
        self.assertIs(self.mutations[0]['validateOnly'], True)
