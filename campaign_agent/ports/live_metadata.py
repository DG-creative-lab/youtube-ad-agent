"""Read admission and ephemeral metadata capabilities; never exposes a credential."""
from dataclasses import dataclass
from typing import Callable, Protocol
from .video_metadata import VideoMetadata, MetadataCache
from campaign_agent.domain.metadata_authorization import MetadataAccessError


@dataclass(frozen=True)
class MetadataCapture:
    scope: str
    operation: str
    capture_id: str
    authorization: str
    generation: int


class MetadataLookup(Protocol):
    capture: MetadataCapture
    metadata: VideoMetadata
    cache: MetadataCache
    max_requests: int
    def received(self) -> dict | None: ...
    def receive(self, result: dict) -> None: ...
    def validate(self) -> None: ...
    def committed(self) -> None: ...
    def interrupted(self) -> None: ...


class LiveMetadataRuntime(Protocol):
    def capability(self, campaign: str) -> dict: ...
    def open(self, scope: str, campaign: str, operation: str, digest: str, authorization: str,
             check: Callable[[], None]) -> MetadataLookup: ...
    def read(self, scope: str, campaign: str, reference: dict) -> dict: ...
    def forget(self, scope: str, operation: str, digest: str) -> None: ...
    def close(self) -> None: ...
