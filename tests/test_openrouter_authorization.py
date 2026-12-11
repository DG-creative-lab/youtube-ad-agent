"""PKCE through actual hosted routes/native records, with an authored exchange only."""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import io
import json
import sqlite3
from threading import Event
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
import unittest
from unittest.mock import Mock
from campaign_agent.adapters.openrouter_authorization import OpenRouterAuthorization
from campaign_agent.adapters.memory_authorization import MemoryAuthorizationAttempts
from campaign_agent.ports.inference import ForegroundCredential, ProviderError
import test_openrouter_http as fixtures


class AuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.c = fixtures.OpenRouterHttpTests(); self.c.setUp(); self.addCleanup(self.c.doCleanups)
        self.calls = []
        def exchange(code, verifier):
            self.calls.append((code,verifier))
            return ForegroundCredential(self.c.key)
        self.c.service.authorization = Mock(exchange=exchange)

    def post(self, action, body, *, client=None, status=200, headers=None):
        response=(client or self.c.buyer).post('/api/openrouter/'+action,json=body,headers=headers or {})
        self.assertEqual(response.status_code,status,response.text)
        self.assertNotIn(self.c.key,response.text)
        return response.json()

    def begin(self, **kw):
        return self.post('authorize',{'tab_id':self.c.tab,'operation_id':uuid4().hex},**kw)

    def complete(self, attempt, **kw):
        return self.post('exchange',{'tab_id':self.c.tab,'state':attempt['state'],'code':'authored-one-use-code'},**kw)

    def counts(self):
        with closing(sqlite3.connect(self.c.path)) as db:
            return {t:(db.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] if db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(t,)).fetchone() else 0) for t in ('provider_connections','provider_selections','model_inference_records','agent_runs','campaign_revisions')}

    def test_authorize_exchange_handle_reload_expiry_and_no_implicit_inference(self):
        before=self.counts();a=self.begin();u=urlsplit(a['authorization_url']);q=parse_qs(u.query)
        self.assertEqual(u.scheme+'://'+u.netloc+u.path,'https://openrouter.ai/auth')
        self.assertEqual(q['callback_url'],[self.c.app.staff_origin+'/openrouter/callback'])
        self.assertEqual(q['limit'],['1.00']);self.assertEqual(q['expiration'],['1-hour'])
        self.assertEqual(q['code_challenge_method'],['S256']);self.assertEqual(q['state'],[a['state']])
        self.assertEqual(self.calls,[]);self.assertEqual(self.counts(),before)
        result=self.complete(a)
        self.assertEqual(len(self.calls),1)
        expected=base64.urlsafe_b64encode(hashlib.sha256(self.calls[0][1].encode()).digest()).rstrip(b'=').decode()
        self.assertEqual(q['code_challenge'],[expected]);self.assertNotIn(self.calls[0][1],a['authorization_url'])
        self.assertGreater(result['expires_at'],a['expires_at']+300)  # Pending state does not shorten the existing hour lease.
        base={'tab_id':self.c.tab,'connection_id':result['connection_id']};header={'X-OpenRouter-Handle':result['credential_handle']}
        for _ in range(2):
            state=self.post('status',base,headers=header);self.assertEqual(state['expires_at'],result['expires_at']);self.assertIsNone(state['selection'])
        cat=self.post('models',{**base,'search':'','cursor':None},headers=header)
        selected=self.post('select',self.c.selection(result['connection_id'],cat['catalogue_revision']),headers=header)
        self.assertEqual(selected['max_run_cost_usd'],'0')
        after=self.counts();self.assertEqual(after,{**before,'provider_connections':before['provider_connections']+1,'provider_selections':before['provider_selections']+1})
        self.complete(a,status=409);self.assertEqual(len(self.calls),1)
        with closing(sqlite3.connect(self.c.path)) as db: snapshot='\n'.join(db.iterdump())
        for secret in (self.c.key,'authored-one-use-code',self.calls[0][1],result['credential_handle']):self.assertNotIn(secret,snapshot)
        self.assertNotIn(self.calls[0][1],repr(self.c.service.authorizations.entries))

    def test_cancelling_after_a_lost_exchange_response_revokes_the_created_lease(self):
        a=self.begin();result=self.complete(a)
        self.post('cancel',{'tab_id':self.c.tab,'state':a['state']})
        self.post('status',{'tab_id':self.c.tab,'connection_id':result['connection_id']},
            headers={'X-OpenRouter-Handle':result['credential_handle']},status=409)
        self.assertEqual(self.c.service.credential_store._entries,{})
        with closing(sqlite3.connect(self.c.path)) as db:
            self.assertIsNotNone(db.execute('SELECT revoked_at FROM provider_connections WHERE id=?',(result['connection_id'],)).fetchone()[0])

    def test_wrong_actor_tab_store_and_credential_headers_never_exchange(self):
        a=self.begin();body={'tab_id':self.c.tab,'state':a['state'],'code':'authored-code'}
        self.post('exchange',body,client=self.c.other,status=409)
        self.post('exchange',{**body,'tab_id':uuid4().hex},status=409)
        self.post('exchange',body,headers={'X-OpenRouter-Key':self.c.key},status=400)
        self.post('exchange',body,headers={'X-Campaign-Store':'foreign-store'},status=409)
        with closing(sqlite3.connect(self.c.path)) as db,db:db.execute('UPDATE command_store_identity SET token=?',(uuid4().hex,))
        self.complete(a,status=409);self.assertEqual(self.calls,[])

    def test_cancellation_supersession_restart_and_elapsed_attempt_do_not_exchange(self):
        a=self.begin();self.post('cancel',{'tab_id':self.c.tab,'state':a['state']});self.complete(a,status=409)
        a=self.begin();b=self.begin();self.complete(a,status=409)
        self.c.service.authorizations=MemoryAuthorizationAttempts(self.c.service.clock)
        self.complete(b,status=409)
        a=self.begin();entry=self.c.service.authorizations.entries[a['state']];entry.expires=0
        self.complete(a,status=409);self.assertEqual(self.calls,[])

    def test_logout_and_changed_current_campaign_block_exchange(self):
        a=self.begin();self.c.buyer.post('/api/session/context',json={'campaign_id':'campaign-a-brand2'})
        self.complete(a,status=409);self.assertEqual(self.calls,[])
        # Sign-out also removes pending state, rather than retaining a usable verifier.
        self.c.buyer.post('/api/session/end',json={})
        self.assertTrue(all(not e.verifier for e in self.c.service.authorizations.entries.values()))

    def test_cancelled_inflight_exchange_cannot_install_a_late_credential(self):
        entered,release=Event(),Event()
        def delayed(code,verifier):
            self.calls.append((code,verifier));entered.set();self.assertTrue(release.wait(5));return ForegroundCredential(self.c.key)
        self.c.service.authorization=Mock(exchange=delayed)
        a=self.begin();before=self.counts()
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(self.complete,a,status=409)
            self.assertTrue(entered.wait(5))
            self.post('cancel',{'tab_id':self.c.tab,'state':a['state']});release.set();future.result()
        self.assertEqual(self.counts(),before);self.assertEqual(self.c.service.credential_store._entries,{})

    def test_legacy_key_connection_supersedes_pending_authorization(self):
        a=self.begin();self.c.connect();self.complete(a,status=409);self.assertEqual(self.calls,[])

    def test_reviewer_bad_fields_origin_and_missing_csrf_do_not_start_authorization(self):
        self.begin(client=self.c.reviewer,status=403)
        for extra in ({'callback_url':'https://foreign.example/openrouter/callback'}, {'limit':'999'}, {'resume_connection_id':'a'*64}):
            self.post('authorize',{'tab_id':self.c.tab,'operation_id':uuid4().hex,**extra},status=400)
        self.begin(headers={'X-CSRF-Token':'foreign'},status=403)
        self.begin(headers={'Origin':'https://foreign.example'},status=403)
        self.assertEqual(self.calls,[]);self.assertEqual(self.c.service.authorizations.entries,{})

    def test_pending_capacity_does_not_evict_another_owners_attempt(self):
        self.c.service.authorizations.limit=1
        a=self.begin();self.begin(client=self.c.other,status=429)
        self.complete(a);self.assertEqual(len(self.calls),1)

    def test_exchange_failure_is_terminal_and_sanitized(self):
        self.c.service.authorization=OpenRouterAuthorization(transport=Mock(side_effect=RuntimeError('AUTHORED-SECRET')))
        a=self.begin();self.complete(a,status=503);self.complete(a,status=409)
        self.assertEqual(self.c.service.authorization.transport.call_count,1)
        self.assertEqual(self.counts()['provider_connections'],0)

    def test_callback_relays_only_to_same_origin_and_needs_no_session(self):
        with fixtures.TestClient(self.c.app.staff,base_url=self.c.app.staff_origin) as client:
            response=client.get('/openrouter/callback?code=authored-code&state='+'a'*64)
        self.assertEqual(response.status_code,200)
        self.assertIn('history.replaceState',response.text);self.assertIn('location.origin',response.text)
        self.assertNotIn('fetch(',response.text);self.assertNotIn('authored-code',response.text)
        self.assertEqual(response.headers['referrer-policy'],'no-referrer');self.assertEqual(response.headers['cache-control'],'no-store')


