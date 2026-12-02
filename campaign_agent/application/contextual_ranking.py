"""Read-only contextual proposals over current native campaign/catalog/media facts."""
import json
import re

from campaign_agent.application.planner_context import assemble_package
from campaign_agent.domain.contextual_ranking import contextual_input, rank_contextual_input
from campaign_agent.domain.errors import PackageConflict
from campaign_agent.ports.catalogs import CatalogScope, CatalogStorage
from campaign_agent.ports.contextual_ranking import ContextualCampaign
from campaign_agent.ports.planner_context import PlacementMedia


class ContextualRecommendations:
    def __init__(self, campaign: ContextualCampaign, catalogs: CatalogStorage, media: PlacementMedia):
        self.campaign, self.catalogs, self.media = campaign, catalogs, media

    def _catalog(self, catalog_id):
        campaign = self.campaign
        campaign.require('youtube:campaign.read')
        scope = CatalogScope(campaign.scope.client_id, campaign.scope.brand_id, campaign.campaign_id)
        with self.catalogs.read() as records:
            row = records.read_snapshot(scope, catalog_id)
        if row is None:
            raise ValueError('Choose a registered catalog for the current campaign.')
        return row[0]

    def prepare(self, catalog_id, expected_revision):
        if (type(catalog_id) is not str or not re.fullmatch(r'[0-9a-f]{32}', catalog_id)
                or type(expected_revision) is not int or not 1 <= expected_revision < 2**63):
            raise ValueError('Supply a registered catalog ID and exact current revision.')
        draft = self.campaign.read()
        if draft['revision'] != expected_revision:
            raise PackageConflict('The campaign changed. Read the current revision before ranking.')
        catalog = self._catalog(catalog_id)
        media = self.media.capture(tuple(self.campaign.examples))
        package = assemble_package(draft, self.campaign.examples, media)
        frozen = contextual_input(scope=vars(self.campaign.scope), campaign=draft,
                                  catalog_id=catalog_id, catalog_rows=json.loads(catalog), package=package)
        result = rank_contextual_input(frozen)
        # No journal/write transaction or provider admission. Still reject changed
        # sources and current authority before returning any private projection.
        media.validate()
        if self.campaign.read() != draft or self._catalog(catalog_id) != catalog:
            raise PackageConflict('Campaign or catalog changed. Request a fresh ranking.')
        self.campaign.require('youtube:campaign.read')
        return result
