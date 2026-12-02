"""Only campaign facts and read authority required by contextual proposals."""
from typing import Protocol

from campaign_agent.domain.scope import BrandScope
from campaign_agent.ports.planner_context import ComparisonExample


class ContextualCampaign(Protocol):
    scope: BrandScope
    campaign_id: str
    examples: tuple[ComparisonExample, ...]

    def require(self, capability: str) -> None: ...
    def read(self, revision: int | None = None) -> dict: ...
