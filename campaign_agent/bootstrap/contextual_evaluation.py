"""Private offline composition reusing foreground admission, wire parsing and ledger."""
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

from campaign_agent.adapters.openrouter_reviews import OpenRouterInference
from campaign_agent.adapters.sqlite_agent_runs import SQLiteAgentRunStorage
from campaign_agent.application.contextual_evaluation import ContextualModelEvaluation
from campaign_agent.domain.contextual_model_ranking import PROMPT
from campaign_agent.ports.inference import ProviderError


class _NativeSource:
    def __init__(self, runtime, validate_code):
        self.runtime, self.validate_code = runtime, validate_code
        self.scope, self.campaign_id = runtime.scope, runtime.drafts.campaign_id

    def require(self, capability):
        self.runtime.require(capability)
        self.runtime.drafts.verify_owner()

    def ranking(self, catalog, revision):
        return self.runtime.rank_contextual_creatives(catalog, revision)


class _ForegroundEvaluation:
    def __init__(self, runtime, foreground):
        self.runtime, self.foreground = runtime, foreground
        self.adapter = OpenRouterInference(transport=foreground.completion_transport)
        self.adapter.foreground = foreground

    def descriptor(self):
        return 'offline_authored'

    def settings(self, selection, model):
        return self.foreground.settings(selection, model, 'planner', PROMPT)

    def request_hash(self, settings, body):
        return sha256(self.adapter.encode_request(settings, body)).hexdigest()

    def complete(self, run_id, context, settings, body, *, recover_only):
        self.foreground.use_run(run_id)
        if recover_only:
            row = self.observation(run_id)
            if row is None or row['receipt'] is None:
                raise ProviderError('inference_outcome_unknown')
        return self.foreground.chat(self.adapter, context, settings, body)

    def before_commit(self, settings):
        self.foreground.before_commit(settings)

    def observation(self, run_id):
        # Observation only: ownership/current access, no preflight, key or resend.
        with closing(sqlite3.connect(self.runtime.path)) as db:
            self.runtime._owned_run_from(self.runtime.borrow_run_unit(db).runs, run_id)
            row = self.foreground.ledger.row(db, run_id, 0)
        if row is None:
            return None
        return {k: row[k] for k in ('state', 'request_hash', 'settings_hash', 'actual_cost', 'generation_id', 'anomaly')} | {
            'receipt': json.loads(row['receipt']) if row['receipt'] is not None else None}


def create_contextual_evaluation(runtime, foreground, *, validate_code):
    # This explicit root is never installed by hosted/local application factories.
    # Reject arbitrary/live transports even if they claim to be offline.
    from campaign_agent.adapters.authored_ranking import AuthoredRankingTransport
    from campaign_agent.adapters.fixture_access import AuthoredProviderMetadata
    if (type(foreground.completion_transport) is not AuthoredRankingTransport
            or type(foreground.providers.metadata) is not AuthoredProviderMetadata):
        raise ValueError('ranking_live_execution_not_installed')
    service = ContextualModelEvaluation(_NativeSource(runtime, validate_code),
        SQLiteAgentRunStorage(runtime.path), _ForegroundEvaluation(runtime, foreground), actor_id=runtime.operator.id)
    runtime.contextual_evaluation = service
    return service
