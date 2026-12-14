"""Durable, bounded main-model loop over campaign application commands."""
from campaign_agent.domain import scene_rubric
from contextlib import closing, nullcontext
import json
import re
import sqlite3

from campaign_agent.domain.inference_errors import ReviewInferenceError
from campaign_agent.adapters.sqlite_planner import SQLitePlannerStore
from campaign_agent.adapters.sqlite_runs import SQLiteRunStore
from campaign_agent.ports.inference import ProviderError
from campaign_agent.application.inference_diagnostics import trace_projection, FAILURES
from campaign_agent.ports.placement_commit import PlacementCommitUnit, PlacementCommitStorage, PlacementRepositories
from campaign_agent.ports.planner_records import PlannerRunScope, PlannerHistoryReader, PlannerReadStorage, PlannerReceiptStorage
from campaign_agent.ports.planning import MainModel, PlannerModel, PlacementClassifier
from campaign_agent.delivery import delivery_message
from campaign_agent.domain.delivery_next_test import recommendation_message
from campaign_agent.handoff import package_fingerprint
from campaign_agent.domain.errors import PackageConflict
from .conversations import CampaignConversations
from .replies import REPLY_VERSION, clarification, reply, verified_result
from .review_tools import CampaignReviewTools
from .draft_permissions import DRAFT_PERMISSIONS, permits
from campaign_agent.ports.intake import BRIEF_MODEL_PROMPT


ID = re.compile(r'[0-9a-f]{32}')
MAX_TURNS = 8
SIMULATED = ('simulated', 'simulated-inspect')
CURRENT_CAMPAIGN = r'(?:this|the|my|our)(?: current)? campaign'
GOOGLE_ADS = r'(?:(?:the|my|our) )?google ads'
DELIVERY_TOPIC = (
    r'(?:delivery|performance)(?: (?:report|metrics))?'
    r'|(?:video )?placement report|reported (?:video )?placements'
)
CURRENT_SCOPE = rf'(?: (?:for|of) {CURRENT_CAMPAIGN})?'
PERFORMANCE_VERB = r'(?:perform(?:ing)?|do(?:ing)?|deliver(?:ing)?)'
# Match an explicit request for the current campaign. Keep quoted mentions and other scopes out.
DELIVERY_REQUEST = re.compile(
    r'(?:(?:can|could|would) you (?:please )?|please,? )?'
    r'(?:'
    r'(?:review|check|pull|fetch|show(?: me)?|give me) '
    rf"(?:{GOOGLE_ADS} (?:campaign(?:['’]s)? )?(?:{DELIVERY_TOPIC}){CURRENT_SCOPE}"
    rf'|(?:the )?(?:{DELIVERY_TOPIC}){CURRENT_SCOPE} (?:in|from|on) google ads)'
    r'|(?:(?:tell me|check) )?how (?:is|are|did) '
    rf'(?:{GOOGLE_ADS}(?: campaign)? {PERFORMANCE_VERB}'
    rf'|{CURRENT_CAMPAIGN} {PERFORMANCE_VERB} (?:in|on) google ads)'
    r')(?:,? please)?[.!?]*',
    re.IGNORECASE,
)
DELIVERY_NEXT_TEST_REQUEST = re.compile(
    r'(?:(?:can|could|would) you (?:please )?|please )?'
    r'(?:(?:recommend|suggest) (?:the |a )?next test|what should (?:we|i) test next) '
    r'(?:from|using|based on) (?:(?:the|this) )?(?:saved )?(?:google ads )?delivery(?: (?:review|report))?[.!?]*',
    re.IGNORECASE,
)


