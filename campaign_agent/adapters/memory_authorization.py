"""Bounded process-memory authorization state; never persist codes, verifiers or keys."""
from threading import RLock
import secrets
import base64
import hashlib
from campaign_agent.ports.inference import ProviderError
from campaign_agent.ports.provider_authorization import AuthorizationAttempt


class MemoryAuthorizationAttempts:
    def __init__(self, clock, limit=32):
        self.clock, self.limit, self.entries, self.lock = clock, limit, {}, RLock()

    def begin(self, owner, data, callback, store, expiry):
        with self.lock:
            self.entries = {k: a for k, a in self.entries.items() if a.expires > self.clock()}
            for a in self.entries.values():
                if a.owner == owner and a.tab == data['tab_id'] and a.operation == data['operation_id']:
                    if a.callback != callback or a.store != store or a.phase != 'pending':
                        raise ProviderError('authorization_expired')
                    return a
            # A new operation supersedes pending work from this tab, including an exchange in flight.
            self.cancel(owner, data['tab_id'])
            if len(self.entries) >= self.limit:
                raise ProviderError('admission_busy')
            verifier = secrets.token_urlsafe(48)
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
            a = AuthorizationAttempt(owner, data['tab_id'], data['operation_id'], callback, store,
                min(expiry, self.clock()+300), secrets.token_hex(32), verifier, challenge)
            self.entries[a.state] = a
            return a

    def owned(self, owner, tab, state, store=None):
        a = self.entries.get(state)
        if (a is None or a.owner != owner or a.tab != tab or a.expires <= self.clock()
                or a.phase not in ('pending', 'exchanging') or store is not None and a.store != store):
            raise ProviderError('authorization_expired')
        return a

    def cancel(self, owner, tab, state=None):
        with self.lock:
            for a in self.entries.values():
                if a.owner == owner and a.tab == tab and (state is None or state == a.state):
                    a.phase = 'cancelled'; a.verifier = ''

    def cancel_tab(self, digest, tab):
        with self.lock:
            for a in self.entries.values():
                if a.owner[1] == digest and a.tab == tab:
                    a.phase = 'cancelled'; a.verifier = ''

    def cancel_session(self, digest):
        with self.lock:
            for a in self.entries.values():
                if a.owner[1] == digest:
                    a.phase = 'cancelled'; a.verifier = ''
