"""Real native commands: exact approvals, revocation, replay and expiry."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch
from uuid import uuid4

from campaign_agent.adapters.local_access import LocalDemoAccess
from campaign_agent.bootstrap.runtime import create_drafts
from campaign_agent.creatives import EXAMPLES
from campaign_agent.domain.errors import PackageConflict
from campaign_agent.ports.access import AccessUnavailable
from campaign_agent.ports.storage_errors import StorageError


class Authority(LocalDemoAccess):
    def __init__(self):
        super().__init__()
        self.generation = 1
        self.available = True
        self.denied = set()

    def decide(self, request):
        return 'deny' if request.capability in self.denied else super().decide(request)

    def approval_generation(self, context, campaign_id):
        if not self.available:
            raise AccessUnavailable()
        return 'generation-' + str(self.generation)


class ApprovalLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / 'state.sqlite3'
        self.media = self.root / 'media'
        self.media.mkdir()
        for e in EXAMPLES:
            for name in {e.preview, *(n for _, _, n in e.takes)}:
                (self.media / name).write_bytes(('authored ' + name).encode())
        self.now = [1_800_000_000.0]
        self.authority = Authority()
        self.drafts = self.reopen()
        self.placements = [
            {'id': 'SAMPLE00001', 'title': 'Voiceover editing', 'creative': 'video-editing', 'source': 'synthetic'},
            {'id': 'SAMPLE00002', 'title': 'Audiobook narration', 'creative': 'audiobook', 'source': 'synthetic'}]
        self.drafts.save({'campaign_id': 'tts-sample', 'revision': 1, 'placements': self.placements})
        self.ref = ('tts-sample', 2, self.drafts.review_package('tts-sample', 2)['fingerprint'])

    def reopen(self):
        return create_drafts(self.path, False, media_dir=self.media, access=self.authority,
                             approval_clock=lambda: self.now[0])

    def approve(self, **options):
        return self.drafts.approve_package(*self.ref, **options)['approval']

    def revoke(self, grant, **options):
        return self.drafts.revoke_package(*self.ref, grant['id'], options.pop('operation_id', uuid4().hex), **options)

    def count(self, table):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]

    def legacy(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute('SELECT * FROM campaign_package_approvals').fetchall()

    def test_seven_day_positive_export_and_keyless_restart_replay(self):
        operation = uuid4().hex
        grant = self.approve(operation_id=operation)
        exported = self.drafts.export_setup(*self.ref, operation_id='e' * 32)
        self.drafts = self.reopen()
        self.assertEqual(self.approve(operation_id=operation), grant)
        self.assertEqual(self.drafts.export_setup(*self.ref, operation_id='e' * 32), exported)
        with closing(sqlite3.connect(self.path)) as db:
            approved, expires = db.execute('SELECT approved_at,expires_at FROM package_approval_grants').fetchone()
        self.assertEqual(expires - approved, 604800)
        self.now[0] = expires - .001
        self.assertEqual(self.drafts.export_setup(*self.ref)['approval']['id'], grant['id'])
        self.now[0] = expires
        with self.assertRaisesRegex(PackageConflict, 'expired'):
            self.drafts.export_setup(*self.ref, operation_id='e' * 32)
        self.assertEqual(self.count('package_approval_grants'), 1)

    def test_revocation_is_durable_attributed_and_denies_old_export_and_approval_receipts(self):
        grant = self.approve(operation_id='a' * 32)
        self.drafts.export_setup(*self.ref, operation_id='e' * 32)
        legacy = self.legacy()
        result = self.revoke(grant, operation_id='b' * 32, reason='Buyer withdrew consent')
        self.assertEqual(result['actor_id'], 'local-operator')
        self.assertEqual(result['reason'], 'Buyer withdrew consent')
        self.drafts = self.reopen()
        self.assertEqual(self.revoke(grant, operation_id='b' * 32, reason='Buyer withdrew consent'), result)
        for action in (lambda: self.drafts.export_setup(*self.ref),
                       lambda: self.drafts.export_setup(*self.ref, operation_id='e' * 32),
                       lambda: self.approve(operation_id='a' * 32), lambda: self.approve()):
            with self.subTest(action=action), self.assertRaises(PackageConflict):
                action()
        self.assertEqual(self.legacy(), legacy)
        self.assertIsNotNone(self.drafts.read_approved_package(*self.ref))
        self.assertEqual(self.count('package_approval_revocations'), 1)

    def test_explicit_reapproval_does_not_retarget_old_receipts(self):
        first = self.approve(operation_id='a' * 32)
        self.drafts.export_setup(*self.ref, operation_id='e' * 32)
        self.revoke(first, operation_id='b' * 32)
        legacy = self.legacy()
        second = self.approve(operation_id='c' * 32, expected_approval_id=first['id'])
        self.assertNotEqual(second['id'], first['id'])
        self.assertEqual(self.drafts.export_setup(*self.ref)['approval'], second)
        self.revoke(first, operation_id='b' * 32)  # Does not revoke the new approval.
        self.assertEqual(self.drafts.review_package(*self.ref[:2])['approval'], second)
        for operation in (lambda: self.approve(operation_id='a' * 32),
                          lambda: self.drafts.export_setup(*self.ref, operation_id='e' * 32)):
            with self.assertRaises(PackageConflict): operation()
        self.assertEqual(self.legacy(), legacy)

    def test_changed_authority_and_regrant_require_fresh_review(self):
        first = self.approve()
        self.drafts.export_setup(*self.ref, operation_id='e' * 32)
        for version in (2, 3):  # Revocation followed by a regrant with the same roles.
            self.authority.generation = version
            with self.assertRaisesRegex(PackageConflict, 'authority_changed'):
                self.drafts.export_setup(*self.ref, operation_id='e' * 32)
        second = self.approve(operation_id='c' * 32, expected_approval_id=first['id'])
        self.assertEqual(self.drafts.export_setup(*self.ref)['approval'], second)

    def test_unavailable_generation_is_not_an_actor_id_fallback(self):
        self.authority.available = False
        with self.assertRaises(AccessUnavailable): self.approve()
        self.assertEqual(self.count('package_approval_grants'), 0)
        self.authority.available = True
        self.approve()
        self.authority.available = False
        self.assertEqual(self.drafts.review_package(*self.ref[:2])['approval_state']['status'], 'authority_unavailable')
        with self.assertRaises(PackageConflict): self.drafts.export_setup(*self.ref)

    def test_malformed_generation_and_untrusted_restore_marker_fail_closed(self):
        for generation in (None, False, '', 1):
            with patch.object(self.authority, 'approval_generation', return_value=generation):
                with self.subTest(generation=generation), self.assertRaises(AccessUnavailable): self.approve()
        self.assertEqual(self.count('package_approval_grants'), 0)
        self.approve()
        marker = self.root / 'RESTORED'
        for data in (b'', b'x' * 4097):
            marker.write_bytes(data)
            with self.assertRaises(PackageConflict): self.drafts.export_setup(*self.ref)
            marker.unlink()
        secret = self.root / 'private-test-data'
        secret.write_text('authored-secret-must-not-be-read')
        marker.symlink_to(secret)
        with self.assertRaises(PackageConflict) as failure: self.drafts.export_setup(*self.ref)
        self.assertNotIn(secret.read_text(), str(failure.exception))
        marker.unlink()
        self.assertTrue(self.drafts.export_setup(*self.ref)['approval'])

    def test_local_http_uses_the_same_revoke_and_receipt_guards(self):
        from email.message import Message
        from io import BytesIO
        from types import SimpleNamespace
        from scripts.placement_review import build_handler
        handler = build_handler(False, self.path, operator_token='authored-token', media_dir=self.media,
                                register_catalogs=False)
        def post(path, data):
            raw = json.dumps(data).encode()
            request = object.__new__(handler)
            request.path, request.rfile = path, BytesIO(raw)
            request.server = SimpleNamespace(request_origin='http://127.0.0.1:18765',
                                             viewer_origin='http://127.0.0.1:18766', viewer_request=False)
            request.headers = Message()
            for key, value in {'Host': '127.0.0.1:18765', 'Origin': request.server.request_origin,
                'X-Local-Operator': 'authored-token', 'X-Placement-Review': 'campaign',
                'Content-Type': 'application/json', 'Content-Length': str(len(raw))}.items():
                request.headers[key] = value
            observed = []
            request.send = lambda status, body: observed.append((status, body))
            request.do_POST()
            return observed[0]
        ref = dict(zip(('campaign_id', 'revision', 'fingerprint'), self.ref))
        code, review = post('/api/campaign/approve', ref | {'operation_id': 'a' * 32})
        self.assertEqual(code, 200, review)
        self.assertEqual(post('/api/campaign/export', ref | {'operation_id': 'e' * 32})[0], 200)
        revoke = ref | {'approval_id': review['approval']['id'], 'operation_id': 'b' * 32}
        self.assertEqual(post('/api/campaign/revoke-approval', revoke)[0], 200)
        self.assertEqual(post('/api/campaign/revoke-approval', revoke)[0], 200)
        self.assertEqual(post('/api/campaign/export', ref | {'operation_id': 'e' * 32})[0], 409)

    def test_legacy_snapshot_stays_readable_but_cannot_authorize_until_reviewed(self):
        review = self.drafts.review_package(*self.ref[:2])
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('INSERT INTO campaign_package_approvals VALUES(?,?,?,?,?,?,?,?)',
                ('local-client', 'tts-demo', *self.ref, 'historical-reviewer', '2020-01-01T00:00:00+00:00', json.dumps(review['package'])))
        before = self.legacy()
        self.drafts = self.reopen()
        historical = self.drafts.read_approved_package(*self.ref)
        self.assertEqual(historical['approval']['actor_id'], 'historical-reviewer')
        with self.assertRaisesRegex(PackageConflict, 'legacy_review_required'):
            self.drafts.export_setup(*self.ref)
        self.approve()
        self.assertTrue(self.drafts.export_setup(*self.ref)['approval'])
        self.assertEqual(self.legacy(), before)
        self.assertEqual(self.drafts.read_approved_package(*self.ref), historical)

    def test_explicit_generation_history_remains_readable_without_current_authority(self):
        grant = self.approve()
        original = self.drafts.read_approved_package(*self.ref, approval_id=grant['id'])
        self.revoke(grant, operation_id='b' * 32)
        self.authority.available = False
        historical = self.reopen().read_approved_package(*self.ref, approval_id=grant['id'])
        self.assertTrue(historical['historical'])
        self.assertEqual(historical['package'], original['package'])
        self.assertEqual(historical['approval'], original['approval'])
        self.assertEqual(len(historical['revocations']), 1)
        self.assertIsNone(self.drafts.read_approved_package(*self.ref, approval_id='f' * 32))

    def test_cached_export_checks_current_revision_and_media_before_receipt(self):
        self.approve()
        self.drafts.export_setup(*self.ref, operation_id='e' * 32)
        path = self.media / EXAMPLES[0].takes[0][2]
        data = path.read_bytes()
        path.write_bytes(b'changed media')
        with self.assertRaisesRegex(PackageConflict, 'package has changed'):
            self.drafts.export_setup(*self.ref, operation_id='e' * 32)
        path.write_bytes(data)
        self.drafts.save({'campaign_id': 'tts-sample', 'revision': 2, 'placements': self.placements[:1]})
        with self.assertRaisesRegex(PackageConflict, 'package has changed'):
            self.drafts.export_setup(*self.ref, operation_id='e' * 32)

    def test_same_operation_cannot_change_subject_or_revocation_reason(self):
        grant = self.approve()
        self.revoke(grant, operation_id='b' * 32, reason='Original')
        with self.assertRaisesRegex(PackageConflict, 'different approval request'):
            self.revoke(grant, operation_id='b' * 32, reason='Replaced')
        self.assertEqual(self.count('package_approval_revocations'), 1)

    def test_mid_review_generation_change_rolls_back_grant_and_legacy_snapshot(self):
        with patch.object(self.authority, 'approval_generation', side_effect=['generation-1', 'generation-1', 'generation-2']):
            with self.assertRaises(PackageConflict): self.approve(operation_id='a' * 32)
        self.assertEqual(self.legacy(), [])
        self.assertEqual(self.count('package_approval_grants'), 0)
        self.assertEqual(self.count('package_approval_commands'), 0)

    def test_final_export_revalidation_rejects_generation_change_without_a_receipt(self):
        self.approve()
        with patch.object(self.authority, 'approval_generation', side_effect=['generation-1', 'generation-2']):
            with self.assertRaises(PackageConflict):
                self.drafts.export_setup(*self.ref, operation_id='e' * 32)
        self.assertEqual(self.count('package_approval_commands'), 0)

    def test_failed_command_receipt_write_rolls_back_whole_approval(self):
        from campaign_agent.adapters.sqlite_drafts import SQLiteDraftRepository
        with patch.object(SQLiteDraftRepository, 'append_approval_command', side_effect=StorageError('unavailable', 'Fault')):
            with self.assertRaises(StorageError): self.approve(operation_id='a' * 32)
        self.assertEqual(self.legacy(), [])
        self.assertEqual(self.count('package_approval_grants'), 0)

    def test_concurrent_reapprovals_compare_the_exact_previous_head(self):
        first = self.approve()
        self.revoke(first)
        barrier = Barrier(2)
        def attempt(_):
            drafts = self.reopen()
            barrier.wait(timeout=10)
            try:
                return drafts.approve_package(*self.ref, operation_id=uuid4().hex,
                                             expected_approval_id=first['id'])['approval']['id']
            except PackageConflict:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, range(2)))
        self.assertEqual(sum(r is not None for r in results), 1)
        self.assertEqual(self.count('package_approval_grants'), 2)

    def test_denied_revoke_and_replayed_export_do_not_change_records(self):
        grant = self.approve()
        self.drafts.export_setup(*self.ref, operation_id='e' * 32)
        self.authority.denied.add('youtube:campaign.approve')
        with self.assertRaises(PermissionError): self.revoke(grant)
        self.assertEqual(self.count('package_approval_revocations'), 0)
        self.authority.denied.add('youtube:campaign.export')
        with self.assertRaises(PermissionError): self.drafts.export_setup(*self.ref, operation_id='e' * 32)

    def test_malformed_clock_and_unsupported_policy_cannot_certify_approval(self):
        for value in (float('nan'), float('inf'), -1, True):
            self.now[0] = value
            with self.subTest(clock=value), self.assertRaises(PackageConflict): self.approve()
        self.now[0] = 1_800_000_000
        self.approve()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DROP TRIGGER package_approval_grants_no_update')
            db.execute("UPDATE package_approval_grants SET policy='future/v99'")
        with self.assertRaisesRegex(PackageConflict, 'unsupported_policy'): self.drafts.export_setup(*self.ref)

    def test_migration_preserves_five_prior_versions_and_rolls_back_failed_sixth(self):
        from campaign_agent.adapters.sqlite_schema import MIGRATIONS, migrate_path, versions
        from campaign_agent import migrations
        self.assertEqual(MIGRATIONS, migrations.MIGRATIONS)
        path = self.root / 'pre-approval.sqlite3'
        migrate_path(path, target=5)
        with closing(sqlite3.connect(path)) as db, db:
            before = db.execute('SELECT * FROM product_schema_migrations ORDER BY version').fetchall()
            db.execute('CREATE TABLE package_approval_commands(unrecognized TEXT)')
        with self.assertRaises(sqlite3.OperationalError): migrate_path(path)
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(versions(db), 5)
            self.assertEqual(db.execute('SELECT * FROM product_schema_migrations ORDER BY version').fetchall(), before)
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='package_approval_grants'").fetchone())

    def test_restoring_a_pre_revocation_backup_requires_fresh_review(self):
        from campaign_agent.recovery import backup_store, restore_store
        grant = self.approve()
        self.drafts.export_setup(*self.ref, operation_id='e' * 32)
        backup_store(self.path, self.media, self.root / 'backup')
        self.revoke(grant)
        restored = restore_store(self.root / 'backup', self.root / 'restored')
        def open_restored():
            return create_drafts(restored['database'], False, media_dir=self.media,
                                 access=self.authority, approval_clock=lambda: self.now[0])
        recovered = open_restored()
        with self.assertRaisesRegex(PackageConflict, 'authority_changed'):
            recovered.export_setup(*self.ref, operation_id='e' * 32)
        self.assertIsNotNone(recovered.read_approved_package(*self.ref, approval_id=grant['id']))
        fresh = recovered.approve_package(*self.ref, operation_id='c' * 32,
                                           expected_approval_id=grant['id'])['approval']
        self.assertEqual(open_restored().export_setup(*self.ref)['approval'], fresh)
        backup_store(restored['database'], restored['assets'], self.root / 'backup2')
        second = restore_store(self.root / 'backup2', self.root / 'restored2')
        again = create_drafts(second['database'], False, media_dir=self.media,
                              access=self.authority, approval_clock=lambda: self.now[0])
        with self.assertRaisesRegex(PackageConflict, 'authority_changed'): again.export_setup(*self.ref)
        with self.assertRaisesRegex(PackageConflict, 'revoked'): self.drafts.export_setup(*self.ref)

    def test_native_approval_history_rejects_mutation_replacement_and_cross_scope_revocation(self):
        grant = self.approve()
        self.revoke(grant, operation_id='b' * 32)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('PRAGMA foreign_keys=OFF')
            for table in ('package_approval_grants', 'package_approval_revocations', 'package_approval_commands'):
                for sql in ('DELETE FROM ' + table, 'UPDATE ' + table + ' SET actor_id=actor_id',
                            'INSERT OR REPLACE INTO ' + table + ' SELECT * FROM ' + table):
                    with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError): db.execute(sql)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute('INSERT INTO package_approval_revocations VALUES(?,?,?,?,?,?,?,?,?)',
                    ('foreign', 'brand', 'tts-sample', 2, self.ref[2], 'f' * 32, 'actor', self.now[0], 'Forged'))
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute('INSERT OR REPLACE INTO package_approval_grants SELECT client_id,brand_id,campaign_id,'
                           'revision,fingerprint,?,previous_id,policy,actor_id,approved_at,expires_at,authority,snapshot '
                           'FROM package_approval_grants', ('f' * 32,))

    def test_revocation_after_setup_reservation_blocks_dispatch_and_releases_known_unsent(self):
        from campaign_agent.bootstrap.runtime import create_runtime
        self.approve()
        runtime = create_runtime(self.path, media_dir=self.media, access=self.authority,
                                 approval_clock=lambda: self.now[0])
        setup = runtime.setup.validate(*self.ref)
        require = runtime.drafts.require
        calls = [0]
        def checked(capability):
            require(capability)
            if capability == 'youtube:setup.manage':
                calls[0] += 1
                if calls[0] == 3:
                    grant = runtime.drafts.review_package(*self.ref[:2])['approval']
                    runtime.drafts.revoke_package(*self.ref, grant['id'], 'b' * 32)
        with patch.object(runtime.drafts, 'require', side_effect=checked), \
             patch.object(runtime.setup.provider, 'create_paused', side_effect=AssertionError('Denied before dispatch')) as provider:
            with self.assertRaisesRegex(PackageConflict, 'revoked'):
                runtime.setup.create(*self.ref, setup['id'])
            provider.assert_not_called()
        self.assertEqual(runtime.setup.read(*self.ref)['status'], 'validated')

    def test_revoke_serializes_with_export_and_no_later_receipt_replay_succeeds(self):
        grant = self.approve()
        barrier = Barrier(2)
        def execute(kind):
            drafts = self.reopen()
            barrier.wait(timeout=10)
            if kind == 'revoke':
                return drafts.revoke_package(*self.ref, grant['id'], 'b' * 32)
            try:
                return drafts.export_setup(*self.ref, operation_id='e' * 32)
            except PackageConflict:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(execute, ('revoke', 'export')))
        with self.assertRaisesRegex(PackageConflict, 'revoked'):
            self.reopen().export_setup(*self.ref, operation_id='e' * 32)
        self.assertEqual(self.count('package_approval_revocations'), 1)


class ApprovalHttpTests(unittest.TestCase):
    def setUp(self):
        from test_hosted_access import HostedAccessTests
        self.case = HostedAccessTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.ref = self.case.prepare()

    def test_staff_revoke_replay_and_reapproval_preserve_existing_public_link_lifecycle(self):
        c = self.case
        approval = c.post(c.reviewer, '/api/campaign/approve', self.ref | {'operation_id': 'a' * 32})['approval']
        exported = c.post(c.reviewer, '/api/campaign/export', self.ref | {'operation_id': 'e' * 32})
        revoke = self.ref | {'approval_id': approval['id'], 'operation_id': 'b' * 32, 'reason': 'Withdrawn'}
        for actor, status in ((c.buyer, 403), (c.other, 400), (c.admin, 403)):
            c.post(actor, '/api/campaign/revoke-approval', revoke, status)
        first = c.post(c.reviewer, '/api/campaign/revoke-approval', revoke)
        self.assertEqual(c.post(c.reviewer, '/api/campaign/revoke-approval', revoke), first)
        c.post(c.reviewer, '/api/campaign/export', self.ref | {'operation_id': 'e' * 32}, 409)
        c.post(c.reviewer, '/api/campaign/approve', self.ref | {'operation_id': 'a' * 32}, 409)
        self.assertEqual(c.reviewer.get('/api/campaign/package', params={
            'revision': 2, 'approval': self.ref['fingerprint']}).status_code, 200)
        history = c.reviewer.get('/api/campaign/package', params={'revision': 2,
            'approval': self.ref['fingerprint'], 'approval_id': approval['id']}).json()
        self.assertTrue(history['historical'])
        self.assertEqual(history['revocations'][0]['approval_id'], approval['id'])
        token = exported['public_comparisons'][0]['path'].split('attribution=')[1]
        opened = c.public.post('/api/viewer/open', json={'attribution': token, 'visit_id': None},
                               headers={'Origin': c.app.viewer_origin})
        self.assertEqual(opened.status_code, 200, opened.text)
        second = c.post(c.reviewer, '/api/campaign/approve', self.ref | {
            'operation_id': 'c' * 32, 'expected_approval_id': approval['id']})['approval']
        self.assertNotEqual(first['approval_id'], second['id'])
        c.post(c.reviewer, '/api/campaign/export', self.ref | {'operation_id': 'e' * 32}, 409)
        c.post(c.reviewer, '/api/campaign/export', self.ref | {'operation_id': 'f' * 32})
        c.post(c.reviewer, '/api/campaign/revoke-approval', revoke)
        self.assertEqual(c.reviewer.get('/api/campaign/package?revision=2').json()['approval'], second)

    def test_authority_revoke_and_regrant_do_not_revive_an_approval(self):
        c = self.case
        approval = c.post(c.reviewer, '/api/campaign/approve', self.ref)['approval']
        previous = set(c.authority.permissions['reviewer-a'])
        c.authority.change_permissions('reviewer-a', previous - {'youtube:campaign.approve'})
        c.post(c.reviewer, '/api/campaign/export', self.ref, 409)
        c.authority.change_permissions('reviewer-a', previous)
        c.post(c.reviewer, '/api/campaign/export', self.ref, 409)
        c.post(c.reviewer, '/api/campaign/approve', self.ref | {
            'operation_id': 'a' * 32, 'expected_approval_id': approval['id']})
        c.post(c.reviewer, '/api/campaign/export', self.ref)

    def test_unconfigured_hosted_generation_source_denies_new_approval_without_writes(self):
        from functools import partial
        from campaign_agent.bootstrap.hosted import create_hosted_runtime
        c = self.case
        with patch.object(c.app, 'runtime_factory', partial(create_hosted_runtime, approval_authority=None)):
            c.post(c.reviewer, '/api/campaign/approve', self.ref, 503)
        with closing(sqlite3.connect(c.path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM package_approval_grants').fetchone()[0], 0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM campaign_package_approvals').fetchone()[0], 0)

    def test_unobserved_fixture_revoke_regrant_still_changes_generation(self):
        c = self.case
        grant = c.post(c.reviewer, '/api/campaign/approve', self.ref)['approval']
        c.authority.permissions['reviewer-a'].remove('youtube:campaign.approve')
        c.authority.permissions['reviewer-a'].add('youtube:campaign.approve')
        c.post(c.reviewer, '/api/campaign/export', self.ref, 409)
        c.post(c.reviewer, '/api/campaign/approve', self.ref | {
            'operation_id': 'a' * 32, 'expected_approval_id': grant['id']})
        c.authority.revoked.add('reviewer-a')
        c.authority.revoked.remove('reviewer-a')
        c.post(c.reviewer, '/api/campaign/export', self.ref, 409)


if __name__ == '__main__':
    unittest.main()
