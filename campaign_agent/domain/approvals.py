"""Versioned package approval facts; snapshots remain historical evidence."""
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import re

from .errors import PackageConflict

POLICY = 'campaign-package-approval/v2'
VALIDITY_SECONDS = 7 * 24 * 60 * 60


@dataclass(frozen=True)
class ApprovalGrant:
    id: str
    previous_id: str
    policy: str
    actor_id: str
    approved_at: float
    expires_at: float
    authority: str
    snapshot: str


@dataclass(frozen=True)
class ApprovalRevocation:
    approval_id: str
    actor_id: str
    revoked_at: float
    reason: str


def identity(value):
    if not isinstance(value, str) or re.fullmatch('[0-9a-f]{32}', value) is None:
        raise ValueError('Use an exact approval or operation identity.')
    return value


def clock_value(value):
    if type(value) not in (float, int) or not 0 <= value < 2**53:
        raise PackageConflict('A current approval clock is required.')
    return value


def metadata(grant):
    return {'actor_id': grant.actor_id,
            'approved_at': datetime.fromtimestamp(grant.approved_at, timezone.utc).isoformat(),
            'id': grant.id, 'policy': grant.policy,
            'expires_at': datetime.fromtimestamp(grant.expires_at, timezone.utc).isoformat()}


def status(grants, revoked, *, now, authority, legacy):
    if not grants:
        return 'legacy_review_required' if legacy else 'not_approved'
    grant = grants[-1]
    if grant.policy != POLICY or grant.expires_at - grant.approved_at != VALIDITY_SECONDS:
        return 'unsupported_policy'
    if grant.id in {r.approval_id for r in revoked}:
        return 'revoked'
    if now < grant.approved_at or now >= grant.expires_at:
        return 'expired'
    if authority is None:
        return 'authority_unavailable'
    if grant.authority != authority:
        return 'authority_changed'
    return 'approved'


def revocation_metadata(record):
    return asdict(record)
