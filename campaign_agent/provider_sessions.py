"""Foreground connection/catalogue commands; stores verifiers, never provider credentials."""
from contextlib import closing
from dataclasses import dataclass, field, replace
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
import sqlite3
from time import time

from campaign_agent.domain.scope import WorkspaceContext
from .application.catalogue_policy import fingerprint, normalize, select_endpoint, compatible_model, model_id, price, maximum_cost, scene_image_settings
from .application.provider_authorization import authorization_request, validate_callback
from .ports.provider_authorization import ProviderAuthorization, ProviderAuthorizationState
from .ports.drafts import CampaignDraftStorage
from .ports.access import AccessRequest, AccessUnavailable
from .ports.inference import CatalogueState, ForegroundCredential, ProviderError
from .ports.provider_credentials import CredentialLease, CredentialScope, ProviderCredentialStore

SHORT_ID=re.compile(r'[0-9a-f]{32}')
LONG_ID=re.compile(r'[0-9a-f]{64}')
FIELDS={
    'authorize': ({'operation_id','tab_id'}, set()),
    'exchange': ({'state','code','tab_id'}, set()),
    'cancel': ({'state','tab_id'}, set()),
    'connect':({'operation_id','tab_id'},{'resume_connection_id','credential_transport'}),
    'status':({'connection_id','tab_id'},set()),
    'models':({'connection_id','tab_id','search','cursor'},{'tools_only','max_input_price','max_output_price','sort'}),
    'select':({'operation_id','connection_id','tab_id','model_id','catalogue_revision','profile','max_run_cost_usd'},set()),
    'disconnect':({'connection_id','tab_id'},set()),
    'reconcile':({'run_id','inference_position'},set()),
}


@dataclass(frozen=True)
class ProviderContext:
    actor_id: str
    native: WorkspaceContext
    campaign_id: str
    session_digest: str
    expires_at: float
    command: dict
    local_validate: object = field(repr=False,compare=False)
    credential_connection_id: str | None = None


