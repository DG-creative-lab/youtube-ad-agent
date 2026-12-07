"""Admitted read capabilities and bounded ephemeral API data; no payload on disk."""
from collections import OrderedDict
from copy import deepcopy
import json
from threading import RLock, Timer

from campaign_agent.ports.live_metadata import MetadataAccessError
from campaign_agent.ports.video_metadata import MetadataUnavailable
from .video_metadata import YouTubeMetadata, MemoryMetadataCache


class _BoundCache:
    def __init__(self, lookup):
        self.lookup = lookup

    def get(self, scope, source, key, now):
        if scope != self.lookup.capture.scope or source != 'youtube_api':
            raise MetadataAccessError('authorization_changed')
        self.lookup.check()
        self.lookup.validate()
        with self.lookup.runtime.lock:
            self.lookup._valid_slot()
            return self.lookup.runtime.cache.get(self.lookup.partition,source,key,now)

    def put(self, scope, source, key, value):
        if scope != self.lookup.capture.scope or source != 'youtube_api':
            raise MetadataAccessError('authorization_changed')
        self.lookup.check()
        self.lookup.validate()
        with self.lookup.runtime.lock:
            self.lookup._valid_slot()
            self.lookup.runtime.cache.put(self.lookup.partition,source,key,value)


class _BoundMetadata:
    source_kind = 'youtube_api'
    source_reference = 'YouTube Data API v3; public metadata, display only'

    def __init__(self, lookup):
        self.lookup = lookup

    def fetch(self, resource, parameters, *, timeout):
        lookup, runtime = self.lookup, self.lookup.runtime
        started = runtime.timer()
        lookup.check()
        lookup.validate()
        value, key = runtime.access.require(lookup.campaign,lookup.capture.authorization)
        if resource=='search' and not value.get('max_searches_24h',0):
            raise MetadataAccessError('search_not_authorized')
        try:
            runtime.ledger.reserve(lookup.capture,value['project_reference'],value['max_units_24h'],value['max_requests'],runtime.clock(),
                bucket='search' if resource=='search' else 'metadata',search_total=value.get('max_searches_24h',0))
        except MetadataAccessError as error:
            if error.code == 'quota_exhausted':
                raise MetadataUnavailable('quota_exhausted') from None
            raise
        # Never refund a request whose dispatch/crediting may be unknown.
        runtime.access.require(lookup.campaign,lookup.capture.authorization)
        remaining = timeout - (runtime.timer()-started)
        if remaining <= 0:
            raise MetadataUnavailable('time_limit')
        response = YouTubeMetadata(key,transport=runtime.transport).fetch(resource,parameters,timeout=remaining)
        lookup.check()
        lookup.validate()
        if key in json.dumps(response,ensure_ascii=False):
            raise MetadataUnavailable('invalid_response')
        return response


