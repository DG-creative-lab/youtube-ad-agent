"""Collect through an admitted read capability and save only opaque references."""
from typing import Callable
from campaign_agent.application.video_discovery import VideoDiscovery, DiscoveryLimits
from campaign_agent.ports.live_metadata import LiveMetadataRuntime


class _RefreshCache:
    def __init__(self, cache):
        self.cache = cache

    def get(self, scope, source, key, now):
        return None

    def put(self, scope, source, key, value):
        self.cache.put(scope,source,key,value)


class LiveShortlistSource:
    def __init__(self, runtime: LiveMetadataRuntime, *, clock: Callable[[], float], timer: Callable[[], float], check_root: Callable[[], None]):
        self.runtime, self.clock, self.timer, self.check_root = runtime, clock, timer, check_root

    def prepare(self, command, campaign, task, check, *, discovery_plan=None):
        from campaign_agent.domain.fingerprints import package_fingerprint
        def check_scope():
            self.check_root()
            check()
        if discovery_plan is not None and not self.capability(campaign).get('search_enabled'):
            from campaign_agent.ports.live_metadata import MetadataAccessError
            raise MetadataAccessError('search_not_authorized')
        lookup = self.runtime.open(command['store_id'], campaign, command['operation_id'],
            package_fingerprint(command), command['metadata_authorization'], check_scope)
        try:
            result = lookup.received()
            if result is None:
                cache = _RefreshCache(lookup.cache) if command['refresh'] else lookup.cache
                discovery = VideoDiscovery(lookup.metadata, cache, clock=self.clock, timer=self.timer)
                result = discovery.collect(command['request'], task, command['store_id'],
                                           limits=DiscoveryLimits(requests=lookup.max_requests),discovery_plan=discovery_plan)
                lookup.receive(result)
            lookup.validate()
        except BaseException:
            lookup.interrupted()
            raise
        reference = {'schema':'video-shortlist-reference/v1', 'source':'youtube_api',
            'capture_id':lookup.capture.capture_id, 'operation':lookup.capture.operation,
            'authorization':lookup.capture.authorization, 'generation':lookup.capture.generation}
        return reference, lookup

    def read(self, scope, campaign, reference):
        self.check_root()
        return self.runtime.read(scope, campaign, reference)

    def capability(self, campaign):
        self.check_root()
        return self.runtime.capability(campaign)

    def forget(self, scope, operation, digest):
        self.runtime.forget(scope, operation, digest)

    def close(self):
        self.runtime.close()
