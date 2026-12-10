"""Request-local proof resolved from a bounded, scoped server credential handle."""
from dataclasses import dataclass, field
from typing import Protocol, NamedTuple
from .inference import ForegroundCredential


class CredentialScope(NamedTuple):
    actor_id: str
    session_digest: str
    client_id: str
    brand_id: str
    workspace_id: str
    installation_id: str
    campaign_id: str


@dataclass(frozen=True)
class CredentialLease:
    credential: ForegroundCredential = field(repr=False)
    connection_id: str
    expires_at: float


class ProviderCredentialStore(Protocol):
    def put(self, scope: CredentialScope, lease: CredentialLease) -> str: ...
    def get(self, scope: CredentialScope, handle: str) -> CredentialLease: ...
    def revoke(self, scope: CredentialScope, connection_id: str) -> None: ...
    def revoke_session(self, session_digest: str) -> None: ...