class BoundMetadataLookup:
    def __init__(self, runtime, capture, campaign, check):
        self.runtime, self.capture, self.campaign, self.check = runtime, capture, campaign, check
        self.partition = capture.scope+':'+str(capture.generation)+':'+capture.authorization
        self.max_requests = runtime.access.value['max_requests']
        self.metadata, self.cache = _BoundMetadata(self), _BoundCache(self)

    def _valid_slot(self):
        if self.runtime.closed:
            raise MetadataAccessError('recovery_unavailable')
        if self.capture.scope in self.runtime.blocked:
            raise MetadataAccessError('metadata_forgotten')
        self.runtime.ledger.validate(self.capture)
        slot = self.runtime.slots.get((self.capture.scope,self.capture.operation))
        if slot is None or slot['capture'] != self.capture:
            raise MetadataAccessError('recovery_unavailable')
        if not slot['created'] <= self.runtime.clock() < slot['expires']:
            self.runtime.slots.pop((self.capture.scope,self.capture.operation),None)
            raise MetadataAccessError('metadata_expired')
        return slot

    def validate(self):
        self.runtime.access.require(self.campaign,self.capture.authorization)
        with self.runtime.lock:
            self._valid_slot()

    def received(self):
        self.check()
        self.validate()
        with self.runtime.lock:
            return deepcopy(self._valid_slot().get('result'))

    def receive(self, result):
        self.check()
        self.validate()
        if (result.get('source') != 'youtube_api'
                or any(x.get('source') != 'youtube_api' or x.get('fit') is not None or x.get('chapter_hints') for x in result.get('candidates',[]))):
            raise MetadataUnavailable('invalid_response')
        value, key = self.runtime.access.require(self.campaign,self.capture.authorization)
        if key in json.dumps(result,ensure_ascii=False) or len(json.dumps(result).encode()) > 1_000_000:
            raise MetadataUnavailable('invalid_response')
        result = deepcopy(result)
        result['usage']['request_attempts'] = result['usage']['requests']
        result['usage']['requests'] = result['usage']['quota_units'] = self.runtime.ledger.reserved(self.capture)
        result['ranking_policy'] = 'not_evaluated_source_policy'
        with self.runtime.lock:
            slot = self._valid_slot()
            if 'result' in slot:
                raise MetadataAccessError('operation_conflict')
            self.runtime.ledger.state(self.capture,'received')
            slot['result'] = result
            slot['expires'] = min(slot['expires'],result['metadata_expires_at'],value['expires_at'])
            slot['active'] = False

    def committed(self):
        # Native commit already happened. This phase must not reapply its old
        # expected-revision check or change the saved campaign's outcome.
        self.runtime.ledger.state(self.capture,'committed')

    def interrupted(self):
        with self.runtime.lock:
            slot = self.runtime.slots.get((self.capture.scope,self.capture.operation))
            if slot is not None and slot['capture'] == self.capture:
                slot['active'] = False


