"""Connect-once transport uses real native ownership; handles never grant authority."""
from contextlib import closing
from dataclasses import replace
import sqlite3
import unittest
from uuid import uuid4

from campaign_agent.adapters.memory_credentials import MemoryProviderCredentials
from campaign_agent.ports.inference import ForegroundCredential, ProviderError
from campaign_agent.ports.provider_credentials import CredentialLease, CredentialScope
import test_openrouter_http as http_fixtures


class ProviderHandleTests(unittest.TestCase):
    def setUp(self):
        self.fixture=http_fixtures.OpenRouterHttpTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)

    def connect(self):
        c=self.fixture
        return c.connect(credential_transport='handle-v1')

    def call(self,action,body,handle,*,client=None,status=200,extra=None):
        c=self.fixture
        response=(client or c.buyer).post('/api/openrouter/'+action,json=body,
            headers={'X-OpenRouter-Handle':handle,**(extra or {})})
        self.assertEqual(response.status_code,status,response.text)
        self.assertNotIn(c.key,response.text)
        self.assertEqual(response.headers['cache-control'],'no-store')
        return response.json()

    def test_connect_once_models_selection_status_replay_and_no_persisted_secret(self):
        c=self.fixture;connected=self.connect();handle=connected['credential_handle'];connection=connected['connection_id']
        self.assertNotEqual(handle,connection)
        base={'connection_id':connection,'tab_id':c.tab}
        catalogue=self.call('models',{**base,'search':'','cursor':None},handle)
        selected=self.call('select',c.selection(connection,catalogue['catalogue_revision']),handle)
        status=self.call('status',base,handle)
        self.assertEqual(status['selection'],selected)
        self.assertEqual(status['expires_at'],connected['expires_at'])
        count=len(c.metadata.requests)
        self.assertEqual(self.call('status',base,handle),status)
        self.assertEqual(len(c.metadata.requests),count)
        with closing(sqlite3.connect(c.path)) as db:
            snapshot='\n'.join(db.iterdump())
        self.assertNotIn(c.key,snapshot);self.assertNotIn(handle,snapshot)
        self.assertNotIn(c.key,repr(c.service.credential_store._entries))

    def test_handle_cannot_cross_actor_connection_or_credential_transport(self):
        c=self.fixture;one=self.connect();two=self.connect()
        body={'connection_id':one['connection_id'],'tab_id':c.tab}
        before=len(c.metadata.requests)
        self.call('status',body,one['credential_handle'],client=c.other,status=409)
        self.call('status',body,two['credential_handle'],status=403)
        self.call('status',body,one['credential_handle'],status=400,extra={'X-OpenRouter-Key':c.key})
        self.assertEqual(len(c.metadata.requests),before)
        self.assertEqual(self.call('status',body,one['credential_handle'])['connection_id'],one['connection_id'])

    def test_server_restart_requires_original_key_without_changing_connection_deadline(self):
        c=self.fixture;first=self.connect();body={'connection_id':first['connection_id'],'tab_id':c.tab}
        c.service.credential_store=MemoryProviderCredentials(clock=c.service.clock)
        self.call('status',body,first['credential_handle'],status=409)
        reconnected=c.connect(resume_connection_id=first['connection_id'],credential_transport='handle-v1')
        self.assertEqual(reconnected['connection_id'],first['connection_id'])
        self.assertEqual(reconnected['expires_at'],first['expires_at'])
        self.assertNotEqual(reconnected['credential_handle'],first['credential_handle'])
        self.call('status',body,reconnected['credential_handle'])

    def test_disconnect_and_logout_remove_only_the_original_session_keys(self):
        c=self.fixture;first=self.connect();body={'connection_id':first['connection_id'],'tab_id':c.tab}
        other=c.post('connect',dict(operation_id=uuid4().hex,tab_id=c.tab,credential_transport='handle-v1'),client=c.other)
        c.post('disconnect',body,key=False)
        self.call('status',body,first['credential_handle'],status=409)
        current=self.connect()
        self.assertEqual(c.buyer.post('/api/session/end',json={}).status_code,200)
        self.assertFalse(any(lease.connection_id==current['connection_id'] for _,lease in c.service.credential_store._entries.values()))
        self.call('status',{'connection_id':other['connection_id'],'tab_id':c.tab},other['credential_handle'],client=c.other)

    def test_fixed_expiry_and_bounded_store_do_not_evict_another_owner_to_admit_a_key(self):
        now=[100.0];store=MemoryProviderCredentials(clock=lambda:now[0],limit=1)
        scope=CredentialScope('actor','session','client','brand','workspace','installation','campaign')
        lease=CredentialLease(ForegroundCredential('authored-private-value'), 'a'*64, 110.0)
        handle=store.put(scope,lease)
        self.assertEqual(store.put(scope,lease),handle)
        with self.assertRaises(ProviderError):store.put(scope._replace(actor_id='other'),replace(lease,connection_id='b'*64))
        self.assertEqual(store.get(scope,handle),lease)
        now[0]=111
        with self.assertRaises(ProviderError):store.get(scope,handle)
        self.assertEqual(store._entries,{})
