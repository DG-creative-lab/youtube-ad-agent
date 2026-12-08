"""One scoped scene draft/review/handoff path; no delivery or package approval."""
from copy import deepcopy
import hashlib
import json
import re

from campaign_agent.domain import scenes
from campaign_agent.domain.briefs import SCHEMA
from campaign_agent.domain.errors import PackageConflict
from campaign_agent.domain.fingerprints import package_fingerprint as digest
from campaign_agent.ports.scene_evidence import SceneEvidenceStore


class CampaignScenes:
    def __init__(self, drafts, store: SceneEvidenceStore, current_sources, shortlist, example, clock):
        self.drafts, self.store, self.current_sources = drafts, store, current_sources
        self.shortlist, self.example = shortlist, example
        self.clock = clock

    def scope(self):
        return digest({'store': self.drafts.command_store(), 'campaign': self.drafts.campaign_id})

    def current(self, records, store_id, revision=None, *, check_sources=True):
        self.drafts.require('youtube:campaign.read'); self.drafts.require('youtube:campaign.draft')
        self.drafts._require_store(records, store_id)
        current = self.drafts.read_from(records)
        if current['brief'].get('schema') != SCHEMA or not current['brief'].get('task'):
            raise ValueError('Save a product task before assessing scenes.')
        if revision is not None and current['revision'] != revision:
            raise PackageConflict('The campaign changed. Reopen before preparing this scene.')
        if check_sources and {(r['id'], r['version']) for r in current['brief'].get('sources', [])} != self.current_sources():
            raise PackageConflict('Reviewed sources changed. Correct the brief before assessing scenes.')
        return current

    @staticmethod
    def find(current, key, kind=None):
        item = next((x for x in current['preparation_drafts'] if x['id'] == key), None)
        if item is None or kind and item.get('kind') != kind:
            raise LookupError('This scene artifact is unavailable in this campaign.')
        return item

    def source(self, current, key, *, model=False, export=False):
        item = self.find(current, key, 'scene_evidence')
        shortlist = self.find(current, item['shortlist_id'], 'video_shortlist')
        if (item['status'] != 'current' or shortlist['status'] != 'current'
                or item['brief_revision'] != current['brief']['revision']):
            raise PackageConflict('Scene evidence is stale. Attach it against the current brief and shortlist.')
        value = self.store.read(self.scope(), key)
        scenes.evidence({k: value[k] for k in ('title', 'duration_ms', 'cues', 'rights')})
        if value['rights']['expires_at'] is not None and value['rights']['expires_at'] <= self.clock():
            raise PackageConflict('The source rights have expired.')
        self.store.media(self.scope(), key)
        if model and not value['rights']['model_processing']:
            raise PermissionError('External model processing is not permitted for this source.')
        if export and not value['rights']['handoff']:
            raise PermissionError('Creative handoff is not permitted for this source.')
        return item, value

    def pin(self, key, *, model=False):
        with self.store.guard(), self.drafts._storage.read() as records:
            current = self.current(records, self.drafts.command_store())
            item, value = self.source(current, key, model=model)
            return scenes.binding(item, value)

    def model_evidence(self, binding):
        current = self.pin(binding['evidence_id'], model=True)
        if current != binding:
            raise PackageConflict('The scene evidence changed. Start a fresh assessment.')
        source = self.store.read(self.scope(), binding['evidence_id'])
        # Neither API metadata nor source paths/rights prose are model input.
        return {k: source[k] for k in ('duration_ms', 'cues')}

    def assess_from(self, records, binding, operation, proposal, *, mode):
        current = self.current(records, self.drafts._store_from(records))
        item, value = self.source(current, binding['evidence_id'], model=mode == 'model_proposal')
        if scenes.binding(item, value) != binding:
            raise PackageConflict('Scene evidence changed before the assessment could be saved.')
        result = scenes.assessment(proposal, value)
        saved = deepcopy(current); saved['revision'] += 1
        artifact = {'id': operation, 'kind': 'scene_assessment', 'title': 'Grounded scene assessment',
            'status': 'current', 'evidence_id': item['id'], 'binding': binding,
            'brief_revision': current['brief']['revision'], 'mode': mode, 'result': result}
        saved['preparation_drafts'].append(artifact)
        self.append(records, saved)
        return {'revision': saved['revision'], 'message': 'Scene assessment saved. Review its timed evidence and preview before selecting a moment.',
                'scene_assessment_id': operation, 'reply_version': 1, 'reply_code': 'scene_assessed'}, 'ready_for_review'

    def append(self, records, saved):
        raw = json.dumps(saved)
        if len(raw.encode()) > 2_000_000 or len(saved['preparation_drafts']) > 100:
            raise ValueError('This campaign has reached its bounded draft allowance.')
        self.drafts.require('youtube:campaign.draft')
        records.append_snapshot(self.drafts.campaign_id, saved['revision'], raw)
        self.drafts.require('youtube:campaign.draft')

    def command(self, command):
        with self.store.guard():
            try:
                return self._command(command)
            except BaseException:
                # An erasable file must not survive an acknowledged native
                # rollback with no reference through which its owner can erase it.
                if (type(command) is dict and command.get('action') in {'example', 'attach'}
                        and isinstance(command.get('operation_id'), str)
                        and re.fullmatch('[0-9a-f]{32}', command['operation_id'])):
                    try:
                        with self.drafts._storage.read() as records:
                            saved = self.drafts.read_from(records)
                        key = command['operation_id']
                        if not any(x['id'] == key for x in saved['preparation_drafts']):
                            self.store.discard_unreferenced(self.scope(), key)
                    except Exception:
                        pass  # An uncertain native outcome never deletes possibly committed media.
                raise

    def _command(self, command):
        common = {'action', 'operation_id', 'store_id', 'revision'}
        extras = {'example': {'shortlist_id', 'video_id'}, 'attach': {'shortlist_id', 'video_id', 'evidence', 'media_base64'},
                  'assess': {'evidence_id'}, 'propose': {'evidence_id', 'proposal'},
                  'review': {'assessment_id', 'decision', 'previewed', 'claim_indices'}, 'export': {'review_id'},
                  'forget': {'evidence_id'}, 'recover': set()}
        if (type(command) is not dict or command.get('action') not in extras
                or set(command) != common | extras[command['action']]
                or not isinstance(command['operation_id'], str) or not re.fullmatch('[0-9a-f]{32}', command['operation_id'])
                or type(command['revision']) is not int or command['revision'] < 1):
            raise ValueError('Use an exact scene command and original operation/store/revision.')
        action, operation = command['action'], command['operation_id']
        with self.store.guard(), self.drafts._storage.write() as unit:
            current = self.current(unit.drafts, command['store_id'], check_sources=action not in {'forget', 'recover'})
            original = next((x for x in current['preparation_drafts'] if x['id'] == operation), None)
            if original:
                if action != 'recover' and original.get('input_hash') != digest(command):
                    raise PackageConflict('This scene operation belongs to different original input.')
                return
            if action == 'recover':
                # The scoped native read confirms absence while the file guard
                # excludes an attachment writer committing this operation.
                self.store.discard_unreferenced(self.scope(), operation)
                raise LookupError('The original scene command has not been saved. Reattach or retry the intended action.')
            if current['revision'] != command['revision']:
                raise PackageConflict('The campaign changed. Reopen before preparing this scene.')
            saved = deepcopy(current); saved['revision'] += 1
            artifact = {'id': operation, 'kind': 'scene_receipt', 'title': 'Scene operation receipt', 'status': 'current',
                        'input_hash': digest(command), 'brief_revision': current['brief']['revision']}
            if action in {'attach', 'example'}:
                shortlist = self.find(current, command['shortlist_id'], 'video_shortlist')
                if shortlist['status'] != 'current':
                    raise PackageConflict('Select a current shortlist before attaching evidence.')
                # Hydrated read only: no API dispatch or transfer into model input.
                candidates = self.shortlist(shortlist['id'])
                if command['video_id'] not in candidates:
                    raise ValueError('Choose an available candidate from this exact shortlist.')
                if action == 'example':
                    if command['video_id'] != 'demoEdit001' or shortlist['result']['source'] != 'authored_fixture':
                        raise ValueError('The original tutorial example belongs only to the fictional editing candidate.')
                    value, media = self.example()
                    value = scenes.evidence(value)
                    value['authored_example'] = True
                else:
                    value = scenes.evidence(command['evidence'])
                    if not isinstance(command['media_base64'], str) or len(command['media_base64']) > 4_000_000:
                        raise ValueError('Use an MP4 up to 3 MB.')
                    media = self.store.decode(command['media_base64'])
                    value['authored_example'] = False
                value.update(media_sha256=hashlib.sha256(media).hexdigest(), video_id=command['video_id'])
                if value['rights']['expires_at'] is not None and value['rights']['expires_at'] <= self.clock():
                    raise PermissionError('The source rights have expired.')
                self.store.put(self.scope(), operation, value, media)
                for prior in saved['preparation_drafts']:
                    if prior.get('kind') == 'scene_evidence' and prior['status'] == 'current':
                        try: previous = self.store.read(self.scope(), prior['id'])
                        except LookupError: continue
                        if previous['video_id'] == command['video_id']:
                            prior['status'] = 'superseded'
                            for dependent in saved['preparation_drafts']:
                                if dependent.get('evidence_id') == prior['id']: dependent['status'] = 'stale'
                artifact.update(kind='scene_evidence', title='Permitted scene evidence', shortlist_id=shortlist['id'])
            elif action in {'assess', 'propose'}:
                item, value = self.source(current, command['evidence_id'])
                proposal = command.get('proposal')
                mode = 'operator_proposal' if action == 'propose' else 'transcript_rules_baseline'
                if action == 'assess':
                    proposal = scenes.baseline(value, current['brief'])
                    proposal = {k: proposal[k] for k in scenes.ASSESSMENT_SCHEMA['required']}
                    task = current['brief']['task'].casefold()
                    if value['authored_example'] and 'narration' in task and 'clip' in task and current['brief']['constraints'].get('clip_seconds', 8) == 8:
                        mode = 'authored_example'
                        proposal = dict(task_fit='match', interruption='proposed_break', currency='unknown',
                                        reason='task_demonstrated', cue_ids=['task', 'break'])
                artifact.update(kind='scene_assessment', title='Grounded scene assessment', evidence_id=item['id'],
                                binding=scenes.binding(item, value), mode=mode, result=scenes.assessment(proposal, value))
            elif action == 'forget':
                item = self.find(current, command['evidence_id'], 'scene_evidence')
                self.store.forget(self.scope(), item['id'])
                for prior in saved['preparation_drafts']:
                    if prior['id'] == item['id'] or prior.get('evidence_id') == item['id']:
                        prior['status'] = 'stale'
                artifact['evidence_id'] = item['id']
            elif action == 'review':
                assessed = self.find(current, command['assessment_id'], 'scene_assessment')
                item, value = self.source(current, assessed['evidence_id'])
                if assessed['status'] != 'current' or assessed['binding'] != scenes.binding(item, value):
                    raise PackageConflict('Review the current assessment and evidence.')
                if command['decision'] not in {'select', 'reject'} or type(command['previewed']) is not bool:
                    raise ValueError('Select or reject this exact scene proposal.')
                if command['decision'] == 'select' and (not command['previewed'] or not assessed['result']['selectable']):
                    raise ValueError('Preview a supported proposed moment before selecting it.')
                indices = command['claim_indices']
                if (type(indices) is not list or len(indices) > 10 or any(type(i) is not int or not 0 <= i < len(current['brief']['approved_claims']) for i in indices)
                        or len(set(indices)) != len(indices) or command['decision'] == 'reject' and indices):
                    raise ValueError('Select exact current approved claims for this scene, or none.')
                # A later decision supersedes an earlier selection of this assessment.
                for prior in saved['preparation_drafts']:
                    if prior.get('kind') == 'scene_review' and prior.get('assessment_id') == assessed['id']:
                        prior['status'] = 'superseded'
                    if prior.get('kind') == 'creative_handoff' and prior.get('assessment_id') == assessed['id']:
                        prior['status'] = 'stale'
                artifact.update(kind='scene_review', title='Scene review', evidence_id=item['id'],
                                assessment_id=assessed['id'], decision=command['decision'], binding=assessed['binding'], claim_indices=indices)
            elif action == 'export':
                reviewed = self.find(current, command['review_id'], 'scene_review')
                assessed = self.find(current, reviewed['assessment_id'], 'scene_assessment')
                item, value = self.source(current, reviewed['evidence_id'], export=True)
                if (reviewed['status'] != 'current' or reviewed['decision'] != 'select' or assessed['status'] != 'current'
                        or reviewed['binding'] != scenes.binding(item, value)):
                    raise PackageConflict('Select a current reviewed scene before exporting the handoff.')
                artifact.update(kind='creative_handoff', title='Reviewed creative production brief', evidence_id=item['id'],
                    assessment_id=assessed['id'], review_id=reviewed['id'], binding=reviewed['binding'],
                    handoff={'schema': 'creative-scene-handoff/v1', 'approval': 'unapproved_production_brief',
                        'handoff_id': operation, 'campaign_revision': saved['revision'], 'review_id': reviewed['id'],
                        'assessment_id': assessed['id'], 'evidence_binding': reviewed['binding'], 'brief_fingerprint': digest(current['brief']),
                        'campaign_id': self.drafts.campaign_id, 'brief_revision': current['brief']['revision'],
                        'objective': deepcopy(current['brief']['first_use_goal']), 'product_task': current['brief']['task'],
                        'supported_claims': [current['brief']['approved_claims'][i] for i in reviewed['claim_indices']],
                        'claims_authority': 'Operator selected exact approved Knowledge wording for this scene; no automatic claim verification.',
                        'production_readiness': 'Needs approved product assets, claim wording and a working destination before production.',
                        'approved_production_assets': [],
                        'cut_instructions': [
                            {'variant': 'generic', 'opening': 'Introduce the proposed product task without referencing the tutorial.',
                             'proof': 'Use separately approved product footage to demonstrate the same task and output.'},
                            {'variant': 'contextual', 'opening': 'Connect to the task demonstrated in the reviewed scene.',
                             'proof': 'Use separately approved product footage to show that task on a comparable permitted example.'}],
                        'cta': 'Choose to try this product task; skip and resume remain available.',
                        'scene': {k: assessed['result'][k] for k in ('start_ms', 'end_ms', 'cue_ids')},
                        'source_reference': item['id'], 'media_sha256': value['media_sha256'],
                        'asset_use': 'Private source preview and creative specification only; no redistribution or production rights are implied.',
                        'test': 'Propose two cuts within each of two contexts, assigned before click. Hold destination and timing fixed; verified first use per assigned viewer is primary. Report uncertainty and disruption.',
                        'limits': 'No playable, generation, campaign approval, YouTube timestamp delivery or spend is enabled.'})
            saved['preparation_drafts'].append(artifact)
            self.append(unit.drafts, saved); unit.commit()

    def project(self, current):
        result = []
        if not any(x.get('kind') in {'scene_evidence', 'scene_assessment', 'scene_review', 'creative_handoff'} for x in current['preparation_drafts']):
            return result
        with self.store.guard():
            for item in current['preparation_drafts']:
                if item.get('kind') not in {'scene_evidence', 'scene_assessment', 'scene_review', 'creative_handoff'}:
                    continue
                projected = deepcopy(item)
                key = item['id'] if item['kind'] == 'scene_evidence' else item['evidence_id']
                try:
                    _, value = self.source(current, key, export=item['kind'] == 'creative_handoff')
                    projected['availability'] = 'available'
                    if item['kind'] == 'scene_evidence':
                        projected['source'] = {k: value[k] for k in ('title', 'duration_ms', 'cues', 'rights', 'media_sha256', 'authored_example', 'video_id')}
                    if item.get('status') != 'current': projected.pop('handoff', None)
                except (LookupError, PackageConflict, PermissionError, ValueError, KeyError):
                    projected.update(availability='unavailable', status='stale')
                    projected.pop('handoff', None)
                result.append(projected)
        return result