def validate_fields(action, data):
    if action not in FIELDS or not isinstance(data,dict):
        raise ProviderError('invalid_request')
    required,optional=FIELDS[action]
    if not required<=data.keys() or data.keys()-required-optional:
        raise ProviderError('invalid_request')
    if action in ('exchange','cancel') and (not isinstance(data['state'],str) or not LONG_ID.fullmatch(data['state'])):
        raise ProviderError('invalid_request')
    if action=='exchange' and (not isinstance(data['code'],str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,1024}',data['code'])):
        raise ProviderError('invalid_request')
    for name in ('operation_id','tab_id'):
        if name in data and (not isinstance(data[name],str) or not SHORT_ID.fullmatch(data[name])):
            raise ProviderError('invalid_request')
    if action=='reconcile' and (not isinstance(data['run_id'],str) or not SHORT_ID.fullmatch(data['run_id'])
            or type(data['inference_position']) is not int or not 0<=data['inference_position']<8):
        raise ProviderError('invalid_request')


    for name in ('connection_id','resume_connection_id','catalogue_revision'):
        if name in data and (not isinstance(data[name],str) or not LONG_ID.fullmatch(data[name])):
            raise ProviderError('invalid_request')
    if action=='models' and (not isinstance(data['search'],str) or len(data['search'])>100
            or data['cursor'] is not None and (not isinstance(data['cursor'],str) or not LONG_ID.fullmatch(data['cursor']))):
        raise ProviderError('invalid_request')
    if action == "models":
        if "tools_only" in data and type(data["tools_only"]) is not bool:
            raise ProviderError("invalid_request")
        if not isinstance(data.get("sort", "available"), str) or data.get("sort", "available") not in {"available", "pricing-low-to-high", "pricing-high-to-low", "most-popular", "intelligence-high-to-low"}:
            raise ProviderError("invalid_request")
        for field in ("max_input_price", "max_output_price"):
            if data.get(field) is not None:
                try:
                    price(data[field])
                except ProviderError:
                    raise ProviderError("invalid_request") from None
    if action=='select':
        model_id(data['model_id'])
        if data['profile'] not in ('planner','structured_review','youtube_video') or data['max_run_cost_usd'] not in ('0','0.25','1.00'):
            raise ProviderError('invalid_request')
    if action=='connect' and data.get('credential_transport') not in (None,'handle-v1'):
        raise ProviderError('invalid_request')


def parse_command(raw):
    def pairs(items):
        result={}
        for k,v in items:
            if k in result:
                raise ProviderError('invalid_request')
            result[k]=v
        return result
    try:
        value=json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if not isinstance(value,dict):
            raise ValueError()
        return value
    except (ValueError,TypeError,UnicodeError,RecursionError):
        raise ProviderError('invalid_request') from None


class ProviderSessions:
    def __init__(self,path,*,metadata=None,profiles=(),clock=time, cache: CatalogueState, access_reader, route_selector=None,
                 credential_store: ProviderCredentialStore | None = None, authorization: ProviderAuthorization | None = None, authorization_attempts: ProviderAuthorizationState, draft_storage: CampaignDraftStorage | None = None):
        self.path=Path(path);self.metadata=metadata;self.profiles=tuple(profiles);self.clock=clock
        self.route_selector = route_selector
        self.cache = cache
        self.access_reader = access_reader
        self.credential_store = credential_store
        self.draft_storage = draft_storage
        self.authorization = authorization
        self.authorizations = authorization_attempts

    def _requests(self, context):
        c=context.native
        return tuple(AccessRequest(context.actor_id,c.scope.client_id,c.scope.brand_id,c.workspace_id,c.installation_id,
                                   capability,context.campaign_id) for capability in ('youtube:campaign.read','youtube:agent.run'))

    def _authorize(self, context, access):
        context.local_validate()
        if context.expires_at<=self.clock() or not hasattr(access,'permit'):
            raise ProviderError('authority_unavailable')
        permits=tuple(access.permit(r,command=context.command,session_digest=context.session_digest,
                      expires_at=context.expires_at,path=self.path) for r in self._requests(context))
        with closing(sqlite3.connect(self.path)) as db:
            self._check(db,context,access,permits)
        return permits

    def _check(self,db,context,access,permits):
        context.local_validate()
        if context.expires_at<=self.clock():
            raise ProviderError('authority_unavailable')
        records = self.access_reader(db)
        for request,permit in zip(self._requests(context),permits,strict=True):
            access.validate_permit(records,permit,request,context.command,context.session_digest)
        if any(access.monotonic()>=p.valid_until or access.clock()>=p.wall_expires_at for p in permits):
            raise ProviderError('authority_unavailable')

    def _identity(self, context):
        n=context.native
        return (context.actor_id,context.session_digest,n.scope.client_id,n.scope.brand_id,n.workspace_id,n.installation_id,context.campaign_id)

    def _row(self,db,ident):
        return db.execute('''SELECT id,actor_id,session_digest,client_id,brand_id,workspace_id,installation_id,campaign_id,
            tab_id,operation_id,salt,key_verifier,created_at,expires_at,revoked_at FROM provider_connections WHERE id=?''',(ident,)).fetchone()

    def _owned(self,db,ident,tab,context,credential=None,*,active=True):
        row=self._row(db,ident)
        if row is None or tuple(row[1:8])!=self._identity(context) or row[8]!=tab:
            raise ProviderError('credential_mismatch')
        if active and context.credential_connection_id is not None and ident != context.credential_connection_id:
            raise ProviderError('credential_mismatch')
        if credential is not None:
            verifier=hashlib.sha256(bytes.fromhex(row[10])+credential.key.encode()).hexdigest()
            if not hmac.compare_digest(row[11],verifier):
                self.cache.invalidate(ident)
                raise ProviderError('credential_mismatch')
        if active and (row[14] is not None or row[13]<=self.clock()):
            self.cache.invalidate(ident)
            raise ProviderError('connection_expired')
        return row

    def _safe(self,value,credential):
        """Check bounded structured data and JSON embedded in strings before sinks.

        Structural nesting and embedded JSON decoding have separate bounds. A
        tool-arguments string sits deep in a completion, but still needs its own
        decoding checks. Reaching either bound fails closed rather than declaring
        the unexamined content safe.
        """
        pending=[(value,0,0)];nodes=0;characters=0
        while pending:
            current,depth,decodings=pending.pop();nodes+=1
            if depth>64 or nodes>100_000:
                raise ProviderError('catalogue_unavailable')
            if isinstance(current,str):
                characters+=len(current)
                if characters>8_000_000 or credential.key in current:
                    raise ProviderError('catalogue_unavailable')
                if current.lstrip().startswith(('{','[','"')):
                    try: decoded=json.loads(current)
                    except (ValueError,TypeError): continue
                    except RecursionError:
                        raise ProviderError('catalogue_unavailable') from None
                    if decoded!=current:
                        if decodings>=8: raise ProviderError('catalogue_unavailable')
                        pending.append((decoded,depth+1,decodings+1))
            elif isinstance(current,dict):
                pending.extend((item,depth+1,decodings) for pair in current.items() for item in pair)
            elif isinstance(current,(list,tuple)):
                pending.extend((item,depth+1,decodings) for item in current)
        return value

    def credential_scope(self, context):
        return CredentialScope(*self._identity(context))

    def resolve_credential(self, key_values, context, handle_values=()):
        if handle_values:
            if key_values or len(handle_values) != 1:
                raise ProviderError('invalid_request')
            if self.credential_store is None:
                raise ProviderError('waiting_for_credentials')
            lease = self.credential_store.get(self.credential_scope(context), handle_values[0])
            return lease.credential, replace(context, credential_connection_id=lease.connection_id)
        return ForegroundCredential.from_values(key_values, required=False), context

    def command(self,action,data,key_values,context,access,*,handle_values=(),callback_url=None):
        validate_fields(action,data)
        if action in ('authorize','exchange','cancel'):
            if key_values or handle_values:
                raise ProviderError('invalid_request')
            return self.authorization_command(action,data,context,access,callback_url)
        if action == 'connect':
            self.authorizations.cancel(self._identity(context),data['tab_id'])
        if action == 'disconnect':
            self.authorizations.cancel_tab(context.session_digest,data['tab_id'])
        if action=='disconnect' and (key_values or handle_values):
            raise ProviderError('invalid_request')
        credential,context=self.resolve_credential(key_values,context,handle_values)
        if action=='disconnect' and credential is not None:
            raise ProviderError('invalid_request')
        if action!='disconnect' and credential is None:
            raise ProviderError('waiting_for_credentials')
        if action=='connect' and handle_values:
            raise ProviderError('invalid_request')
        if data.get('credential_transport') == 'handle-v1' and self.credential_store is None:
            raise ProviderError('route_unqualified')
        try:
            if action=='disconnect':
                return self.disconnect(data,context)
            if action=='reconcile':
                from .foreground_inference import ForegroundInference
                foreground=ForegroundInference(self,context,access,key_values,handle_values=handle_values)
                try: return foreground.reconcile(data)
                finally: foreground.close()
            permits=self._authorize(context,access)
            if self.metadata is None and action!='status':
                raise ProviderError('catalogue_unavailable')
            result=getattr(self,action)(data,credential,context,access,permits)
            if action=='connect' and data.get('credential_transport')=='handle-v1':
                handle=self.credential_store.put(self.credential_scope(context),
                    CredentialLease(credential,result['connection_id'],result['expires_at']))
                result={**result,'credential_transport':'handle-v1','credential_handle':handle}
            return self._safe(result,credential)
        except AccessUnavailable:
            raise ProviderError('authority_unavailable') from None
        except PermissionError:
            raise ProviderError('access_denied') from None

    def discard_authorization_connection(self, connection, context, tab):
        # Revocation only: a lost/cancelled completion must not retain a usable lease.
        with closing(sqlite3.connect(self.path)) as db, db:
            row = self._row(db,connection)
            if row is not None and tuple(row[1:8]) == self._identity(context) and row[8] == tab:
                db.execute('UPDATE provider_connections SET revoked_at=COALESCE(revoked_at,?) WHERE id=?',(self.clock(),connection))
        self.cache.invalidate(connection)
        self.credential_store.revoke(self.credential_scope(context),connection)

    def authorization_store(self):
        if self.draft_storage is None: raise ProviderError('authority_unavailable')
        with self.draft_storage.read() as records:
            return records.command_store_identity()

    def authorization_command(self, action, data, context, access, callback):
        owner = self._identity(context)
        context.local_validate()
        if action == 'cancel':
            with self.authorizations.lock:
                self.authorizations.cancel(owner, data['tab_id'], data['state'])
                a = self.authorizations.entries.get(data['state'])
                connection = a.connection_id if a is not None and a.owner == owner and a.tab == data['tab_id'] else None
            if connection: self.discard_authorization_connection(connection,context,data['tab_id'])
            return {'cancelled': True}
        permits = self._authorize(context, access)
        if self.authorization is None or self.credential_store is None or self.metadata is None:
            raise ProviderError('route_unqualified')
        # The durable store identity also fences a restored/replaced database at the same path.
        store = self.authorization_store()
        if action == 'authorize':
            validate_callback(callback)
            with self.authorizations.lock:
                previous = [prior.connection_id for prior in self.authorizations.entries.values()
                    if prior.owner == owner and prior.tab == data['tab_id'] and prior.operation != data['operation_id'] and prior.connection_id]
                result = authorization_request(self.authorizations.begin(owner,data,callback,store,context.expires_at))
            for connection in previous: self.discard_authorization_connection(connection,context,data['tab_id'])
            return result
        attempts = self.authorizations
        with attempts.lock:
            a = attempts.owned(owner,data['tab_id'],data['state'],store)
            if a.phase != 'pending':
                raise ProviderError('authorization_expired')
            a.phase = 'exchanging'
            verifier = a.verifier
        original_validate = context.local_validate
        def validate():
            original_validate()
            current_store = self.authorization_store()
            with attempts.lock:
                attempts.owned(owner,data['tab_id'],data['state'],current_store)
                if a.phase != 'exchanging':
                    raise ProviderError('authorization_expired')
        guarded = replace(context,local_validate=validate)
        result = None
        try:
            validate()
            credential = self.authorization.exchange(data['code'],verifier)
            validate()
            permits = self._authorize(guarded, access)
            connect_data = {'operation_id':a.operation,'tab_id':a.tab,'credential_transport':'handle-v1'}
            result = self.connect(connect_data,credential,guarded,access,permits)
            validate()
            with attempts.lock:
                attempts.owned(owner,data['tab_id'],data['state'],store)
                if a.phase != 'exchanging': raise ProviderError('authorization_expired')
                handle = self.credential_store.put(self.credential_scope(guarded),
                    CredentialLease(credential,result['connection_id'],result['expires_at']))
                a.phase='used'; a.verifier=''; a.connection_id=result['connection_id']
                return {**result,'credential_transport':'handle-v1','credential_handle':handle}
        except BaseException:
            if result is not None:
                self.discard_authorization_connection(result['connection_id'],context,a.tab)
            raise
        finally:
            with attempts.lock:
                a.verifier=''
                if a.phase=='exchanging': a.phase='failed'

    def connect(self,data,credential,context,access,permits):
        request_hash=fingerprint(data)
        with closing(sqlite3.connect(self.path)) as db:
            existing=db.execute('SELECT connection_id,request_hash FROM provider_connection_operations WHERE session_digest=? AND operation_id=?',
                                (context.session_digest,data['operation_id'])).fetchone()
            ident=data.get('resume_connection_id')
            if existing:
                if existing[1]!=request_hash:
                    raise ProviderError('operation_conflict')
                ident=existing[0]
            if ident:
                self._owned(db,ident,data['tab_id'],context,credential)
        self.metadata.validate_key(credential)
        permits=self._authorize(context,access)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('BEGIN IMMEDIATE');self._check(db,context,access,permits)
            existing=db.execute('SELECT connection_id,request_hash FROM provider_connection_operations WHERE session_digest=? AND operation_id=?',
                                (context.session_digest,data['operation_id'])).fetchone()
            if existing:
                if existing[1]!=request_hash:
                    raise ProviderError('operation_conflict')
                ident=existing[0]
            if ident:
                row=self._owned(db,ident,data['tab_id'],context,credential)
                if not existing:
                    db.execute('INSERT INTO provider_connection_operations VALUES(?,?,?,?)',
                               (context.session_digest,data['operation_id'],ident,request_hash))
                return {'schema_version':1,'connection_id':row[0],'expires_at':row[13],'state':'connected'}
            now=self.clock();salt=secrets.token_bytes(32);ident=secrets.token_hex(32)
            expiry=min(context.expires_at,now+3600)
            verifier=hashlib.sha256(salt+credential.key.encode()).hexdigest()
            db.execute('INSERT INTO provider_connections VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)',
                       (ident,*self._identity(context),data['tab_id'],data['operation_id'],salt.hex(),verifier,now,expiry))
            db.execute('INSERT INTO provider_connection_operations VALUES(?,?,?,?)',
                       (context.session_digest,data['operation_id'],ident,request_hash))
        return {'schema_version':1,'connection_id':ident,'expires_at':expiry,'state':'connected'}

    def status(self,data,credential,context,access,permits):
        with closing(sqlite3.connect(self.path)) as db:
            self._check(db,context,access,permits)
            row=self._owned(db,data['connection_id'],data['tab_id'],context,credential)
            selected=db.execute("SELECT snapshot FROM provider_selections WHERE connection_id=? AND json_extract(snapshot,'$.profile')='planner' ORDER BY rowid DESC LIMIT 1",(row[0],)).fetchone()
        return {'schema_version':1,'connection_id':row[0],'expires_at':row[13],'state':'connected',
            'selection':json.loads(selected[0]) if selected else None}

    def models(self,data,credential,context,access,permits):
        ident=data['connection_id']
        with closing(sqlite3.connect(self.path)) as db:
            row=self._owned(db,ident,data['tab_id'],context,credential)
        sort = data.get("sort", "available")
        entry=self.cache.get(ident,self.clock())
        if entry is not None and (entry.get("route_policy") != ("live-v2" if self.route_selector is not None else "profiles-v1")
                or entry.get("sort", "available") != sort
                or data.get("tools_only") and any("supports_tools" not in row for row in entry["models"])):
            entry = None
        if entry is None:
            if data['cursor'] is not None:
                raise ProviderError('selection_stale')
            self.cache.begin(ident)
            try:
                self.metadata.validate_key(credential)
                raw = self.metadata.models(credential, sort=sort) if sort != "available" else self.metadata.models(credential)
                rows=self._safe(normalize(raw,self.profiles,now=self.clock(),live_routes=self.route_selector is not None),credential)
                visible_ids = {row["id"] for row in rows}
                provider_order = [row["id"] for row in raw
                                  if isinstance(row.get("id"), str) and row["id"] in visible_ids]
                now=self.clock()
                entry={'route_policy': 'live-v2' if self.route_selector is not None else 'profiles-v1', 'sort': sort, 'provider_order': provider_order, 'models':rows,'observed_at':now,'expires_at':min(now+300,row[13]),
                       'catalogue_revision':fingerprint({'connection':ident,'models':rows,'observed_at':now,'sort':sort}),'cursors':{}}
                permits=self._authorize(context,access)
                with closing(sqlite3.connect(self.path)) as db:
                    self._check(db,context,access,permits);self._owned(db,ident,data['tab_id'],context,credential)
                self.cache.finish(ident,entry)
            except BaseException:
                self.cache.finish(ident);raise
        # A cache hit still got fresh authority and local ownership/key proof above.
        with closing(sqlite3.connect(self.path)) as db:
            self._check(db,context,access,permits);self._owned(db,ident,data['tab_id'],context,credential)
        rows,cursor=self.cache.page(entry,data['search'],data['cursor'], tools_only=data.get("tools_only", False),
                                   max_input_price=data.get("max_input_price"), max_output_price=data.get("max_output_price"),
                                   sort=sort)
        return self._safe({'schema_version':1,'catalogue_revision':entry['catalogue_revision'],
            'observed_at':entry['observed_at'],'expires_at':entry['expires_at'],'route_check_available':self.route_selector is not None,'models':rows,'next_cursor':cursor},credential)

    def select_route(self, credential, model, task, *, previous=None):
        if task=='youtube_video':
            from .application.youtube_video_policy import select_video_endpoint
            return select_video_endpoint(model,self.metadata.endpoints(credential,model),self.clock(),previous=previous)
        if self.route_selector is not None:
            return self.route_selector(credential,model,task,now=self.clock(),previous=previous)
        return select_endpoint(model,task,self.metadata.endpoints(credential,model),self.profiles,self.clock())

    def select(self,data,credential,context,access,permits):
        ident=data['connection_id'];request_hash=fingerprint(data)
        with closing(sqlite3.connect(self.path)) as db:
            self._owned(db,ident,data['tab_id'],context,credential)
            existing=db.execute('SELECT request_hash,snapshot FROM provider_selections WHERE connection_id=? AND operation_id=?',
                                (ident,data['operation_id'])).fetchone()
        if existing and existing[0]!=request_hash:
            raise ProviderError('operation_conflict')
        entry=self.cache.get(ident,self.clock())
        if not existing and (entry is None or entry['catalogue_revision']!=data['catalogue_revision']
                or not any(r['id']==data['model_id'] for r in entry['models'])):
            raise ProviderError('selection_stale')
        # An admitted operation is durable, but neither its former cache entry nor
        # its old compatibility result supplies current selection authority.
        # Share /models' foreground gate; never queue a credential-bearing worker.
        self.cache.begin(ident)
        try:
            self.metadata.validate_key(credential)
            current_models=self.metadata.models(credential)
            current_rows=self._safe(normalize(current_models,self.profiles,now=self.clock(),live_routes=self.route_selector is not None),credential)
            current=next((row for row in current_rows if row['id']==data['model_id']),None)
            raw=next((row for row in current_models if row.get('id')==data['model_id']),None)
            if current is None or current['state']=='blocked' or raw is None or not compatible_model(raw,data['profile']):
                self.cache.invalidate(ident)
                raise ProviderError(current['reason_codes'][0] if current and current['state']=='blocked' and self.route_selector is not None else 'route_unqualified')
            cached=next((row for row in entry['models'] if row['id']==data['model_id']),None) if entry else None
            if entry is not None and current!=cached:
                self.cache.invalidate(ident)
                if not existing:
                    raise ProviderError('selection_stale')
        finally:
            self.cache.finish(ident)
        try:
            selected=self.select_route(credential,data['model_id'],data['profile'],previous=json.loads(existing[1]) if existing else None)
            selected=scene_image_settings(raw, selected, previous=json.loads(existing[1]) if existing else None)
        except ProviderError as error:
            if error.code=='route_unqualified':self.cache.invalidate(ident)
            raise
        maximum=maximum_cost(selected)
        if maximum>price(data['max_run_cost_usd']):
            raise ProviderError('budget_exhausted')
        selected.update(connection_id=ident,max_run_cost_usd=data['max_run_cost_usd'],catalogue_revision=data['catalogue_revision'])
        self._safe(selected,credential)
        if existing:
            old=json.loads(existing[1])
            if {k:v for k,v in old.items() if k!='selection_id'}!=selected:
                self.cache.invalidate(ident)
                raise ProviderError('selection_stale')
        permits=self._authorize(context,access)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('BEGIN IMMEDIATE');self._check(db,context,access,permits)
            self._owned(db,ident,data['tab_id'],context,credential)
            found=db.execute('SELECT request_hash,snapshot FROM provider_selections WHERE connection_id=? AND operation_id=?',
                             (ident,data['operation_id'])).fetchone()
            if selected['charging_profile_expires_at']<=self.clock():
                self.cache.invalidate(ident)
                raise ProviderError('route_unqualified')
            if found:
                if found[0]!=request_hash:
                    raise ProviderError('operation_conflict')
                saved=json.loads(found[1])
                if {k:v for k,v in saved.items() if k!='selection_id'}!=selected:
                    self.cache.invalidate(ident)
                    raise ProviderError('selection_stale')
                return saved
            if existing:
                raise ProviderError('operation_conflict')
            if entry is None or entry['expires_at']<=self.clock():
                raise ProviderError('selection_stale')
            selected={'selection_id':secrets.token_hex(32),**selected}
            db.execute('INSERT INTO provider_selections VALUES(?,?,?,?,?,?)',
                (selected['selection_id'],ident,data['operation_id'],request_hash,json.dumps(selected,sort_keys=True),self.clock()))
        return selected

    def disconnect(self,data,context):
        # No access/provider client: local session proof can only revoke its original connection.
        context.local_validate()
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('BEGIN IMMEDIATE')
            row=self._row(db,data['connection_id'])
            if row is None or row[2]!=context.session_digest or row[8]!=data['tab_id']:
                raise ProviderError('credential_mismatch')
            context.local_validate()
            db.execute('UPDATE provider_connections SET revoked_at=COALESCE(revoked_at,?) WHERE id=?',(self.clock(),row[0]))
        self.cache.invalidate(data['connection_id'])
        if self.credential_store:
            self.credential_store.revoke(CredentialScope(*row[1:8]),data['connection_id'])
        return {'disconnected':True}