class MemoryLiveMetadataRuntime:
    def __init__(self, access, ledger, *, clock, timer, transport=None, maintenance=True, capacity=20):
        self.access, self.ledger, self.clock, self.timer, self.transport = access, ledger, clock, timer, transport
        self.cache = MemoryMetadataCache()
        self.slots, self.partitions, self.lock = OrderedDict(), {}, RLock()
        self.blocked = set()
        self.capacity, self.closed, self._timer = capacity, False, None
        if not 1 <= capacity <= 20:
            raise ValueError('Use at most 20 transient metadata captures.')
        if maintenance:
            self._schedule()

    def _schedule(self):
        with self.lock:
            if self.closed:
                return
            self._timer = Timer(30,self._maintain_and_schedule)
            self._timer.daemon = True
            self._timer.start()

    def _maintain_and_schedule(self):
        try:
            self.maintain()
        finally:
            self._schedule()

    def maintain(self):
        with self.lock:
            now = self.clock()
            try:
                # Scope/key rotation or expiry removes every copy held by this runtime.
                self.access.require(self.access.value['campaign_ids'][0],self.access.reference)
                for ident,slot in list(self.slots.items()):
                    if not slot['created'] <= now < slot['expires'] or self.ledger.generation(ident[0]) != slot['capture'].generation:
                        del self.slots[ident]
                for partition,(scope,generation) in list(self.partitions.items()):
                    if self.ledger.generation(scope) != generation:
                        self.cache.clear(partition)
                        del self.partitions[partition]
                self.cache.purge(now)
            except MetadataAccessError:
                self.slots.clear(); self.cache.clear(); self.partitions.clear()

    def capability(self, campaign):
        value = self.access.value
        result = {'source':'youtube_api','authorization':self.access.reference,'state':'available',
            'project_reference':value['project_reference'],'max_requests':value['max_requests'],
            'max_units_24h':value['max_units_24h'],'expires_at':value['expires_at'],
            'preferred':'youtube_api' if campaign in value['campaign_ids'] else 'authored_fixture'}
        result['search_enabled']=bool(value.get('max_searches_24h',0))
        try:
            self.access.require(campaign,self.access.reference)
            result['remaining_units'] = self.ledger.remaining(value['project_reference'],value['max_units_24h'],self.clock())
            if result['search_enabled']:
                result['remaining_searches']=self.ledger.remaining_searches(value['project_reference'],value['max_searches_24h'],self.clock())
        except MetadataAccessError as error:
            result.update(state='unavailable',reason=error.code)
        return result

    def open(self, scope, campaign, operation, digest, authorization, check):
        check()
        value,_ = self.access.require(campaign,authorization)
        with self.lock:
            if self.closed:
                raise MetadataAccessError('recovery_unavailable')
            if scope in self.blocked:
                raise MetadataAccessError('metadata_forgotten')
            capture,new = self.ledger.admit(scope,operation,digest,authorization,self.clock())
            ident = scope,operation
            if new:
                self.slots[ident] = {'capture':capture,'created':self.clock(),'expires':min(self.clock()+3600,value['expires_at']),'active':True}
                while len(self.slots) > self.capacity:
                    self.slots.popitem(last=False)
            else:
                slot = self.slots.get(ident)
                if slot is None:
                    raise MetadataAccessError('recovery_unavailable')
                if 'result' not in slot:
                    raise MetadataAccessError('operation_running' if slot.get('active') else 'recovery_unavailable')
            lookup = BoundMetadataLookup(self,capture,campaign,check)
            self.partitions[lookup.partition] = scope,capture.generation
            return lookup

    def read(self, scope, campaign, reference):
        ident = scope,reference.get('operation')
        with self.lock:
            self.cache.purge(self.clock())
            slot = self.slots.get(ident)
            try:
                self.access.require(campaign,reference.get('authorization'))
                if scope in self.blocked:
                    raise MetadataAccessError('metadata_forgotten')
                if self.ledger.generation(scope) != reference.get('generation'):
                    raise MetadataAccessError('metadata_forgotten')
                if slot is None:
                    return {'availability':'unavailable','reason':'expired_evicted_or_server_restarted'}
                capture = slot['capture']
                if (capture.capture_id != reference.get('capture_id') or capture.authorization != reference.get('authorization')
                        or capture.generation != reference.get('generation')):
                    raise MetadataAccessError('recovery_unavailable')
                self.ledger.validate(capture)
                if not slot['created'] <= self.clock() < slot['expires']:
                    del self.slots[ident]
                    return {'availability':'expired','reason':'metadata_expired'}
                if 'result' not in slot:
                    return {'availability':'unavailable','reason':'operation_running'}
                return {'availability':'available','result':deepcopy(slot['result'])}
            except MetadataAccessError as error:
                self.slots.pop(ident,None)
                return {'availability':'deleted' if error.code == 'metadata_forgotten' else 'unavailable','reason':error.code}

    def forget(self, scope, operation, digest):
        with self.lock:
            try:
                generation = self.ledger.forget(scope,operation,digest)
            except MetadataAccessError as error:
                if error.code != 'quota_unavailable':
                    raise
                self.blocked.add(scope)
                for ident in list(self.slots):
                    if ident[0] == scope:
                        del self.slots[ident]
                for partition,(owner,_) in list(self.partitions.items()):
                    if owner == scope:
                        self.cache.clear(partition)
                        del self.partitions[partition]
                raise
            for ident,slot in list(self.slots.items()):
                if ident[0] == scope and slot['capture'].generation < generation:
                    del self.slots[ident]
            for partition,(owner,old) in list(self.partitions.items()):
                if owner == scope and old < generation:
                    self.cache.clear(partition)
                    del self.partitions[partition]

    def close(self):
        with self.lock:
            self.closed = True
            if self._timer is not None:
                self._timer.cancel()
            self.slots.clear(); self.cache.clear(); self.partitions.clear()
