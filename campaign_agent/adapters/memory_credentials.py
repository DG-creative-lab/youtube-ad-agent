"""Process-memory credentials only; no persistence, sliding expiry or logging."""
import re
import secrets
from threading import RLock
from time import time
from campaign_agent.ports.inference import ProviderError


class MemoryProviderCredentials:
    def __init__(self, *, clock=time, limit=32):
        self.clock, self.limit, self._entries, self._lock = clock, limit, {}, RLock()

    def _prune(self):
        for handle in [h for h, (_, lease) in self._entries.items() if lease.expires_at <= self.clock()]:
            del self._entries[handle]

    def put(self, scope, lease):
        with self._lock:
            self._prune()
            if lease.expires_at <= self.clock():
                raise ProviderError('connection_expired')
            for handle, (owner, existing) in self._entries.items():
                if owner == scope and existing.connection_id == lease.connection_id:
                    return handle  # Lost acknowledgements do not rotate or extend a lease.
            if len(self._entries) >= self.limit:
                raise ProviderError('admission_busy')
            handle = secrets.token_hex(32)
            self._entries[handle] = (scope, lease)
            return handle

    def get(self, scope, handle):
        with self._lock:
            previous = self._entries.get(handle) if isinstance(handle, str) else None
            self._prune()
            if previous is not None and previous[0] == scope and previous[1].expires_at <= self.clock():
                raise ProviderError('connection_expired')
            if not isinstance(handle, str) or not re.fullmatch('[0-9a-f]{64}', handle):
                raise ProviderError('credential_mismatch')
            value = self._entries.get(handle)
            if value is None or value[0] != scope:
                raise ProviderError('waiting_for_credentials')
            return value[1]

    def revoke(self, scope, connection_id):
        with self._lock:
            for handle in [h for h, (owner, lease) in self._entries.items()
                           if owner == scope and lease.connection_id == connection_id]:
                del self._entries[handle]

    def revoke_session(self, session_digest):
        with self._lock:
            for handle in [h for h, (scope, _) in self._entries.items() if scope.session_digest == session_digest]:
                del self._entries[handle]
