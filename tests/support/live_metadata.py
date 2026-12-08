"""Private configured metadata fixture. All API responses and credentials are authored."""
import io
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from campaign_agent.bootstrap.live_metadata import initialize_metadata_ledger, create_live_metadata

CHANNEL = 'UC'+'B'*22
KEY = 'AIza'+'a'*35
TITLE = 'API_CANARY_TITLE_NEVER_IN_DB'
DESCRIPTION = 'API_CANARY_DESCRIPTION_NEVER_IN_DB\n0:32 Narration timing'
DISCOVERED = 'apiFound001'
REQUEST = 'Shortlist https://youtu.be/userVideo01 @public-example'


class LiveMetadataFixture:
    def __init__(self, root, drafts, campaigns, now):
        self.root, self.drafts, self.now = Path(root), drafts, now
        self.config_path, self.key_path, self.ledger_path = self.root/'metadata-config.json',self.root/'metadata-key.json',self.root/'metadata-ledger.sqlite3'
        self.key_path.write_text(json.dumps({'key':KEY}));self.key_path.chmod(0o600)
        self.config = dict(schema='youtube-metadata-access/v1',project_reference='authored-api-project',
            source_store_id=drafts.command_store(),campaign_ids=campaigns,issued_at=now(),expires_at=now()+7200,
            max_requests=12,max_units_24h=12,key_file=str(self.key_path),ledger_file=str(self.ledger_path),ledger_identity=uuid4().hex)
        self.write()
        self.calls=[];self.title=TITLE;self.hook=None
        initialize_metadata_ledger(drafts,self.config_path,clock=now)

    def write(self):
        self.config_path.write_text(json.dumps(self.config))

    def transport(self, request, *, timeout):
        assert request.get_header('X-goog-api-key')==KEY
        assert 0 < timeout <= 10
        url=urlsplit(request.full_url)
        assert url.netloc=='www.googleapis.com'
        parameters={k:v[0] for k,v in parse_qs(url.query).items()}
        resource=url.path.rsplit('/',1)[1]
        self.calls.append((resource,parameters))
        if self.hook:self.hook(resource)
        if resource=='search':
            body={'items':[{'id':{'videoId':DISCOVERED}},{'id':{'videoId':'secondApi01'}}]}
        elif resource=='channels':
            body={'items':[{'id':CHANNEL,'contentDetails':{'relatedPlaylists':{'uploads':'UU'+'B'*22}}}]}
        elif resource=='playlistItems':
            body={'items':[{'contentDetails':{'videoId':DISCOVERED}}]}
        else:
            body={'items':[{'id':ident,'snippet':{'title':self.title,'description':DESCRIPTION,
                'channelId':CHANNEL,'channelTitle':'API_CANARY_CHANNEL_NEVER_IN_DB','publishedAt':'2026-01-01T00:00:00Z'},
                'contentDetails':{'duration':'PT2M'},'status':{'privacyStatus':'public'}} for ident in parameters['id'].split(',')]}
        return io.BytesIO(json.dumps(body).encode())

    def source(self, **options):
        return create_live_metadata(self.drafts,self.config_path,clock=self.now,transport=self.transport,maintenance=False,**options)
