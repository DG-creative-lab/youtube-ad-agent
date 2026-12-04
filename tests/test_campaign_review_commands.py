"""Operator edits: native revisions, receipt recovery and store incarnation fences."""
from contextlib import closing
import json
import sqlite3
from unittest.mock import patch
from uuid import uuid4
import unittest
from campaign_agent.adapters.sqlite_drafts import SQLiteDraftRepository
from campaign_agent.bootstrap.runtime import create_drafts
from campaign_agent.domain.errors import PackageConflict, StaleDraft
from campaign_agent.ports.storage_errors import StorageError
import test_approval_lifecycle as fixtures

class ReviewCommandTests(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.ApprovalLifecycleTests(); self.case.setUp(); self.addCleanup(self.case.doCleanups)
        self.drafts = self.case.drafts
        self.initial = self.drafts.read()
        self.payload = dict(campaign_id=self.initial['campaign_id'], revision=self.initial['revision'],
            title=self.initial['brief']['title'], goal=self.initial['brief']['goal'],
            placements=self.initial['placements'], operation_id=uuid4().hex, store_id=self.drafts.command_store())

    def edit(self, **fields):
        return self.drafts.edit_package(**(self.payload | fields))

    def test_unchanged_and_reordered_saves_keep_revision_and_exact_approval(self):
        grant = self.case.approve()
        self.assertEqual(self.edit(), self.initial)
        self.assertEqual(self.edit(operation_id=uuid4().hex, placements=list(reversed(self.initial['placements']))), self.initial)
        self.assertEqual(self.drafts.review_package(*self.case.ref[:2])['approval'], grant)

    def test_changed_title_objective_and_context_are_in_exact_package_and_invalidate_approval(self):
        self.case.approve()
        rows = [dict(r, creative='audiobook') for r in self.initial['placements']]
        saved = self.edit(title='  New campaign  ', goal='Different objective', placements=rows)
        self.assertEqual(saved['revision'], 3)
        package = self.drafts.review_package('tts-sample', 3)
        self.assertEqual(package['package']['title'], 'New campaign')
        self.assertEqual(package['package']['proposed_setup']['objective'], 'Different objective')
        self.assertIsNone(package['approval'])
        self.assertEqual(self.drafts.read(2), self.initial)
        self.assertEqual(package['package']['groups'][0]['placements'], [])

    def test_lost_ack_recovers_original_receipt_after_restart_and_later_revision(self):
        saved = self.edit(title='First edit')
        self.drafts = self.case.reopen()
        later = self.edit(revision=3, title='Second edit', operation_id=uuid4().hex)
        self.assertEqual(self.edit(title='First edit'), saved)
        self.assertEqual(self.drafts.read(), later)
        with self.assertRaises(PackageConflict): self.edit(title='Changed request with reused identity')
        with self.assertRaises(StaleDraft): self.edit(operation_id=uuid4().hex)

    def test_failed_receipt_persistence_rolls_back_revision(self):
        with patch.object(SQLiteDraftRepository, 'append_edit_command', side_effect=StorageError('unavailable','Fault')):
            with self.assertRaises(StorageError): self.edit(title='Must roll back')
        self.assertEqual(self.drafts.read(), self.initial)

    def test_other_store_and_verified_restore_cannot_retarget_retained_commands(self):
        from campaign_agent.recovery import backup_store, restore_store
        original_store = self.drafts.command_store()
        self.assertEqual(self.case.reopen().command_store(), original_store)
        other = create_drafts(self.case.root/'other.sqlite3', False, media_dir=self.case.media)
        self.assertNotEqual(other.command_store(), original_store)
        with self.assertRaises(PackageConflict): other.edit_package(**self.payload)
        grant = self.case.approve()
        with self.assertRaises(PackageConflict): self.drafts.export_setup(*self.case.ref, store_id=other.command_store())
        with self.assertRaises(PackageConflict): self.drafts.revoke_package(*self.case.ref, grant['id'], uuid4().hex, store_id=other.command_store())
        self.edit()  # A retained receipt must keep its original store incarnation too.
        backup_store(self.case.path, self.case.media, self.case.root/'backup-review')
        restored = restore_store(self.case.root/'backup-review', self.case.root/'restored-review')
        recovered = create_drafts(restored['database'], False, media_dir=self.case.media, access=self.case.authority)
        self.assertNotEqual(recovered.command_store(), original_store)
        with self.assertRaises(PackageConflict): recovered.edit_package(**self.payload)
        with self.assertRaises(PackageConflict):
            recovered.edit_package(**(self.payload | {'store_id': recovered.command_store()}))

    def test_concurrent_same_operation_has_one_revision_and_one_receipt(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        barrier = Barrier(2)
        def save(_):
            drafts = self.case.reopen()
            barrier.wait(timeout=10)
            return drafts.edit_package(**(self.payload | {'title':'One concurrent edit'}))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(save, range(2)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(self.drafts.read()['revision'], 3)
        self.assertEqual(self.case.count('campaign_edit_commands'), 1)

    def test_final_permission_failure_rolls_back_both_revision_and_receipt(self):
        append = SQLiteDraftRepository.append_snapshot
        def revoke(records, *args):
            append(records, *args)
            self.case.authority.denied.add('youtube:campaign.draft')
        with patch.object(SQLiteDraftRepository, 'append_snapshot', revoke):
            with self.assertRaises(PermissionError): self.edit(title='Denied at commit')
        self.assertEqual(self.drafts.read(), self.initial)
        self.assertEqual(self.case.count('campaign_edit_commands'), 0)

    def test_denied_and_forged_provenance_edits_leave_original_state(self):
        self.case.authority.denied.add('youtube:campaign.draft')
        with self.assertRaises(PermissionError): self.edit(title='Denied')
        self.case.authority.denied.clear()
        with self.assertRaises(ValueError): self.edit(placements=[self.initial['placements'][0] | {'source':'invented'}])
        self.assertEqual(self.drafts.read(), self.initial)

class ReviewLocalHttpTests(unittest.TestCase):
    def test_store_header_fences_agent_dispatch_and_missing_identity_returns_json_unavailable(self):
        from email.message import Message
        from io import BytesIO
        from types import SimpleNamespace
        from scripts.placement_review import build_handler
        case = fixtures.ApprovalLifecycleTests(); case.setUp(); self.addCleanup(case.doCleanups)
        handler = build_handler(False, case.path, operator_token='authored', media_dir=case.media,
                                initialize=True, register_catalogs=False)
        def call(method, path, store=None):
            request = object.__new__(handler)
            request.path, request.rfile = path, BytesIO(b'{"run_id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}')
            request.server = SimpleNamespace(request_origin='http://127.0.0.1:18765', viewer_origin='http://127.0.0.1:18766', viewer_request=False)
            request.headers = Message()
            for key, value in {'Host':'127.0.0.1:18765','X-Local-Operator':'authored'}.items(): request.headers[key]=value
            if store is not None: request.headers['X-Campaign-Store']=store
            results=[];request.send=lambda status,body,*args,**kwargs:results.append((status,body))
            getattr(request,'do_'+method)()
            return results[0]
        self.assertEqual(call('GET','/api/mode')[0],200)
        self.assertEqual(call('POST','/api/agent/run','different-store')[0],409)
        self.assertEqual(case.count('agent_runs'),0)
        with closing(sqlite3.connect(case.path)) as db,db: db.execute('DELETE FROM command_store_identity')
        self.assertEqual(call('GET','/api/mode')[0],503)

class ReviewHttpTests(unittest.TestCase):
    def test_foreign_store_blocks_recorded_agent_start_and_resume_before_revision_write(self):
        from test_hosted_access import HostedAccessTests
        c = HostedAccessTests(); c.setUp(); self.addCleanup(c.doCleanups)
        mode = c.buyer.get('/api/mode').json()
        body = dict(request=mode['demoRequest'], model='simulated', session_id=uuid4().hex,
                    run_id=uuid4().hex, catalog_id=mode['agentPlanner']['catalogs'][0]['id'], draft_permission='placements')
        denied = c.buyer.post('/api/agent/placements', json=body, headers={'X-Campaign-Store':'foreign-store'})
        self.assertEqual(denied.status_code, 409, denied.text)
        with closing(sqlite3.connect(c.path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM agent_runs').fetchone()[0], 0)
        self.assertEqual(c.buyer.get('/api/campaign').json()['revision'], 1)
        accepted = c.buyer.post('/api/agent/placements', json=body, headers={'X-Campaign-Store':mode['commandStore']})
        self.assertEqual(accepted.status_code, 200, accepted.text)
        denied = c.buyer.post('/api/agent/run', json={'run_id':body['run_id']}, headers={'X-Campaign-Store':'foreign-store'})
        self.assertEqual(denied.status_code, 409, denied.text)
        self.assertEqual(c.buyer.get('/api/campaign').json()['revision'], 1)
        for _ in range(4):
            resumed = c.buyer.post('/api/agent/run', json={'run_id':body['run_id']}, headers={'X-Campaign-Store':mode['commandStore']})
            self.assertEqual(resumed.status_code, 200, resumed.text)
            if resumed.json()['status'] != 'running': break
        self.assertEqual(resumed.json()['status'], 'ready_for_review')
        self.assertEqual(c.buyer.get('/api/campaign').json()['revision'], 2)

    def test_staff_transport_uses_same_editor_and_store_guard(self):
        from test_hosted_access import HostedAccessTests
        c=HostedAccessTests(); c.setUp(); self.addCleanup(c.doCleanups)
        ref=c.prepare(); draft=c.buyer.get('/api/campaign').json(); mode=c.buyer.get('/api/mode').json()
        body=dict(campaign_id=ref['campaign_id'], revision=2, title='Edited in staff UI', goal=draft['brief']['goal'],
            placements=draft['placements'], operation_id=uuid4().hex, store_id=mode['commandStore'])
        saved=c.post(c.buyer,'/api/campaign/edit',body)
        self.assertEqual(saved['revision'],3)
        self.assertEqual(c.post(c.buyer,'/api/campaign/edit',body),saved)
        self.assertEqual(c.buyer.post('/api/campaign/edit',json=body,headers={'X-Campaign-Store':'foreign'}).status_code,409)
        c.post(c.reviewer,'/api/campaign/edit',body,403) # Actor-bound store, never reuses another actor's receipt.

if __name__ == '__main__': unittest.main()
