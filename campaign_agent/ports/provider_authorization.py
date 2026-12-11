"""User-delegated provider authorization; no model execution authority."""
from dataclasses import dataclass, field
from typing import ContextManager, Protocol
from .inference import ForegroundCredential


class ProviderAuthorization(Protocol):
    def exchange(self, code: str, verifier: str) -> ForegroundCredential: ...


@dataclass
class AuthorizationAttempt:
    owner: tuple
    tab: str
    operation: str
    callback: str
    store: str
    expires: float
    state: str = field(repr=False)
    verifier: str = field(repr=False)
    challenge: str
    phase: str = 'pending'
    connection_id: str | None = None


class ProviderAuthorizationState(Protocol):
    entries: dict[str, AuthorizationAttempt]
    lock: ContextManager
    def begin(self, owner: tuple, data: dict, callback: str, store: str, expiry: float) -> AuthorizationAttempt: ...
    def owned(self, owner: tuple, tab: str, state: str, store: str | None = None) -> AuthorizationAttempt: ...
    def cancel(self, owner: tuple, tab: str, state: str | None = None) -> None: ...
    def cancel_tab(self, digest: str, tab: str) -> None: ...
    def cancel_session(self, digest: str) -> None: ...
