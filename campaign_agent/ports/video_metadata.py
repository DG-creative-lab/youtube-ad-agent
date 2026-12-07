"""Bounded metadata reads; source identity belongs to the composition, not input."""
from dataclasses import dataclass
from typing import Protocol


class MetadataUnavailable(RuntimeError):
    def __init__(self, code):
        self.code = code if code in {'quota_exhausted', 'access_denied', 'unavailable', 'invalid_response', 'time_limit'} else 'unavailable'
        super().__init__(self.code)


class VideoMetadata(Protocol):
    source_kind: str
    source_reference: str
    def fetch(self, resource: str, parameters: dict, *, timeout: float) -> dict: ...


@dataclass(frozen=True)
class CachedMetadata:
    value: dict
    fetched_at: float


class MetadataCache(Protocol):
    def get(self, scope: str, source: str, key: str, now: float) -> CachedMetadata | None: ...
    def put(self, scope: str, source: str, key: str, value: CachedMetadata) -> None: ...
