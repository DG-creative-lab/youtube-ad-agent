from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

from httpx2 import Client, WSGITransport

from preview.application import FIXTURE, PreviewApplication, scope_for
from preview.build_seed import seed_database
from preview.storage import WorkspaceConflict, _turso_ready, sqlite_store


ORIGIN = "https://protected.example"
CODES = ("a" * 43, "b" * 43)
CLOCK = int(datetime(2026, 11, 18, tzinfo=timezone.utc).timestamp())
HEADERS = {"Origin": ORIGIN, "X-Placement-Review": "campaign", "X-Viewer": "comparison"}


class ProtectedPreviewTests(TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.path = Path(directory) / "snapshots.sqlite"
        self.invites = {scope_for(code): CLOCK + 600 for code in CODES}
        self.seed = seed_database()

    def client(self, code=None, *, store=None):
        if store is None:
            store = sqlite_store(self.path, FIXTURE)
        application = PreviewApplication(store, self.invites, ORIGIN,
                                         self.seed, clock=lambda: CLOCK)
        client = self.enterContext(Client(transport=WSGITransport(app=application), base_url=ORIGIN,
                                          headers=HEADERS))
        if code is not None:
            response = client.post("/invite", data={"code": code})
            self.assertEqual(response.status_code, 303, response.text)
        return client

    def test_pkce_state_survives_request_local_services_but_not_a_cold_application(self):
        import io
        from uuid import uuid4
        from campaign_agent.adapters.openrouter_models import OpenRouterMetadata
        from campaign_agent.adapters.fixture_access import AuthoredProviderMetadata
        from urllib.parse import urlsplit
        from unittest.mock import Mock
        fixture=AuthoredProviderMetadata();key='sk-or-v1-'+'a'*64;calls=[]
        def wire(request, *, timeout):
            calls.append(request.full_url)
            data={'key':key} if request.full_url.endswith('/auth/keys') else {'data':{
                'is_management_key':False,'is_provisioning_key':False,'expires_at':None,'limit_remaining':1}}
            return io.BytesIO(json.dumps(data).encode())
        def app_client():
            app=PreviewApplication(sqlite_store(self.path,FIXTURE),self.invites,ORIGIN,self.seed,
                clock=lambda:CLOCK,provider_metadata=OpenRouterMetadata(transport=wire))
            client=self.enterContext(Client(transport=WSGITransport(app=app),base_url=ORIGIN,headers=HEADERS))
            self.assertEqual(client.post('/invite',data={'code':CODES[0]}).status_code,303)
            return client
        client=app_client();tab=uuid4().hex
        response=client.post('/api/openrouter/authorize',json={'operation_id':uuid4().hex,'tab_id':tab})
        self.assertEqual(response.status_code,200,response.text);a=response.json()
        self.assertEqual(urlsplit(a['authorization_url']).netloc,'openrouter.ai');self.assertEqual(calls,[])
        done=client.post('/api/openrouter/exchange',json={'tab_id':tab,'state':a['state'],'code':'authored-preview-code'})
        self.assertEqual(done.status_code,200,done.text);lease=done.json()
        state=client.post('/api/openrouter/status',json={'tab_id':tab,'connection_id':lease['connection_id']},headers={'X-OpenRouter-Handle':lease['credential_handle']})
        self.assertEqual(state.status_code,200,state.text)
        self.assertEqual(calls.count('https://openrouter.ai/api/v1/auth/keys'),1)
        saved=sqlite_store(self.path,FIXTURE).load(scope_for(CODES[0]),include_snapshot=True).snapshot
        for secret in (key,'authored-preview-code',lease['credential_handle']):self.assertNotIn(secret.encode(),saved)
        fresh=client.post('/api/openrouter/authorize',json={'operation_id':uuid4().hex,'tab_id':tab}).json()
        cold=app_client();rejected=cold.post('/api/openrouter/exchange',json={'tab_id':tab,'state':fresh['state'],'code':'authored-preview-code'})
        self.assertEqual(rejected.status_code,409,rejected.text)
        self.assertEqual(calls.count('https://openrouter.ai/api/v1/auth/keys'),1)

    def test_authorization_callback_is_inert_without_the_strict_invite_cookie(self):
        client=self.client()
        response=client.get('/openrouter/callback?code=authored-code&state='+'a'*64)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.headers['referrer-policy'],'no-referrer')
        self.assertIn('history.replaceState',response.text)
        self.assertNotIn('authored-code',response.text)
        self.assertEqual(client.get('/api/mode').status_code,401)

    def test_review_store_identity_separates_seed_invites_and_reset_incarnations(self):
        first, second = self.client(CODES[0]), self.client(CODES[1])
        store = first.get('/api/mode').json()['commandStore']
        other = second.get('/api/mode').json()['commandStore']
        self.assertNotEqual(store, other)
        self.assertEqual(self.client(CODES[0]).get('/api/mode').json()['commandStore'], store)
        draft = first.get('/api/campaign').json()
        body = dict(campaign_id=draft['campaign_id'], revision=draft['revision'],
            title='Original invite only', goal=draft['brief']['goal'], placements=draft['placements'],
            operation_id='a'*32, store_id=store)
        self.assertEqual(second.post('/api/campaign/edit', json=body).status_code, 409)
        self.assertEqual(first.post('/api/campaign/edit', json=body).status_code, 200)
        self.assertEqual(self.client(CODES[0]).get('/api/mode').json()['commandStore'], store)
        self.assertEqual(first.post('/invite/reset', data={'confirm':'yes'}).status_code, 303)
        self.assertNotEqual(first.get('/api/mode').json()['commandStore'], store)
        self.assertEqual(first.post('/api/campaign/edit', json=body).status_code, 409)

    def retained_schema_six(self):
        from contextlib import closing
        import sqlite3
        from campaign_agent.adapters import sqlite_schema
        from campaign_agent import migrations
        from campaign_agent.bootstrap.runtime import create_runtime, DEMO_MEDIA_DIR
        from campaign_agent.agent.run import DEMO_REQUEST
        path = self.path.with_name('authored-schema-six.sqlite3')
        # Create real authored history with precisely the accepted six migrations.
        # No current-store tables or journal rows are removed to manufacture it.
        with patch.object(sqlite_schema, 'MIGRATIONS', sqlite_schema.MIGRATIONS[:6]), \
             patch.object(migrations, 'MIGRATIONS', migrations.MIGRATIONS[:6]):
            runtime = create_runtime(path, media_dir=DEMO_MEDIA_DIR)
            run = runtime.start(DEMO_REQUEST)
            result = runtime.resume(run)
            self.assertEqual(result['status'], 'ready_for_review')
            draft = runtime.drafts.read()
            review = runtime.drafts.review_package(draft['campaign_id'], draft['revision'])
            runtime.drafts.approve_package(draft['campaign_id'], draft['revision'], review['fingerprint'])
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute('SELECT MAX(version) FROM product_schema_migrations').fetchone()[0], 6)
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='command_store_identity'").fetchone())
            tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            rows = {t: db.execute('SELECT * FROM "'+t+'" ORDER BY rowid').fetchall() for t in tables}
        original = path.read_bytes()
        store = sqlite_store(self.path, FIXTURE)
        store.save(scope_for(CODES[0]), None, original)
        return store, original, rows, run

    def test_retained_schema_six_upgrade_preserves_history_and_persists_identity_before_mode(self):
        from contextlib import closing
        import sqlite3
        store, original, rows, run = self.retained_schema_six()
        client = self.client(CODES[0], store=store)
        response = client.get('/api/mode')
        self.assertEqual(response.status_code, 200, response.text)
        identity = response.json()['commandStore']
        upgraded = store.load(scope_for(CODES[0]), include_snapshot=True)
        self.assertNotEqual(upgraded.snapshot, original)
        path = self.path.with_name('upgraded-check.sqlite3'); path.write_bytes(upgraded.snapshot)
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute('SELECT MAX(version) FROM product_schema_migrations').fetchone()[0], 10)
            for table, before in rows.items():
                after = db.execute('SELECT * FROM "'+table+'" ORDER BY rowid').fetchall()
                self.assertEqual(after[:len(before)] if table == 'product_schema_migrations' else after, before, table)
        cold = self.client(CODES[0], store=store)
        self.assertEqual(cold.get('/api/mode').json()['commandStore'], identity)
        self.assertEqual(store.load(scope_for(CODES[0]), include_snapshot=True), upgraded)
        self.assertEqual(cold.get('/api/agent/run', params={'id': run}).json()['status'], 'ready_for_review')
        draft = cold.get('/api/campaign').json()
        edited = cold.post('/api/campaign/edit', json=dict(campaign_id=draft['campaign_id'], revision=draft['revision'],
            title='Continued after upgrade', goal=draft['brief']['goal'], placements=draft['placements'],
            operation_id='b'*32, store_id=identity), headers={'X-Campaign-Store': identity})
        self.assertEqual(edited.status_code, 200, edited.text)
        self.assertEqual(edited.json()['revision'], draft['revision']+1)
        self.assertEqual(cold.get('/api/campaign', params={'revision': draft['revision']}).json(), draft)

    def test_retained_upgrade_save_conflict_publishes_no_temporary_identity_and_can_retry(self):
        store, original, _, _ = self.retained_schema_six()
        before = store.load(scope_for(CODES[0]), include_snapshot=True)
        client = self.client(CODES[0], store=store)
        with patch.object(store, 'save', side_effect=WorkspaceConflict('Authored migration conflict')):
            response = client.get('/api/mode')
        self.assertEqual(response.status_code, 409, response.text)
        self.assertNotIn('commandStore', response.json())
        self.assertEqual(store.load(scope_for(CODES[0]), include_snapshot=True), before)
        self.assertEqual(client.get('/api/mode').status_code, 200)

    def test_concurrent_retained_upgrades_publish_only_the_winning_persisted_identity(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        store, _, _, _ = self.retained_schema_six()
        clients = [self.client(CODES[0], store=store) for _ in range(2)]
        barrier = Barrier(2)
        save = store.save
        def competing(invite, version, database, **options):
            barrier.wait(timeout=10)
            return save(invite, version, database, **options)
        with patch.object(store, 'save', side_effect=competing):
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(lambda client: client.get('/api/mode'), clients))
        self.assertEqual(sorted(r.status_code for r in responses), [200,409])
        winner = next(r.json()['commandStore'] for r in responses if r.status_code == 200)
        self.assertNotIn('commandStore', next(r.json() for r in responses if r.status_code == 409))
        self.assertEqual(store.load(scope_for(CODES[0])).version, 2)
        self.assertEqual(self.client(CODES[0], store=store).get('/api/mode').json()['commandStore'], winner)

    def test_schema_six_seed_is_upgraded_once_and_first_identity_survives_cold_reads(self):
        store, original, _, _ = self.retained_schema_six()
        self.seed = original
        first = self.client(CODES[1], store=store)
        mode = first.get('/api/mode')
        self.assertEqual(mode.status_code, 200, mode.text)
        identity = mode.json()['commandStore']
        saved = store.load(scope_for(CODES[1]), include_snapshot=True)
        self.assertIsNotNone(saved.snapshot)
        self.assertEqual(self.client(CODES[1], store=store).get('/api/mode').json()['commandStore'], identity)
        self.assertEqual(store.load(scope_for(CODES[1]), include_snapshot=True), saved)
        self.assertNotEqual(self.client(CODES[0], store=store).get('/api/mode').json()['commandStore'], identity)

    def test_unknown_retained_schema_is_not_reset_or_partly_persisted(self):
        from contextlib import closing
        import sqlite3
        store, _, _, _ = self.retained_schema_six()
        before = store.load(scope_for(CODES[0]), include_snapshot=True)
        path = self.path.with_name('invalid-history.sqlite3'); path.write_bytes(before.snapshot)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE product_schema_migrations SET checksum='unrecognized' WHERE version=1")
        store.save(scope_for(CODES[0]), before.version, path.read_bytes())
        corrupted = store.load(scope_for(CODES[0]), include_snapshot=True)
        response = self.client(CODES[0], store=store).get('/api/mode')
        self.assertEqual(response.status_code, 503, response.text)
        self.assertNotIn('commandStore', response.json())
        self.assertEqual(store.load(scope_for(CODES[0]), include_snapshot=True), corrupted)

    def test_health_rechecks_storage_after_a_successful_request(self):
        store = sqlite_store(self.path, FIXTURE)
        client = self.client(CODES[0], store=store)
        self.assertEqual(client.get("/health").status_code, 200)
        with patch.object(store, "connect", side_effect=TimeoutError("synthetic storage failure")):
            health = client.get("/health")
            self.assertEqual(health.status_code, 503)
            self.assertEqual(health.json()["storage"], "unavailable")
            self.assertEqual(client.head("/health").status_code, 503)
        health = client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["storage"], "ready")

    def test_turso_health_probe_requires_a_successful_query_with_a_timeout(self):
        close = {"type": "ok", "response": {"type": "close"}}
        execute = {"type": "ok", "response": {"type": "execute"}}
        error = {"type": "error", "error": {"message": "simulated query failure"}}
        with patch("preview.storage.HTTPSConnection") as connect:
            connection = connect.return_value
            response = MagicMock()
            response.__enter__.return_value = response
            connection.getresponse.return_value = response
            for status, result, ready in ((200, execute, True), (200, error, False), (401, error, False)):
                with self.subTest(status=status, result=result["type"]):
                    response.status = status
                    response.read.return_value = json.dumps({"results": [result, close]}).encode()
                    self.assertIs(_turso_ready("libsql://fixture.example", "test-token"), ready)
                    connect.assert_called_with("fixture.example", None, timeout=2)
            connection.getresponse.side_effect = TimeoutError
            self.assertFalse(_turso_ready("libsql://fixture.example", "test-token"))

    def test_agent_approval_viewer_and_isolation_survive_new_gateway(self):
        anonymous = self.client()
        self.assertEqual(anonymous.get("/invite").headers["referrer-policy"], "same-origin")
        self.assertEqual(anonymous.post("/invite", data={"code": CODES[0]},
                                        headers={"Origin": "null"}).status_code, 403)
        first = self.client(CODES[0])
        second = self.client(CODES[1])
        self.assertEqual(self.client().get("/api/campaign").status_code, 401)
        run_id = "9" * 32
        mode = first.get("/api/mode").json()
        self.assertIs(mode["openrouterAvailable"], False)
        request = mode["demoRequest"]
        initial = first.post("/api/agent/run", json={"run_id": run_id, "request": request})
        self.assertEqual(initial.status_code, 200, initial.text)
        run = initial.json()
        for _ in range(12):
            if run["status"] != "running":
                break
            response = first.post("/api/agent/run", json={"run_id": run_id})
            self.assertEqual(response.status_code, 200, response.text)
            run = response.json()
        self.assertEqual(run["status"], "ready_for_review", run)

        first = self.client(CODES[0])
        draft = first.get("/api/campaign").json()
        self.assertEqual(draft["revision"], 2)
        self.assertEqual(second.get("/api/campaign").json()["revision"], 1)
        self.assertEqual(second.get(f"/api/agent/run?id={run_id}").status_code, 404)
        package = first.get("/api/campaign/package?revision=2").json()
        reference = {"campaign_id": draft["campaign_id"], "revision": 2, "fingerprint": package["fingerprint"]}
        self.assertEqual(second.post("/api/campaign/approve", json=reference).status_code, 400)
        self.assertEqual(first.post("/api/campaign/approve", json=reference).status_code, 200)
        handoff = first.post("/api/campaign/export", json=reference)
        self.assertEqual(handoff.status_code, 200, handoff.text)
        self.assertEqual(handoff.json()["viewer_origin"], ORIGIN)
        viewer = first.post("/api/viewer/open", json={"creative_ref": "audiobook-reading-v1",
                                                     "example_ref": None, "visit_id": None})
        self.assertEqual(viewer.status_code, 200, viewer.text)
        take = viewer.json()["example"]["takes"][0]["url"]
        self.assertEqual(first.get(take, headers={"Range": "bytes=0-15"}).status_code, 206)
        self.assertEqual(second.get(take).status_code, 404)
        self.assertEqual(self.client().get(take).status_code, 401)
        self.assertEqual(first.post("/api/openrouter/connect", json={}).status_code, 403)

        self.assertEqual(second.post("/invite/reset", data={"confirm": "yes"}).status_code, 303)
        self.assertEqual(first.get("/api/campaign").json()["revision"], 2)
        self.assertEqual(second.post("/invite/disable", data={"confirm": "yes"}).status_code, 303)
        self.assertEqual(self.client().post("/invite", data={"code": CODES[1]}).status_code, 403)

    def test_stale_writes_cannot_overwrite_another_request_or_revive_a_disabled_invite(self):
        store = sqlite_store(self.path, FIXTURE)
        invite = scope_for(CODES[0])
        store.save(invite, None, self.seed)
        initial = store.load(invite)
        store.save(invite, initial.version, None, disable=True)
        with self.assertRaises(WorkspaceConflict):
            store.save(invite, initial.version, self.seed)
        with self.assertRaises(WorkspaceConflict):
            store.save(invite, None, self.seed)
        self.assertTrue(store.load(invite, include_snapshot=True).disabled)


