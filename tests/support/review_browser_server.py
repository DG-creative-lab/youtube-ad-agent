"""Authored browser fixture only: real HTTP commands/SQLite, no external providers."""
from contextlib import closing
from dataclasses import replace
from functools import partial
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from time import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT/'tests'))
from support.brief_provider import BriefProvider
from campaign_agent.bootstrap.local import create_local_planner
from campaign_agent.bootstrap.runtime import create_drafts, DEMO_MEDIA_DIR
from campaign_agent.bootstrap.runtime import create_provider_sessions
import scripts.placement_review as placement_review
from scripts.placement_review import build_handler

TOKEN = 'authored-browser-operator'
class ReviewServer(ThreadingHTTPServer):
    def finish_request(self, request, address):
        self.handler(request, address, self)

with TemporaryDirectory(prefix='campaign-review-browser-') as temp:
    server = ReviewServer(('127.0.0.1', int(sys.argv[1])), object)
    server.request_origin = server.viewer_origin = f'http://127.0.0.1:{server.server_port}'
    server.viewer_request = False
    server.offset = 0
    server.provider_offset = 0
    placement_review.time = lambda: time()+server.provider_offset
    server.sequence = 0
    def select_store():
        server.sequence += 1
        server.provider_offset = 0
        server.provider = BriefProvider()
        server.path = Path(temp)/f'store-{server.sequence}.sqlite3'
        drafts = create_drafts(server.path, False, media_dir=DEMO_MEDIA_DIR)
        drafts.save({'campaign_id':'tts-sample','revision':1,'placements':[
            {'id':'SAMPLE00001','title':'Video editing voice timing','creative':'video-editing','source':'synthetic'},
            {'id':'SAMPLE00002','title':'Audiobook character narration','creative':'audiobook','source':'synthetic'}]})
        base = build_handler(False, server.path, operator_token=TOKEN, media_dir=DEMO_MEDIA_DIR,
            runtime_factory=partial(create_local_planner, approval_clock=lambda: time()+server.offset),
            provider_metadata=server.provider.metadata,
            provider_profiles=tuple(replace(p,expires_at=time()+86400) for p in server.provider.metadata.profiles),
            provider_completion_transport=server.provider.transport,
            provider_sessions_factory=partial(create_provider_sessions,clock=lambda: time()+server.provider_offset))
        class Handler(base):
            def do_GET(self):
                if self.path=='/__test/ready':
                    self.send(200,{'ready':True});return
                if self.path=='/__test/state':
                    if not self.check_operator():return
                    with closing(sqlite3.connect(server.path)) as db:
                        data=json.loads(db.execute('SELECT snapshot FROM campaign_revisions ORDER BY revision DESC LIMIT 1').fetchone()[0])
                        counts={t:db.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in (
                            'campaign_intake_commands','campaign_learning_decisions','instruction_findings','instruction_test_evidence_snapshots','instruction_test_assignments','viewer_events','workspace_knowledge','workspace_knowledge_commands','campaign_revisions','campaign_edit_commands','package_approval_commands','package_approval_grants','package_approval_revocations','agent_runs')}
                    self.send(200,{'draft':data,'counts':counts,'provider_calls':len(server.provider.calls)});return
                super().do_GET()
            def do_POST(self):
                if self.path.startswith('/__test/'):
                    if not self.check_operator():return
                    if self.path in ('/__test/reset','/__test/swap'):
                        server.offset=0;select_store()
                    elif self.path=='/__test/learning':
                        sys.path.insert(0,str(ROOT/'tests'))
                        from test_instruction_tests import InstructionTestTests
                        fixture=InstructionTestTests()
                        fixture.fixture_media=DEMO_MEDIA_DIR
                        try:
                            fixture.setUp()
                            finding=fixture.save_reuse_finding()
                            fixture.fresh_brief()
                            with closing(sqlite3.connect(fixture.path)) as source, closing(sqlite3.connect(server.path)) as target:
                                source.backup(target)
                            self.send(200,{'finding_id':finding['id']});return
                        finally:fixture.doCleanups()
                    elif self.path=='/__test/expire':server.offset+=604801
                    elif self.path=='/__test/expire-provider':server.provider_offset+=3601
                    else:self.send(404,{});return
                    self.send(200,{'ok':True});return
                super().do_POST()
        server.handler=Handler
    select_store()
    print(server.request_origin,flush=True)
    try:server.serve_forever()
    finally:server.server_close()