class ExchangeAdapterTests(unittest.TestCase):
    def test_fixed_exchange_s256_and_bounded_sanitized_responses(self):
        key='sk-or-v1-'+'a'*64;calls=[]
        def transport(request,*,timeout):
            calls.append((request,timeout));return io.BytesIO(json.dumps({'key':key}).encode())
        value=OpenRouterAuthorization(transport=transport).exchange('authored-code','v'*64)
        self.assertEqual(value.key,key);request,timeout=calls[0]
        self.assertEqual(request.full_url,'https://openrouter.ai/api/v1/auth/keys');self.assertEqual(request.method,'POST');self.assertEqual(timeout,5)
        self.assertEqual(json.loads(request.data),{'code':'authored-code','code_verifier':'v'*64,'code_challenge_method':'S256'})
        self.assertIsNone(request.get_header('Authorization'))
        for data in (b'x'*65537,b'{"key":"bad"}',b'{"key":"bad","key":"bad"}',b'[]'):
            with self.subTest(size=len(data)):
                fake=Mock(return_value=io.BytesIO(data))
                with self.assertRaises(ProviderError) as raised:OpenRouterAuthorization(transport=fake).exchange('code','verifier')
                self.assertEqual(raised.exception.code,'authorization_unavailable');self.assertEqual(fake.call_count,1)
