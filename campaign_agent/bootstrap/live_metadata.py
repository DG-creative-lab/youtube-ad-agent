"""Explicit local live-read composition. Never discovers or activates an ambient key."""
from time import time, monotonic
from campaign_agent.adapters.metadata_access import ConfiguredMetadataAccess, SQLiteMetadataLedger
from campaign_agent.adapters.live_metadata import MemoryLiveMetadataRuntime
from campaign_agent.application.live_shortlists import LiveShortlistSource
from campaign_agent.ports.live_metadata import MetadataAccessError


def initialize_metadata_ledger(drafts, configuration_path, *, clock=time):
    access = ConfiguredMetadataAccess(configuration_path,drafts.command_store(),clock=clock)
    SQLiteMetadataLedger.initialize(access.value['ledger_file'],access.value['ledger_identity'])


def create_live_metadata(drafts, configuration_path, *, clock=time, timer=monotonic, transport=None, maintenance=True):
    store = drafts.command_store()
    access = ConfiguredMetadataAccess(configuration_path,store,clock=clock)
    ledger = SQLiteMetadataLedger(access.value['ledger_file'],access.value['ledger_identity'])
    def check_root():
        if drafts.command_store() != store:
            raise MetadataAccessError('authorization_changed')
    runtime = MemoryLiveMetadataRuntime(access,ledger,clock=clock,timer=timer,transport=transport,maintenance=maintenance)
    return LiveShortlistSource(runtime,clock=clock,timer=timer,check_root=check_root)
