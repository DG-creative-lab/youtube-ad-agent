"""Explicit local demo access; never a hosted authentication fallback."""
import json
from hashlib import sha256
import os
from pathlib import Path
from stat import S_ISDIR, S_ISREG
from time import time, monotonic
from uuid import uuid4

from campaign_agent.domain.access_binding import CAPABILITIES, LOCAL_CONTEXT, LOCAL_OPERATOR, command_hash
from campaign_agent.ports.access import AccessUnavailable, CampaignAccessReader, CommandPermit
from .sqlite_access import SQLiteCampaignAccessStorage, validate_permit


class RestoreBoundApprovalAuthority:
    """Bind trusted approval authority to the existing verified restore marker."""
    def __init__(self, source, path):
        self.source = source.source if isinstance(source, RestoreBoundApprovalAuthority) else source
        self.marker = Path(path).resolve().parent / 'RESTORED'

    def approval_generation(self, context, campaign_id):
        generation = self.source.approval_generation(context, campaign_id)
        if not isinstance(generation, str) or not generation or len(generation) > 4000:
            raise AccessUnavailable('Current approval authority generation is unavailable.')
        data = b''
        try:
            fd = os.open(self.marker, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            pass
        except OSError:
            raise AccessUnavailable('Restore approval authority is unavailable.') from None
        else:
            try:
                info = os.fstat(fd)
                # On case-insensitive local filesystems a normal child folder
                # named "restored" is not the verified store's marker file.
                if not S_ISDIR(info.st_mode):
                    if not S_ISREG(info.st_mode) or not 0 < info.st_size <= 4096:
                        raise AccessUnavailable('Restore approval authority is unavailable.')
                    data = os.read(fd, 4097)
                    if len(data) != info.st_size:
                        raise AccessUnavailable('Restore approval authority changed.')
            except OSError:
                raise AccessUnavailable('Restore approval authority is unavailable.') from None
            finally:
                os.close(fd)
        return json.dumps([generation, sha256(data).hexdigest()])


class LocalDemoAccess:
    def __init__(self, *, clock=time, monotonic_clock=monotonic):
        self.clock, self.monotonic = clock, monotonic_clock

    def decide(self, request):
        expected = LOCAL_CONTEXT
        return "allow" if (
            (request.client_id, request.brand_id, request.workspace_id, request.installation_id) ==
            (expected.scope.client_id, expected.scope.brand_id, expected.workspace_id, expected.installation_id)
            and request.capability in CAPABILITIES
        ) else "deny"

    def approval_generation(self, context, campaign_id):
        if context != LOCAL_CONTEXT:
            raise PermissionError('Local approval authority is unavailable.')
        # This explicit demo policy has one fixed actor/capability set. It is
        # never used as a hosted identity or a fallback for supplied access.
        return 'local-demo-approval-authority/v1'

    def permit(self, request, *, command, session_digest, expires_at, path):
        if request.actor_id != LOCAL_OPERATOR.id or self.decide(request) != 'allow':
            raise PermissionError('Local command unavailable.')
        record = SQLiteCampaignAccessStorage(path).access_record(request.campaign_id)
        expected = (request.client_id, request.brand_id, request.workspace_id, request.installation_id)
        if record is None or record.owner != expected or expires_at <= self.clock():
            raise PermissionError('Local command unavailable.')
        expiry = min(expires_at, self.clock()+5)
        return CommandPermit(request, command_hash(command), session_digest, record.revision,
            command_hash(json.loads(record.snapshot)), uuid4().hex,
            self.monotonic()+max(0,expiry-self.clock()), expiry)

    def validate_permit(self, records: CampaignAccessReader, permit, request, command, session_digest):
        validate_permit(records, permit, request, command, session_digest,
                        clock=self.clock, monotonic_clock=self.monotonic)