class LivePreviewTests(TestCase):
    def setUp(self):
        from campaign_agent.adapters.fixture_access import AuthoredProviderMetadata
        self.metadata = AuthoredProviderMetadata()
        from dataclasses import replace
        self.metadata.profiles = tuple(replace(profile, version="preview-text-tools/test") for profile in self.metadata.profiles)
        self.directory = self.enterContext(TemporaryDirectory())
        self.path = Path(self.directory) / "live-preview.sqlite"
        self.store = sqlite_store(self.path, FIXTURE)
        self.invites = {scope_for(code): CLOCK + 600 for code in CODES}
        self.seed = seed_database()
        self.calls = []
        self.lose_response = False
        self.output_commands = []

    def completion(self, request, *, timeout):
        import io
        # The durable snapshot must already have a possibly-sent reservation.
        import sqlite3
        saved = self.store.load(scope_for(CODES[0]), include_snapshot=True)
        file = Path(self.directory) / "checkpoint.sqlite"
        file.write_bytes(saved.snapshot)
        with sqlite3.connect(file) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM inference_ledger WHERE state='dispatching'").fetchone()[0], 1)
        self.calls.append(request)
        if self.lose_response:
            raise TimeoutError("authored transport failure")
        name, arguments = self.output_commands.pop(0) if self.output_commands else ("respond", {
            "topic": "campaign_summary",
            "message": "I can help you plan a contextual campaign. What audience should we start with?"})
        return io.BytesIO(json.dumps({
            "id": "gen-authored-preview", "model": "fixture/tool-model",
            "usage": {"cost": 0, "prompt_tokens": 100, "completion_tokens": 25},
            "choices": [{"finish_reason": "tool_calls", "message": {"tool_calls": [{
                "id": "call-authored-preview", "type": "function", "function": {
                    "name": name, "arguments": json.dumps(arguments)}
            }]}}]
        }).encode())

    def client(self, code=CODES[0]):
        application = PreviewApplication(self.store, self.invites, ORIGIN, self.seed,
            clock=lambda: CLOCK, provider_metadata=self.metadata,
            provider_profiles=self.metadata.profiles, completion_transport=self.completion)
        client = self.enterContext(Client(transport=WSGITransport(app=application),
                                         base_url=ORIGIN, headers=HEADERS))
        self.assertEqual(client.post("/invite", data={"code": code}).status_code, 303)
        return client

    def post(self, client, path, data, *, credential=True):
        response = client.post(path, json=data, headers={"X-OpenRouter-Key": self.metadata.keys[0]} if credential else {})
        self.assertNotIn(self.metadata.keys[0], response.text)
        return response

    def prepare(self, permission="none"):
        from uuid import uuid4
        tab = uuid4().hex
        first = self.client()
        mode = first.get("/api/mode").json()
        self.assertIs(mode["liveInference"], True)
        self.assertEqual(mode["agentPlanner"]["models"], [])
        self.assertEqual(mode["agentPlanner"]["default"], "")
        imported = first.post("/api/agent/catalog", json={"label": "Permitted creator catalog", "rows": [
            {"video_id": "SAMPLE00001", "description": "Video editing tutorial",
             "source": "creator_supplied", "source_reference": "Creator permission for test"}]})
        self.assertEqual(imported.status_code, 200, imported.text)
        catalog_id = imported.json()["id"]
        connected = self.post(first, "/api/openrouter/connect",
            {"operation_id": uuid4().hex, "tab_id": tab})
        self.assertEqual(connected.status_code, 200, connected.text)
        connection = connected.json()["connection_id"]
        # Cold instances must preserve the provider identity and selection.
        second = self.client()
        catalogue = self.post(second, "/api/openrouter/models",
            {"connection_id": connection, "tab_id": tab, "search": "", "cursor": None})
        self.assertEqual(catalogue.status_code, 200, catalogue.text)
        selected = self.post(self.client(), "/api/openrouter/select", {
            "operation_id": uuid4().hex, "connection_id": connection, "tab_id": tab,
            "model_id": "fixture/tool-model", "catalogue_revision": catalogue.json()["catalogue_revision"],
            "profile": "planner", "max_run_cost_usd": "0"})
        self.assertEqual(selected.status_code, 200, selected.text)
        session, run = uuid4().hex, uuid4().hex
        start = self.post(second, "/api/agent/placements", {
            "run_id": run, "session_id": session, "request": "Help me plan a campaign",
            "model": "fixture/tool-model", "provider_selection_id": selected.json()["selection_id"],
            "catalog_id": catalog_id, "draft_permission": permission})
        self.assertEqual(start.status_code, 200, start.text)
        return run, session

    def test_dynamic_route_and_cached_prices_survive_fresh_preview_instances(self):
        from campaign_agent.application.catalogue_policy import select_live_endpoint
        self.metadata.profiles=()
        self.metadata.select_route=lambda credential,model,task,now,previous=None: select_live_endpoint(
            model,task,self.metadata.endpoints(credential,model),now,previous=previous)
        self.metadata.endpoint['supported_parameters'].remove('parallel_tool_calls')
        self.metadata.endpoint['pricing'].update(input_cache_read='0',discount=0)
        run,session=self.prepare()
        response=self.post(self.client(),'/api/agent/run',{'run_id':run})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['status'],'answered')
        self.assertEqual(self.post(self.client(),'/api/agent/run',{'run_id':run},credential=False).status_code,200)
        self.assertEqual(len(self.calls),1)
        self.assertNotIn('parallel_tool_calls',json.loads(self.calls[0].data))
        self.assertIn('What audience',self.client().get('/api/agent/conversation',params={'id':session}).json()['messages'][-1]['content'])

    def test_live_reply_cold_instance_checkpoint_and_secret_exclusion(self):
        run, session = self.prepare()
        response = self.post(self.client(), "/api/agent/run", {"run_id": run})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "answered")
        self.assertEqual(response.json()["result"]["reply_code"], "model_response")
        self.assertEqual(len(self.calls), 1)
        replay = self.post(self.client(), "/api/agent/run", {"run_id": run}, credential=False)
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(len(self.calls), 1)
        chat = self.client().get("/api/agent/conversation", params={"id": session}).json()
        self.assertIn("What audience", chat["messages"][-1]["content"])
        foreign = self.client(CODES[1]).get("/api/agent/conversation", params={"id": session})
        self.assertIn(foreign.status_code, (403, 404))
        snapshot = self.store.load(scope_for(CODES[0]), include_snapshot=True).snapshot
        self.assertNotIn(self.metadata.keys[0].encode(), snapshot)

    def test_unknown_completion_is_never_resent_after_a_fresh_instance(self):
        run, _ = self.prepare()
        self.lose_response = True
        response = self.post(self.client(), "/api/agent/run", {"run_id": run})
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(response.json()["code"], "inference_outcome_unknown")
        replay = self.post(self.client(), "/api/agent/run", {"run_id": run})
        self.assertEqual(replay.status_code, 409, replay.text)
        self.assertEqual(len(self.calls), 1)

    def test_failed_checkpoint_sends_zero_completions_and_live_cannot_start_offline(self):
        run, _ = self.prepare()
        with patch.object(self.store, "save", side_effect=WorkspaceConflict("authored conflict")):
            response = self.post(self.client(), "/api/agent/run", {"run_id": run})
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.calls, [])
        response = self.post(self.client(), "/api/agent/run",
            {"run_id": "f" * 32, "request": "Prepare a YouTube test for ElevenLabs Text to Speech."}, credential=False)
        self.assertEqual(response.status_code, 409, response.text)

    def test_selected_model_classifies_inspected_catalog_without_simulation(self):
        from unittest.mock import patch
        from campaign_agent.placement_discovery import SimulatedClassifier
        self.output_commands = [("read_campaign", {}), ("inspect_catalog", {}),
            ("classify_catalog", {"assignments": [{"id": "SAMPLE00001", "context": "video-editing"}]}),
            ("save_placement_draft", {"video_ids": ["SAMPLE00001"]})]
        run, _ = self.prepare(permission="placements")
        with patch.object(SimulatedClassifier, "classify", side_effect=AssertionError("Unexpected simulation")):
            for _ in range(4):
                response = self.post(self.client(), "/api/agent/run", {"run_id": run})
                self.assertEqual(response.status_code, 200, response.text)
                if response.json()["status"] != "running":
                    break
                if response.json()["steps"][-1]["tool"] == "inspect_catalog":
                    first = response.json()["steps"][-1]["result"]["entries"][0]["video_id"]
                    self.output_commands[0] = ("classify_catalog", {"assignments": [{"id": first, "context": "video-editing"}]})
                    self.output_commands[1] = ("save_placement_draft", {"video_ids": [first]})
        self.assertEqual(response.json()["status"], "ready_for_review")
        self.assertEqual(len(self.calls), 4)
        classified = next(step for step in response.json()["steps"] if step["tool"] == "classify_catalog")
        self.assertEqual(classified["result"]["route"], "main_model")
        self.assertNotIn("simulated", response.json()["result"]["message"].lower())


class LiveTransportTests(TestCase):
    def test_total_deadline_and_credential_stdin(self):
        from urllib.request import Request
        from types import SimpleNamespace
        import subprocess
        from preview.providers import send
        from campaign_agent.ports.inference import ProviderError
        key = "authored-key-for-transport-test"
        request = Request("https://openrouter.ai/api/v1/chat/completions",
                          data=b'{"messages":[]}', headers={"Authorization": "Bearer " + key})
        with patch("preview.providers.subprocess.run",
                   return_value=SimpleNamespace(returncode=0, stdout=b'200\n{"data":[]}')) as run:
            with send(request, timeout=30) as response:
                self.assertEqual(response.read(), b'{"data":[]}')
            args, options = run.call_args
            self.assertNotIn(key, repr(args))
            self.assertIn(key.encode(), options["input"])
            self.assertEqual(options["timeout"], 27)
            self.assertIs(options["stderr"], subprocess.DEVNULL)
        with patch("preview.providers.subprocess.run", side_effect=subprocess.TimeoutExpired("provider", 27)):
            with self.assertRaises(ProviderError) as raised:
                send(request, timeout=30)
            self.assertNotIn(key, str(raised.exception))
