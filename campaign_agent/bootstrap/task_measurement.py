"""Explicit private rehearsal composition; not installed in web or model routes."""
from secrets import token_hex
from time import time
from pathlib import Path

from campaign_agent.domain.task_measurement import MeasurementScope
from campaign_agent.application.task_measurement import TrustedTaskMeasurement
from campaign_agent.adapters.sqlite_task_measurement import SQLiteTaskMeasurementStorage
from campaign_agent.adapters.fake_task_measurement import FakeDemoTaskProvider, WavDemoVerifier


class NativeTaskSource:
    def __init__(self, runtime):
        self.runtime=runtime
        drafts=runtime.drafts
        c=drafts.context
        self.scope=MeasurementScope(c.scope.client_id,c.scope.brand_id,c.workspace_id,c.installation_id,drafts.campaign_id)
        self.actor_id=drafts.operator.id

    def authorize(self, capability):
        self.runtime.drafts.require(capability)
        # Native reads enforce immutable campaign/workspace ownership as well.
        self.runtime.drafts.read()

    def ranking(self, catalog_id, revision):
        return self.runtime.rank_contextual_creatives(catalog_id,revision)


def create_task_measurement(runtime, path, *, clock=None, provider=None, receipt_directory=None,
                            read_only=False, limits=None):
    if Path(path).resolve()!=runtime.drafts.path.resolve():
        raise ValueError('Task measurement must use the native campaign store.')
    clock=(lambda:int(time()*1000)) if clock is None else clock
    source=NativeTaskSource(runtime)
    storage=SQLiteTaskMeasurementStorage(path,source.scope,read_only=read_only)
    provider=FakeDemoTaskProvider(clock,receipt_directory) if provider is None else provider
    return TrustedTaskMeasurement(source,storage,provider,WavDemoVerifier(),clock=clock,
                                  new_id=lambda:token_hex(16),limits=limits)