class PlacementAgent:
    def __init__(self, owner, *, remote: PlannerModel, simulator: MainModel, classifier: PlacementClassifier,
                 catalogs, receipts: PlannerReceiptStorage, commit_storage: PlacementCommitStorage,
                 read_storage: PlannerReadStorage, conversations):
        self.owner, self.path, self.drafts = owner, owner.path, owner.drafts
        self.foreground_compatible = False
        self.web_disabled = owner.web
        self.catalogs = catalogs
        self.remote = remote
        self.remote.web_disabled = owner.web
        self.simulator = simulator
        self.classifier = classifier
        self.review_tools = CampaignReviewTools(self)
        self.receipt_storage = receipts
        self.placement_commit_storage = commit_storage
        self.read_storage = read_storage
        self.conversation_storage = conversations
        self.conversations = CampaignConversations(self)

    def _require_model_available(self, settings):
        # The supplied-model seam is offline-only until admitted dispatch is a port.
        if self.web_disabled and not self.foreground_compatible:
            raise ReviewInferenceError(
                'Browser inference awaits scoped admission and recovery. Use offline mode.')
        self.remote.require_available(settings)

    def options(self):
        self.owner.require("youtube:campaign.read")
        models = [{'id': 'simulated', 'label': 'Simulated agent', 'mode': 'simulated'},
                  {'id': 'simulated-inspect', 'label': 'Simulated agent · inspect first', 'mode': 'simulated'}]
        if not self.web_disabled and not self.remote.web_disabled:
            models += [{'id': item, 'label': item, 'mode': 'openrouter'} for item in self.remote.models]
        with self.read_storage.read() as records:
            row = records.default_row(
                self.owner.drafts.scope.client_id, self.owner.drafts.scope.brand_id, self.owner.operator.id)
        default = row[0] if row and row[0] in {item['id'] for item in models} else 'simulated'
        return {'models': models, 'default': default, 'max_turns': MAX_TURNS,
                'specialist': 'simulated_decision', 'specialist_label': 'Automatic · simulated decision model'}

    def owns(self, run_id):
        with self.read_storage.read() as records:
            return records.job_exists_row(run_id) is not None

    def start(self, request, model, session_id, run_id, catalog_id, after_message=None, draft_permission='none', provider_selection_id=None, expected_revision=None, scene_binding=None, discovery_binding=None):
        with (self.owner.scenes.store.guard() if scene_binding is not None and hasattr(self.owner, 'scenes') else nullcontext()):
            return self._start(request, model, session_id, run_id, catalog_id, after_message, draft_permission,
                               provider_selection_id, expected_revision, scene_binding, discovery_binding)

    def _start(self, request, model, session_id, run_id, catalog_id, after_message, draft_permission, provider_selection_id, expected_revision, scene_binding, discovery_binding):
        if self.owner.foreground:
            self.owner.foreground.guard_data({'request':request,'model':model,'session_id':session_id,'run_id':run_id,
                'catalog_id':catalog_id,'after_message':after_message,'draft_permission':draft_permission,
                'provider_selection_id':provider_selection_id,**({'discovery_binding':discovery_binding} if discovery_binding is not None else {})})
        self.owner.require("youtube:agent.run")
        self.owner.require("youtube:campaign.read")
        if (any(not isinstance(value, str) or not ID.fullmatch(value) for value in (session_id, run_id, catalog_id))
                or not isinstance(request, str) or not request.strip() or len(request) > 1500):
            raise ValueError('Supply a request and valid session, run and catalog references.')
        if after_message is not None and (type(after_message) is not int or not 0 <= after_message < 2**63):
            raise ValueError('Supply a valid conversation message reference.')
        if not isinstance(draft_permission, str) or draft_permission not in DRAFT_PERMISSIONS:
            raise ValueError('Choose a valid draft permission for this request.')
        if provider_selection_id is not None:
            if model in SIMULATED or self.owner.foreground is None: raise ValueError('Use a provider selection only for OpenRouter.')
            task='youtube_video' if scene_binding and scene_binding.get('contract')=='youtube-url-scene-assessment/v1' else 'planner'
            settings=self.owner.foreground.settings(provider_selection_id,model,task,self.remote.prompt_version)
        else:
            settings = ({'mode': 'simulated', 'model': model} if model in SIMULATED else self.remote.settings(model))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            existing = SQLitePlannerStore(db).job_snapshot_row(run_id)
            if existing:
                self.owner._owned_run(db, run_id)
                source = json.loads(existing[0])
                if (source['request'], source['settings'], source['session_id'], source['catalog_id']) != (
                        request, settings, session_id, catalog_id):
                    raise ValueError('This run ID belongs to a different request.')
                if source.get('expected_revision') != expected_revision:
                    raise ValueError('This run ID has a different expected campaign revision.')
                if source.get('after_message') != after_message:
                    raise ValueError('This run ID belongs to a different conversation turn.')
                if source.get('draft_permission', 'none') != draft_permission:
                    raise ValueError('This run ID has different draft authority. Send a new request to change it.')
                if source.get('discovery_binding') != discovery_binding:
                    raise ValueError('This run belongs to another discovery scope.')
                if source.get('scene_binding') != scene_binding:
                    raise ValueError('This run belongs to different original scene evidence.')
                return run_id
            if settings['mode']=='openrouter' and (self.web_disabled or self.remote.web_disabled):
                self._require_model_available(settings)
            expected = (self.owner.drafts.scope.client_id, self.owner.drafts.scope.brand_id, self.owner.operator.id, json.dumps(settings))
            current = self.drafts._read(db)
            if current['brief'].get('schema') != 'campaign-brief/v1':
                self.catalogs.read(SQLitePlannerStore(db).catalogs, catalog_id)
            if scene_binding and hasattr(self.owner,'scene_batches'):
                self.owner.scene_batches.check_run(SQLitePlannerStore(db).placement_repositories.drafts,run_id,settings,scene_binding)
            if expected_revision is not None and (type(expected_revision) is not int or current['revision'] != expected_revision):
                raise PackageConflict('The campaign changed. Reload before sending the request.')
            if scene_binding and scene_binding.get('contract')=='youtube-url-scene-assessment/v1':
                previous_scan=SQLitePlannerStore(db).video_source_run(self.drafts.campaign_id,scene_binding['evidence_id'])
                if previous_scan:
                    raise PackageConflict('This source already has a scan operation. Recover its original run '+previous_scan[0]+'. Reattach the source deliberately before a new scan.')
            previous, truncated = self.conversations.begin(SQLitePlannerStore(db).conversations, session_id, settings, run_id, request,
                                                          catalog_id, current['revision'], after_message)
            context = {'request': request, 'session_id': session_id, 'catalog_id': catalog_id,
                       'revision': current['revision'], 'settings': settings,
                       'draft_permission': draft_permission,
                       'conversation': previous, 'conversation_truncated': truncated, 'after_message': after_message,
                       **self.review_tools.pin(db, current),
                       'routing': {'classifier': 'simulated_decision', 'max_classifier_calls': 1}, 'max_turns': MAX_TURNS}
            if expected_revision is not None:
                context['expected_revision'] = expected_revision
            if current['brief'].get('schema') == 'campaign-brief/v1':
                context['brief_intake'] = True
            if discovery_binding is not None:
                if not context.get('brief_intake') or draft_permission!='brief' or scene_binding is not None:
                    raise PermissionError('Discovery requires its own scoped working-brief request.')
                context['discovery_binding']=discovery_binding
            if scene_binding is not None:
                if not context.get('brief_intake') or draft_permission != 'brief':
                    raise PermissionError('Scene assessment requires scoped working-brief draft access.')
                context.update(scene_binding=scene_binding, scene_goal={
                    'task': current['brief']['task'], 'constraints': current['brief']['constraints'],
                    'first_use_goal': current['brief']['first_use_goal']})
                if scene_binding.get('contract')=='youtube-url-scene-assessment/v1':
                    rubric=(self.owner.scene_batches.rubric_for(current,scene_binding) if hasattr(self.owner,'scene_batches') else scene_rubric.reference())
                    if rubric is not None:context['scene_rubric']=scene_rubric.validate(rubric)
            if settings.get('mode') != 'openrouter' or settings.get('prompt_version') in ('campaign-planner-v10', BRIEF_MODEL_PROMPT):
                context['knowledge_context'] = self.owner.knowledge.pin(SQLitePlannerStore(db).placement_repositories)
            request_text = ' '.join(request.split())
            offline_request = request_text.casefold().rstrip('.!?')
            delivery_next_test = DELIVERY_NEXT_TEST_REQUEST.fullmatch(request_text) is not None
            demo_scenario = self.owner.delivery.demo_scenario
            if not context.get('brief_intake') and (delivery_next_test or DELIVERY_REQUEST.fullmatch(request_text)
                    or (self.owner.delivery.reporting is None and offline_request == 'review ad viewer activity')
                    or (demo_scenario and offline_request == 'review demo delivery')):
                try:
                    binding = self.owner.delivery.binding(db, self.drafts.campaign_id, current['revision'],
                                                          context['fingerprint'])
                except PackageConflict:
                    binding = None
                context.update(delivery_request=True, delivery_setup_id=binding['setup_id'] if binding else None)
                if demo_scenario:
                    context['delivery_demo_scenario'] = demo_scenario
                if delivery_next_test:
                    report = self.owner.delivery.saved_report(db, binding) if binding else None
                    context.update(delivery_next_test=True, delivery_report_id=report['id'] if report else None)
            SQLitePlannerStore(db).upsert_default(*expected[:3], model)
            SQLiteRunStore(db).create_run(run_id, *expected[:3], request, 'running', self.owner.drafts.campaign_id)
            SQLitePlannerStore(db).create_job(run_id, session_id, json.dumps(context))
        return run_id

    def _context(self, db, run_id):
        self.owner.require("youtube:campaign.read")
        _, status = self.owner._owned_run(db, run_id)
        if status != 'running':
            raise PackageConflict('This request is no longer active. Read the latest conversation.')
        source = json.loads(SQLitePlannerStore(db).job_snapshot_row(run_id)[0])
        if self.conversations.session(SQLitePlannerStore(db).conversations, source['session_id']) != source['settings']:
            raise PermissionError('The conversation scope or model has changed.')
        current = self.drafts._read(db)
        if current['revision'] != source['revision']:
            raise PackageConflict('The campaign changed. Start a new request from the latest revision.')
        if source.get('settings', {}).get('charging_profile', '').startswith('preview-text-tools/'):
            # Application-owned vocabulary, scoped and checked against the run's revision.
            if source['settings'].get('prompt_version') in ('campaign-planner-v8', 'campaign-planner-v9', 'campaign-planner-v10'):
                source['campaign_contexts'] = current['brief']['contexts']
            else:
                source.pop('campaign_contexts', None)
            if source['settings'].get('prompt_version') in ('campaign-planner-v9', 'campaign-planner-v10'):
                source['measurement_capabilities'] = self.owner.performance.measurement_capabilities()
            else:
                source.pop('measurement_capabilities', None)
        if source.get('discovery_binding'):
            source['discovery_goal']=current['brief']
        if source.get('scene_rubric') is not None:scene_rubric.validate(source['scene_rubric'])
        if source.get('scene_binding') and hasattr(self.owner,'scene_batches'):
            self.owner.scene_batches.check_run(SQLitePlannerStore(db).placement_repositories.drafts,run_id,
                source['settings'],source['scene_binding'])
        if 'knowledge_context' in source:
            self.owner.knowledge.validate(SQLitePlannerStore(db).placement_repositories, source['knowledge_context'])
        return source

    def _history(self, records: PlannerHistoryReader, run_id):
        history = []
        for tool, result, receipt in records.history_rows(run_id):
            result, receipt = json.loads(result), json.loads(receipt)
            reply_status = {'respond': 'answered', 'ask_clarification': 'needs_input'}.get(tool)
            if reply_status and 'error' not in result:
                result = verified_result(result, reply_status)
            history.append({'tool': tool, 'result': result,
                            'call_id': receipt['call_id'], 'arguments': receipt['arguments']})
        return history

    def _classify(self, run_id):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            source = self._context(db, run_id)
            state, saved = SQLitePlannerStore(db).classification_row(run_id)
            if state == 'received':
                return json.loads(saved)
            if state != 'pending':
                raise ReviewInferenceError('The specialist request outcome is unknown. Start a new run.')
            if self.classifier.route != source['routing']['classifier']:
                raise ValueError('The pinned specialist route is unavailable.')
            rows = self.catalogs.read(SQLitePlannerStore(db).catalogs, source['catalog_id'])
            contexts = self.drafts._read(db)['brief']['contexts']
            SQLitePlannerStore(db).request_classification(run_id)
        try:
            assignments = self.classifier.classify(rows, contexts)
            if (not isinstance(assignments, list) or len(assignments) != len(rows)
                    or any(not isinstance(row, dict) or set(row) != {'id', 'context'}
                           or not isinstance(row['id'], str) or not isinstance(row['context'], str)
                           or row['context'] not in {*contexts, 'review'} for row in assignments)
                    or len({row['id'] for row in assignments}) != len(rows)
                    or {row['id'] for row in assignments} != {row['video_id'] for row in rows}):
                raise ValueError('Invalid classification receipt')
        except Exception:
            self.receipt_storage.fail_classification(run_id)
            raise ReviewInferenceError('The specialist response failed validation. Start a new run.') from None
        result = {'assignments': assignments, 'route': source['routing']['classifier'],
                  'label': 'Simulated decision response; accuracy not evaluated'}
        self.receipt_storage.receive_classification(run_id, json.dumps(result))
        return result

    def resume(self, run_id, max_steps=1):
        self.owner.require("youtube:agent.run")
        for _ in range(max_steps):
            # Scene input validation can read private files. Match source writers'
            # file-before-SQLite order, then release both before model inference.
            with (self.owner.scenes.store.guard() if hasattr(self.owner, 'scenes') else nullcontext()), closing(sqlite3.connect(self.path)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                _, status = self.owner._owned_run(db, run_id)
                self.owner.require("youtube:campaign.read")
                if status != 'running':
                    return self.read(run_id)
                source = self._context(db, run_id)
                history = self._history(SQLitePlannerStore(db), run_id)
                try:
                    self.review_tools.check_progress(db, source, history)
                except PackageConflict:
                    self._finish(db, run_id, self.review_tools.refresh_outcome(source, history), 'needs_input')
                    continue
                position = len(history)
                row = SQLitePlannerStore(db).turn_row(run_id, position)
                if row and row[0] != 'received' and not source['settings'].get('foreground'):
                    raise ReviewInferenceError(row[2] or 'This model request is in progress or its outcome is unknown. Start a new run.')
                receipt = json.loads(row[1]) if row and row[1] else None
                if not row:
                    if source['settings']['mode'] == 'openrouter' and not source.get('delivery_request'):
                        self._require_model_available(source['settings'])
                        self.remote.validate_turn(source, history, source['settings'])
                    SQLitePlannerStore(db).request_turn(run_id, position)
            if receipt is None:
                try:
                    if source.get('delivery_request'):
                        name = 'recommend_delivery_next_test' if source.get('delivery_next_test') else 'review_google_ads_delivery'
                        receipt = {'call_id': 'delivery', 'tool': name, 'arguments': {},
                                   'inference': {'mode': 'application', 'usage': None}}
                    else:
                        model = self.remote if source['settings']['mode'] == 'openrouter' else self.simulator
                        receipt = model.next_turn(source, history, source['settings'])
                    if source['settings'].get('foreground'):
                        self.owner.foreground.guard_receipt(receipt)
                    if (not isinstance(receipt, dict) or not isinstance(receipt.get('call_id'), str)
                            or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', receipt['call_id'])
                            or not isinstance(receipt.get('tool'), str) or len(receipt['tool']) > 64
                            or not isinstance(receipt.get('arguments'), dict)):
                        raise ValueError('Invalid tool request')
                    usage = receipt.get('inference', {}).get('usage') or {}
                    if (not source['settings'].get('foreground') and usage.get('cost_usd') is not None and usage['cost_usd'] > 0
                            or usage.get('output_tokens') is not None and usage['output_tokens'] > 512):
                        raise ValueError('Exceeded inference limit')
                except ProviderError as error:
                    if error.code in FAILURES:
                        self.receipt_storage.fail_turn(run_id,position,error.code)
                    raise
                except Exception:
                    self.receipt_storage.fail_turn(
                        run_id, position, 'The main-model request failed or its outcome is unknown. Start a new run.')
                    raise ReviewInferenceError('The main-model request failed or its outcome is unknown. Start a new run.') from None
                self.receipt_storage.receive_turn(run_id, position, json.dumps(receipt))
            if self.owner.foreground: self.owner.foreground.before_commit(source['settings'])
            self.owner.require("youtube:agent.run")
            classified = None
            if not source.get('brief_intake') and receipt['tool'] == 'classify_catalog' and not receipt['arguments'] and not source.get('settings', {}).get('charging_profile', '').startswith('preview-text-tools/'):
                classified = self._classify(run_id)
            captured_review = None
            if not source.get('brief_intake') and receipt['tool'] == 'review_performance' and not receipt['arguments']:
                with closing(sqlite3.connect(self.path)) as db:
                    source = self._context(db, run_id)
                    approved = self.review_tools.approved(db, source)
                if approved is not None:
                    captured_review = self.review_tools.capture(source)
            if (receipt['tool'] == 'review_google_ads_delivery' and not receipt['arguments']
                    and source.get('delivery_request') and not source.get('delivery_next_test')
                    and source.get('delivery_setup_id')):
                try:
                    captured_review = self.owner.delivery.capture(
                        self.drafts.campaign_id, source['revision'], source['fingerprint'],
                        setup_id=source['delivery_setup_id'], demo_scenario=source.get('delivery_demo_scenario'))
                except PackageConflict:
                    pass
            if not self._commit_turn(run_id, position, receipt, classified, captured_review,
                                     foreground=bool(source['settings'].get('foreground'))):
                return self.read(run_id)
        if self.owner.foreground: self.owner.foreground.policy.refresh()
        return self.read(run_id)

    def _commit_turn(self, run_id, position, receipt, classified, captured_review, *, foreground=True):
        if receipt['tool'] == 'save_placement_draft' and not foreground and self.owner.foreground is None:
            return self._commit_placement_turn(run_id, position, receipt)
        return self._commit_legacy_turn(run_id, position, receipt, classified, captured_review)

    def _commit_legacy_turn(self, run_id, position, receipt, classified, captured_review):
        """Commit one received tool turn, rechecking current native state."""
        with (self.owner.scenes.store.guard() if receipt['tool'] == 'save_scene_assessment' and hasattr(self.owner, 'scenes') else nullcontext()), self.drafts.write_unit() as db:
            _, status = self.owner._owned_run(db, run_id)
            if status != 'running':
                return False
            try:
                source = self._context(db, run_id)
            except PackageConflict:
                original = json.loads(SQLitePlannerStore(db).job_snapshot_row(run_id)[0])
                if receipt['tool'] != 'save_scene_assessment' or not original.get('scene_binding'):
                    raise
                self.owner.require('youtube:agent.run'); self.owner.require('youtube:campaign.draft')
                result = {'revision': self.drafts._read(db)['revision'], 'message': 'Scene inputs changed during assessment. Review current evidence and start a fresh request.',
                          'reply_version': REPLY_VERSION, 'reply_code': 'scene_refresh_required'}
                SQLiteRunStore(db).append_step(run_id, position, receipt['tool'], json.dumps(result))
                self._finish(db, run_id, result, 'needs_input')
                self.owner.require('youtube:agent.run'); self.owner.require('youtube:campaign.draft')
                return True
            if SQLiteRunStore(db).step_exists_row(run_id, position):
                return True
            history = self._history(SQLitePlannerStore(db), run_id)
            self.owner.require("youtube:agent.run")
            db.execute('SAVEPOINT planner_tool')
            try:
                result, status = self._tool(db, run_id, source, history, receipt, classified, captured_review)
            except PackageConflict:
                db.execute('ROLLBACK TO planner_tool')
                if receipt['tool'] not in {'review_performance', 'load_experiment_evidence',
                                           'assess_instruction_experiment', 'prepare_next_test', 'respond', 'save_scene_assessment'}:
                    raise
                result = ({'revision': source['revision'], 'message': 'Scene evidence changed or expired. Attach current permitted evidence and start a fresh assessment.',
                           'reply_version': REPLY_VERSION, 'reply_code': 'scene_refresh_required'}
                          if receipt['tool'] == 'save_scene_assessment' else self.review_tools.refresh_outcome(source, history, receipt['tool']))
                status = 'needs_input'
            except (ValueError, TypeError):
                db.execute('ROLLBACK TO planner_tool')
                result, status = {'error': 'Invalid tool arguments or unavailable capability; use the declared tool schemas.'}, 'running'
            db.execute('RELEASE planner_tool')
            SQLiteRunStore(db).append_step(run_id, position, receipt['tool'], json.dumps(result))
            if status == 'running' and position + 1 >= source['max_turns']:
                result, status = {'revision': source['revision'], 'ambiguous': [],
                                  'message': 'The turn allowance is exhausted. Start a new request with more context.',
                                  'reply_version': REPLY_VERSION, 'reply_code': 'turn_limit'}, 'needs_input'
            if status != 'running':
                self._finish(db, run_id, result, status)
            if receipt['tool'] in {'save_campaign_brief', 'prepare_campaign_handoff', 'save_scene_assessment', 'discover_videos'}:
                self.owner.require('youtube:campaign.draft')
                self.owner.require('youtube:agent.run')
        return True

    def _owned_placement_run(self, unit: PlacementCommitUnit, run_id):
        self.owner.require("youtube:campaign.read")
        scope = PlannerRunScope(self.owner.scope.client_id, self.owner.scope.brand_id,
                                self.owner.operator.id, self.owner.drafts.campaign_id)
        row = unit.runs.scoped_run_row(run_id, scope)
        if row is None:
            raise PermissionError("The run is unavailable to this operator.")
        return row

    def _placement_context(self, unit: PlacementCommitUnit, run_id):
        self.owner.require("youtube:campaign.read")
        _, status = self._owned_placement_run(unit, run_id)
        if status != 'running':
            raise PackageConflict('This request is no longer active. Read the latest conversation.')
        source = json.loads(unit.planner.job_snapshot_row(run_id)[0])
        if source['settings'].get('foreground'):
            raise PackageConflict('Foreground placement commits require their original admission path.')
        if self.conversations.session(unit.conversations, source['session_id']) != source['settings']:
            raise PermissionError('The conversation scope or model has changed.')
        if self.drafts.read_from(unit.drafts)['revision'] != source['revision']:
            raise PackageConflict('The campaign changed. Start a new request from the latest revision.')
        if 'knowledge_context' in source:
            self.owner.knowledge.validate(unit, source['knowledge_context'])
        return source

    def _commit_placement_turn(self, run_id, position, receipt):
        with self.placement_commit_storage.write() as unit:
            _, status = self._owned_placement_run(unit, run_id)
            if status != 'running':
                return False
            source = self._placement_context(unit, run_id)
            if unit.runs.step_exists_row(run_id, position):
                return True
            history = self._history(unit.planner, run_id)
            self.owner.require("youtube:agent.run")
            try:
                with unit.tool_attempt():
                    result, status = self._save_placement_tool(unit, source, history, receipt)
            except PackageConflict:
                raise
            except (ValueError, TypeError):
                result, status = {'error': 'Invalid tool arguments or unavailable capability; use the declared tool schemas.'}, 'running'
            unit.runs.append_step(run_id, position, receipt['tool'], json.dumps(result))
            if status == 'running' and position + 1 >= source['max_turns']:
                result, status = {'revision': source['revision'], 'ambiguous': [],
                                  'message': 'The turn allowance is exhausted. Start a new request with more context.',
                                  'reply_version': REPLY_VERSION, 'reply_code': 'turn_limit'}, 'needs_input'
            if status != 'running':
                unit.runs.update_status(run_id, status)
                unit.planner.update_outcome(run_id, json.dumps(result))
                self.conversations.finish(unit.conversations, run_id, result, status)
            unit.commit()
        return True

    def _save_placement_tool(self, unit: PlacementRepositories, source, history, call):
        args = call['arguments']
        if set(args) not in ({'video_ids'}, {'contexts'}):
            raise ValueError('Unknown tool')
        if not permits(source, 'save_placement_draft'):
            return self.review_tools.outcome(source['revision'], None, 'placement_draft_not_authorized'), 'needs_input'
        classification = next((step['result'] for step in reversed(history)
                               if step['tool'] == 'classify_catalog' and 'error' not in step['result']), None)
        if classification is None:
            raise ValueError('Classify catalog first')
        selected = args.get('video_ids')
        if 'contexts' in args:
            contexts = args['contexts']
            known = self.drafts.read_from(unit.drafts)['brief']['contexts']
            if (not isinstance(contexts, list) or not contexts or any(not isinstance(item, str) or item not in known for item in contexts)
                    or len(contexts) != len(set(contexts))):
                raise ValueError('Choose known campaign contexts')
            selected = [item['id'] for item in classification['assignments'] if item['context'] in contexts]
        saved = self.catalogs.save(source['catalog_id'], source['revision'],
                                   classification['assignments'], selected, repositories=unit)
        rows = {row['video_id']: row for row in self.catalogs.read_from(unit.catalogs, source['catalog_id'])}
        ambiguous = [{'id': item['id'], 'title': rows[item['id']]['description'], 'creative': 'review',
                      'source': rows[item['id']]['source']} for item in classification['assignments'] if item['context'] == 'review']
        return {'revision': saved['revision'], 'ambiguous': ambiguous,
                'message': 'Placement draft saved for package review.' + (' Classifications are simulated.' if source['settings']['mode'] == 'simulated' else '')}, 'ready_for_review'

    def _finish(self, db, run_id, result, status):
        SQLiteRunStore(db).update_status(run_id, status)
        SQLitePlannerStore(db).update_outcome(run_id, json.dumps(result))
        self.conversations.finish(SQLitePlannerStore(db).conversations, run_id, result, status)

    def _propose_knowledge(self, unit: PlacementRepositories, run_id, source, call):
        args = call['arguments']
        if source.get('brief_intake') and (args.get('kind') != 'preference' or args.get('source_url') != ''):
            raise ValueError('Only the explicitly requested preference may be proposed from intake.')
        if source['settings'].get('mode') == 'openrouter' and source['settings'].get('prompt_version') not in ('campaign-planner-v10', BRIEF_MODEL_PROMPT):
            raise ValueError('Knowledge proposals require the current planner version.')
        if not permits(source, 'propose_knowledge'):
            return {'revision': source['revision'], 'message': 'Choose Changes · Knowledge proposal for a new request, or add the note in Knowledge base.',
                    'reply_version': REPLY_VERSION, 'reply_code': 'knowledge_not_authorized'}, 'needs_input'
        if set(args) != {'title', 'kind', 'text', 'source_url'}:
            raise ValueError('Send exact Knowledge proposal fields.')
        operation = package_fingerprint({'run_id': run_id, 'call_id': call['call_id'], 'kind': 'knowledge'})[:32]
        data = dict(args, action='save', id=operation, expected_version=0, operation_id=operation,
                    store_id=self.drafts._store_from(unit.drafts))
        record = self.owner.knowledge.command_from(unit, data, proposed_by_agent=True)
        return {'revision': source['revision'], 'knowledge_proposal': record,
                'message': 'Knowledge proposal saved. Review its exact text in Knowledge base before using it.',
                'reply_version': REPLY_VERSION, 'reply_code': 'knowledge_proposed'}, 'answered'

    def _tool(self, db, run_id, source, history, call, classified, captured_review=None):
        name, args = call['tool'], call['arguments']
        if source.get('scene_binding'):
            if name != 'save_scene_assessment' or set(args) != {'proposal'} or not permits(source, name):
                raise ValueError('Only a scene assessment proposal is available in this run.')
            return self.owner.scenes.assess_from(SQLitePlannerStore(db).placement_repositories.drafts,
                source['scene_binding'], run_id, args['proposal'], mode='model_proposal',
                **({'rubric':source['scene_rubric']} if source.get('scene_rubric') is not None else {}))
        if source.get('discovery_binding') and name not in {'read_campaign', 'discover_videos', 'ask_brief_question'}:
            raise ValueError('Only the scoped discovery tools are available in this run.')
        if source.get('brief_intake') and name not in {
                'read_campaign', 'respond', 'save_campaign_brief', 'prepare_campaign_handoff',
                'ask_brief_question', 'propose_knowledge', 'discover_videos'}:
            raise ValueError('This capability is unavailable in working-brief intake.')
        if source.get('brief_intake') and name == 'respond' and args.get('topic') != 'campaign_summary':
            raise ValueError('Use the current working-brief summary.')
        if source.get('settings', {}).get('charging_profile', '').startswith('preview-text-tools/') and name in {'review_performance', 'validate_campaign_setup'}:
            raise ValueError('This tool uses evaluation fixtures and is unavailable for live requests.')
        if name == 'classify_catalog' and source.get('settings', {}).get('charging_profile', '').startswith('preview-text-tools/'):
            from campaign_agent.placement_discovery import model_assignments
            return model_assignments(args, history, self.drafts._read(db)['brief']['contexts']), 'running'
        if name in {'read_campaign', 'inspect_catalog', 'classify_catalog', 'review_performance', 'load_experiment_evidence'} and args:
            raise ValueError('Unexpected fields')
        if name == 'discover_videos':
            if (not source.get('discovery_binding') or not permits(source,name) or set(args)!={'proposal'}
                    or not hasattr(self.owner,'agent_discovery')):
                raise ValueError('Use the scoped agent discovery capability.')
            return self.owner.agent_discovery.save_from(SQLitePlannerStore(db).placement_repositories.drafts,source,run_id,args['proposal'])
        if name == 'save_campaign_brief':
            structured = source['settings'].get('prompt_version') == BRIEF_MODEL_PROMPT
            if not permits(source, name) or (not structured and (args or source['settings']['mode'] != 'simulated')):
                raise ValueError('Working brief changes require a scoped internal draft request.')
            if structured and set(args) != {'proposal'}:
                raise ValueError('Supply a supported product-task proposal.')
            return self.drafts.save_brief_from(SQLitePlannerStore(db).placement_repositories.drafts, source, run_id,
                                               proposal=args['proposal'] if structured else None)
        if name == 'prepare_campaign_handoff':
            if args or not source.get('brief_intake') or not permits(source, name):
                raise ValueError('Prepare only this current working brief with draft access.')
            return self.drafts.save_brief_from(SQLitePlannerStore(db).placement_repositories.drafts, source, run_id, prepare=True)
        if name == 'ask_brief_question':
            questions = {'product_task': 'What product task should the viewer be able to try?',
                         'source_conflict': 'Reviewed sources conflict. Which reviewed version should guide this brief?',
                         'material_constraint': 'What material constraint should this brief use?'}
            if not source.get('brief_intake') or set(args) != {'reason'} or args['reason'] not in questions:
                raise ValueError('Choose a supported brief clarification.')
            return {'revision': source['revision'], 'message': questions[args['reason']],
                    'reply_version': 1, 'reply_code': 'brief_question'}, 'needs_input'
        if name == 'propose_knowledge':
            return self._propose_knowledge(SQLitePlannerStore(db).placement_repositories, run_id, source, call)
        if name == 'read_campaign':
            draft = self.drafts._read(db)
            package = self.drafts._package_review(db, self.drafts.campaign_id, draft['revision'])[0]['package']
            corrections = [self.owner.performance.correction_for_comparison(db, package, group['creative_version'])
                           for group in package['groups']]
            return {'brief': draft['brief'], 'policy': draft['policy'], 'revision': draft['revision'],
                    **({'knowledge_context': source['knowledge_context']} if 'knowledge_context' in source else {}),
                    **({'measurement_capabilities': self.owner.performance.measurement_capabilities()}
                       if source.get('settings', {}).get('mode') != 'openrouter'
                       or source['settings'].get('prompt_version') in ('campaign-planner-v9', 'campaign-planner-v10') else {}),
                    'draft_permission': source.get('draft_permission', 'none'),
                    'package_approved': self.drafts._package_review(db, self.drafts.campaign_id, draft['revision'])[0]['approval'] is not None,
                    'reporting_scenario': source.get('reporting_scenario', 'balanced'),
                    'instruction_test_id': source.get('instruction_test_id'),
                    'placements': [{key: row[key] for key in ('id', 'creative', 'source')} for row in draft['placements'][:30]],
                    'placement_count': len(draft['placements']), 'buyer_corrections': [item for item in corrections if item]}, 'running'
        if name == 'inspect_catalog':
            rows = self.catalogs.read(SQLitePlannerStore(db).catalogs, source['catalog_id'])
            return {'entries': [{**row, 'description': row['description'][:300], 'source_reference': row['source_reference'][:200]} for row in rows[:10]],
                    'total': len(rows), 'shown': min(10, len(rows))}, 'running'
        if name == 'validate_campaign_setup' and not args:
            revision = source['revision']
            try:
                setup = self.owner.setup.validate(self.drafts.campaign_id, revision,
                                                  source.get('fingerprint'), connection=db)
            except PackageConflict:
                return {'revision': revision, 'ambiguous': [], 'reply_version': REPLY_VERSION,
                        'reply_code': 'setup_package_required',
                        'message': 'Review and approve the current package before validating its setup.'}, 'needs_input'
            return {'revision': revision, 'ambiguous': [], 'reply_version': REPLY_VERSION,
                    'reply_code': 'setup_validated', 'setup_id': setup['id'],
                    'message': f'The simulated setup for revision {revision} is available in Campaign setup.'}, 'answered'
        if name == 'classify_catalog':
            return classified, 'running'
        if name == 'review_performance':
            return self.review_tools.review(db, source, captured_review)
        if (name == 'review_google_ads_delivery' and not args and source.get('delivery_request')
                and not source.get('delivery_next_test')):
            report = None
            if captured_review is not None:
                try:
                    report = self.owner.delivery.save(db, self.drafts.campaign_id, source['revision'],
                                                      source['fingerprint'], captured_review)
                except PackageConflict:
                    pass
            message = delivery_message(report) if report else (
                'Verify the current campaign setup in the workspace before reviewing delivery and tagged viewer activity.')
            return {'revision': source['revision'], 'ambiguous': [], 'message': message,
                    'reply_version': REPLY_VERSION, 'reply_code': 'google_ads_delivery',
                    'delivery_report_id': report['id'] if report else None}, 'answered' if report else 'needs_input'
        if name == 'recommend_delivery_next_test' and not args and source.get('delivery_next_test'):
            recommendation = None
            try:
                recommendation = self.owner.delivery.recommend(
                    self.drafts.campaign_id, source['revision'], source['fingerprint'],
                    source.get('delivery_report_id'), connection=db)
            except PackageConflict:
                pass
            message = recommendation_message(recommendation) if recommendation else (
                'Open the latest saved delivery review for this approved package and ask again.')
            return {'revision': source['revision'], 'ambiguous': [], 'message': message,
                    'reply_version': REPLY_VERSION, 'reply_code': 'delivery_next_test',
                    'delivery_report_id': recommendation['report_id'] if recommendation else None,
                    'delivery_recommendation_id': recommendation['id'] if recommendation else None}, (
                        'answered' if recommendation else 'needs_input')
        if name == 'load_experiment_evidence':
            return self.review_tools.load_experiment(db, source)
        if name == 'assess_instruction_experiment':
            return self.review_tools.assess_experiment(db, run_id, source, history, call)
        if name == 'prepare_next_test':
            return self.review_tools.prepare(db, run_id, source, history, call)
        if name == 'save_placement_draft' and set(args) in ({'video_ids'}, {'contexts'}):
            return self._save_placement_tool(SQLitePlannerStore(db).placement_repositories, source, history, call)
        if name == 'ask_clarification' and set(args) == {'reason'}:
            return clarification(args['reason'], source['revision']), 'needs_input'
        if name == 'respond' and source.get('settings', {}).get('charging_profile', '').startswith('preview-text-tools/'):
            from campaign_agent.agent.replies import model_reply
            return model_reply(args, source['revision']), 'answered'
        if name == 'respond' and set(args) == {'topic'}:
            if args['topic'] == 'performance_review':
                return self.review_tools.explain(db, source, history)
            if args['topic'] == 'experiment_review':
                return self.review_tools.explain_experiment(db, source, history)
            draft = self.drafts._read(db)
            approved = False
            if args['topic'] == 'approval_and_launch':
                approved = self.drafts._package_review(db, self.drafts.campaign_id, draft['revision'])[0]['approval'] is not None
            capabilities = self.owner.capabilities() if args['topic'] == 'capabilities' else None
            return reply(args['topic'], draft, approved=approved, capabilities=capabilities), 'answered'
        raise ValueError('Unknown tool')

    def read(self, run_id):
        self.owner.require("youtube:campaign.read")
        with self.read_storage.read() as records:
            self.owner.require("youtube:campaign.read")
            scope = PlannerRunScope(self.owner.scope.client_id, self.owner.scope.brand_id,
                                    self.owner.operator.id, self.owner.drafts.campaign_id)
            row = records.scoped_run_row(run_id, scope)
            if row is None:
                raise PermissionError("The run is unavailable to this operator.")
            request, status = row
            snapshot, outcome = records.job_result_row(run_id)
            source = json.loads(snapshot)
            turns = [{'position': position, 'state': state, 'inference': json.loads(receipt).get('inference') if receipt else None}
                     for position, state, receipt in records.turn_rows(run_id)]
            return {'run_id': run_id, 'request': request, 'status': status, 'steps': self._history(records, run_id),
                    'result': verified_result(json.loads(outcome), status) if outcome else None,
                    **({'diagnostics': trace_projection(run_id,status,source['settings'],records.inference_trace_rows(run_id))} if source['settings'].get('foreground') else {}),
                    'planner': {'session_id': source['session_id'], 'settings': source['settings'],
                                **({'knowledge_context': source['knowledge_context']} if 'knowledge_context' in source else {}),
                                'draft_permission': source.get('draft_permission', 'none'),
                                'execution': 'application' if source.get('delivery_request') else 'model',
                                'delivery_demo_scenario': source.get('delivery_demo_scenario'),
                                'routing': source['routing'], 'max_turns': source['max_turns'], 'turns': turns}}
