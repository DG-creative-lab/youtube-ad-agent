"""One relevance-only evaluation turn on existing run and inference records."""
from copy import deepcopy
import json
import re

from campaign_agent.domain.contextual_model_ranking import (
    EVALUATION_REQUEST, PROMPT, ranking_request, ranking_response,
)
from campaign_agent.domain.fingerprints import package_fingerprint as digest
from campaign_agent.ports.agent_runs import AgentRunStorage
from campaign_agent.ports.contextual_evaluation import EvaluationInference, EvaluationSource


class ContextualModelEvaluation:
    def __init__(self, source: EvaluationSource, storage: AgentRunStorage,
                 inference: EvaluationInference, *, actor_id: str):
        self.source, self.storage, self.inference, self.actor_id = source, storage, inference, actor_id
        if inference.descriptor() != 'offline_authored':
            raise ValueError('ranking_live_execution_not_installed')

    def _authorize(self):
        self.source.require('youtube:campaign.read')
        self.source.require('youtube:agent.run')

    def _owned(self, runs, run_id):
        self.source.require('youtube:campaign.read')
        row = runs.scoped_run_row(run_id, self.source.scope.client_id, self.source.scope.brand_id,
                                  self.actor_id, self.source.campaign_id)
        if row is None or row[0] != EVALUATION_REQUEST:
            raise PermissionError('Evaluation unavailable to this actor/campaign.')
        return row[1]

    def current_context(self, source):
        self._authorize()
        if set(source) != {'catalog_id', 'revision', 'native_input', 'code', 'prompt_version', 'request_sha256'}:
            raise ValueError('ranking_source_changed')
        self.source.validate_code(source['code'])
        current = self.source.ranking(source['catalog_id'], source['revision'])['input']
        if current != source['native_input'] or source['prompt_version'] != PROMPT:
            raise ValueError('ranking_source_changed')
        return deepcopy(source)

    def start(self, catalog_id, revision, selection, model, operation_id, code):
        self._authorize()
        if not isinstance(operation_id, str) or not re.fullmatch('[0-9a-f]{32}', operation_id):
            raise ValueError('invalid_evaluation_operation')
        native = self.source.ranking(catalog_id, revision)['input']
        body = ranking_request(native)
        settings = self.inference.settings(selection, model)
        source = {'catalog_id': catalog_id, 'revision': revision, 'native_input': native,
                  'code': deepcopy(code), 'prompt_version': PROMPT,
                  'request_sha256': self.inference.request_hash(settings, body)}
        run_id = digest({'request': EVALUATION_REQUEST, 'scope': vars(self.source.scope),
                         'actor': self.actor_id, 'campaign': self.source.campaign_id,
                         'operation_id': operation_id})[:32]
        self.current_context(source)
        with self.storage.write() as unit:
            prior = unit.runs.structured_start_row(run_id)
            if prior is not None:
                self._owned(unit.runs, run_id)
                if (json.loads(prior[0]), json.loads(prior[1])) != (source, settings):
                    raise ValueError('ranking_operation_conflict')
                return run_id
            unit.runs.create_run(run_id, self.source.scope.client_id, self.source.scope.brand_id,
                                 self.actor_id, EVALUATION_REQUEST, 'running', self.source.campaign_id)
            unit.runs.add_structured_source(run_id, json.dumps(source))
            unit.runs.add_structured_settings(run_id, json.dumps(settings))
            self._authorize()
            unit.commit()
        return run_id

    def execute(self, run_id):
        self._authorize()
        with self.storage.write() as unit:
            status = self._owned(unit.runs, run_id)
            if status != 'running':
                return self.read(run_id)
            source = json.loads(unit.runs.structured_source_row(run_id)[0])
            row = unit.runs.structured_inference_row(run_id)
            settings = json.loads(row.settings)
            recover_only = row.state != 'pending'
            self.current_context(source)
            unit.runs.request_structured_inference(run_id)
            unit.commit()
        body = ranking_request(source['native_input'])
        if self.inference.request_hash(settings, body) != source['request_sha256']:
            raise ValueError('ranking_request_changed')
        receipt = self.inference.complete(run_id, source, settings, body, recover_only=recover_only)
        self.inference.before_commit(settings)
        self.current_context(source)
        error, ranking = None, None
        try:
            if receipt['inference']['evidence_id'] != digest(source):
                raise ValueError('ranking_receipt_source_changed')
            ranking = ranking_response(source['native_input'], receipt, settings)
        except ValueError as exc:
            error = str(exc)
        result = {'ranking': ranking, 'error': error, 'recovered': recover_only,
                  'source_validated': not recover_only, 'request_sha256': source['request_sha256'],
                  'inference': receipt['inference'], 'mode': 'offline_authored'}
        with self.storage.write() as unit:
            if self._owned(unit.runs, run_id) != 'running':
                return self.read(run_id)
            self.current_context(source)
            unit.runs.receive_structured_inference(run_id, json.dumps(receipt))
            unit.runs.append_step(run_id, 0, 'contextual_ranking_evaluation', json.dumps(result))
            unit.runs.update_status(run_id, 'invalid_ranking' if error else 'answered')
            self._authorize()
            unit.commit()
        return self.read(run_id)

    def read(self, run_id):
        with self.storage.read() as runs:
            status = self._owned(runs, run_id)
            source = json.loads(runs.structured_source_row(run_id)[0])
            row = runs.structured_inference_row(run_id)
            steps = runs.step_rows(run_id)
            self.source.require('youtube:campaign.read')
        return {'run_id': run_id, 'status': status, 'source': source, 'settings': json.loads(row.settings),
                'result': json.loads(steps[0][1]) if steps else None,
                'observation': self.inference.observation(run_id)}
