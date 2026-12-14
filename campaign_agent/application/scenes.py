"""One scoped scene draft/review/handoff path; no delivery or package approval."""
from copy import deepcopy
import hashlib
import json
import re

from campaign_agent.domain import scenes
from campaign_agent.domain import youtube_scenes, scene_rubric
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
        public = value.get('source_kind') == 'youtube_url'
        if public:
            youtube_scenes.validate_source(value,self.clock())
            candidate=self.shortlist(shortlist['id']).get(value['video_id'])
            if candidate is None:raise LookupError('The current public source metadata is unavailable. Refresh the shortlist and reattach.')
            youtube_scenes.duration_ms(candidate.get('duration'))
        else:
            scenes.evidence({k: value[k] for k in ('title', 'duration_ms', 'cues', 'rights')})
        if value['rights']['expires_at'] is not None and value['rights']['expires_at'] <= self.clock():
            raise PackageConflict('The source rights have expired.')
        if not public: self.store.media(self.scope(), key)
        if model and not value['rights']['model_processing']:
            raise PermissionError('External model processing is not permitted for this source.')
        if export and not value['rights']['handoff']:
            raise PermissionError('Creative handoff is not permitted for this source.')
        return item, value

    def _binding(self, current, item, value, inspection_id=None):
        inspected = None
        if inspection_id is not None:
            inspected = self.find(current, inspection_id, 'scene_inspection')
            if (inspected['status'] != 'current' or inspected['evidence_id'] != item['id']
                    or inspected['binding'] != scenes.binding(item, value)):
                raise PackageConflict('Inspect the current scene evidence before using sampled frames.')
        result=scenes.binding(item, value, inspected)
        if value.get('source_kind')=='youtube_url': result['contract']=youtube_scenes.CONTRACT
        return result

    def pin(self, key, *, model=False, inspection_id=None):
        with self.store.guard(), self.drafts._storage.read() as records:
            current = self.current(records, self.drafts.command_store())
            item, value = self.source(current, key, model=model)
            if model and inspection_id is None and any(c.get('kind') == 'visual_window' for c in value['cues']):
                raise ValueError('Inspect visual-only windows before requesting a frame-capable model assessment.')
            return self._binding(current, item, value, inspection_id)

    @staticmethod
    def frame_manifest(frames):
        return [{k: f[k] for k in ('id', 'requested_ms', 'at_ms', 'sha256', 'bytes')} for f in frames]

    @staticmethod
    def visual_evidence(value, inspected):
        return {**value, 'cues':[c for c in value['cues'] if c['id'] in inspected['inspection']['cue_ids']],
            'frames':inspected['inspection']['frames']}

    def frames(self, inspection_id, *, model=False):
        with self.store.guard():
            with self.drafts._storage.read() as records:
                current = self.current(records, self.drafts.command_store())
                inspected = self.find(current, inspection_id, 'scene_inspection')
                item, value = self.source(current, inspected['evidence_id'], model=model)
                self._binding(current, item, value, inspection_id)
            binding = self._binding(current, item, value, inspection_id)
        frames = self.store.frames(self.scope(), item['id'], [f['requested_ms'] for f in inspected['inspection']['frames']])
        if self.frame_manifest(frames) != inspected['inspection']['frames']:
            raise PackageConflict('The frame decoder or source changed. Save a fresh inspection.')
        if self.pin(item['id'], model=model, inspection_id=inspection_id) != binding:
            raise PackageConflict('The scene changed during frame decoding.')
        return frames

    def model_evidence(self, binding, *, images=True):
        with self.store.guard():
            current = self.pin(binding['evidence_id'], model=True, inspection_id=binding.get('inspection_id'))
            if current != binding:
                raise PackageConflict('The scene evidence changed. Start a fresh assessment.')
            source = self.store.read(self.scope(), binding['evidence_id'])
            if source.get('source_kind')=='youtube_url':
                result={k:source[k] for k in ('url','video_id','duration_ms','source_kind')}
                with self.drafts._storage.read() as records:
                    item=self.find(self.current(records,self.drafts.command_store()),binding['evidence_id'])
                candidate=self.shortlist(item['shortlist_id'])[source['video_id']]
                result['_validation_duration_ms']=youtube_scenes.duration_ms(candidate.get('duration'))
                return result
            # Neither API metadata nor source paths/rights prose are model input.
            result = {k: source[k] for k in ('duration_ms', 'cues')}
            if binding.get('inspection_id'):
                with self.drafts._storage.read() as records:
                    inspected = self.find(self.current(records, self.drafts.command_store()), binding['inspection_id'])
                    result['cues'] = self.visual_evidence(source, inspected)['cues']
                result['frames'] = inspected['inspection']['frames']
        if binding.get('inspection_id') and images:
            result['frames'] = self.frames(binding['inspection_id'], model=True)
        return result

    def assess_from(self, records, binding, operation, proposal, *, mode, rubric=None):
        if rubric is not None:scene_rubric.validate(rubric)
        current = self.current(records, self.drafts._store_from(records))
        item, value = self.source(current, binding['evidence_id'], model=mode == 'model_proposal')
        if self._binding(current, item, value, binding.get('inspection_id')) != binding:
            raise PackageConflict('Scene evidence changed before the assessment could be saved.')
        validation = value
        if binding.get('inspection_id'):
            validation = self.visual_evidence(value, self.find(current, binding['inspection_id']))
        public=value.get('source_kind')=='youtube_url'
        if public:
            candidate=self.shortlist(item['shortlist_id'])[value['video_id']]
            validation={**value,'duration_ms':youtube_scenes.duration_ms(candidate.get('duration'))}
        results=youtube_scenes.results(proposal,validation) if public else [scenes.assessment(proposal, validation)]
        saved = deepcopy(current); saved['revision'] += 1
        for index,result in enumerate(results):
            artifact = {'id': operation if index==0 else digest([operation,index])[:32],
                'kind': 'scene_assessment', 'title': 'YouTube video scene proposal' if public else 'Grounded scene assessment',
                'status': 'current', 'evidence_id': item['id'], 'binding': binding,
                'brief_revision': current['brief']['revision'], 'mode': mode, 'result': result,
                **({'scan_id':operation,'provider_evidence':{'input_mode':'youtube_url','requested_processing':'static',
                    'actual_processing':'unverified','temporal_coverage':'unknown'}} if public else {})}
            if rubric is not None:artifact['analysis_rubric']=scene_rubric.validate(rubric)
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
                if (type(command) is dict and command.get('action') in {'example', 'attach', 'attach_url'}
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
                  'attach_url':{'shortlist_id','video_id','permission_reference','expires_at'},
                  'assess': {'evidence_id'}, 'propose': {'evidence_id', 'proposal'},
                  'inspect': {'evidence_id', 'cue_ids'}, 'propose_visual': {'evidence_id', 'inspection_id', 'proposal'},
                  'configure_handoff': {'review_id','specification'},
                  'review': {'assessment_id', 'decision', 'previewed', 'claim_indices'}, 'export': {'review_id'},
                  'forget': {'evidence_id'}, 'recover': set()}
        if (type(command) is not dict or command.get('action') not in extras
                or set(command) != common | extras[command['action']]
                or not isinstance(command['operation_id'], str) or not re.fullmatch('[0-9a-f]{32}', command['operation_id'])
                or type(command['revision']) is not int or command['revision'] < 1):
            raise ValueError('Use an exact scene command and original operation/store/revision.')
        action, operation = command['action'], command['operation_id']
        captured = None
        if action == 'inspect':
            # Decode bounded local frames outside a native transaction. The
            # enclosing file guard keeps source mutation ordered with admission.
            with self.drafts._storage.read() as records:
                current = self.current(records, command['store_id'], command['revision'])
                original = next((x for x in current['preparation_drafts'] if x['id'] == operation), None)
                if original:
                    if original.get('input_hash') != digest(command):
                        raise PackageConflict('This scene operation belongs to different original input.')
                    return
                item, value = self.source(current, command['evidence_id'])
                times = scenes.sampled_window(command['cue_ids'], value)
            captured = self.frame_manifest(self.store.frames(self.scope(), item['id'], times))
            window = [c for c in value['cues'] if c['id'] in command['cue_ids']]
            if any(not window[0]['start_ms'] <= f['at_ms'] < window[-1]['end_ms'] for f in captured):
                raise ValueError('The decoder could not sample frames inside this exact window.')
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
            if action in {'attach', 'example', 'attach_url'}:
                shortlist = self.find(current, command['shortlist_id'], 'video_shortlist')
                if shortlist['status'] != 'current':
                    raise PackageConflict('Select a current shortlist before attaching evidence.')
                # Hydrated read only: no API dispatch or transfer into model input.
                candidates = self.shortlist(shortlist['id'])
                if command['video_id'] not in candidates:
                    raise ValueError('Choose an available candidate from this exact shortlist.')
                if action == 'attach_url':
                    if sum(x.get('source_kind')=='youtube_url' and x.get('status')=='current' for x in current['preparation_drafts'])>=3:
                        raise ValueError('Keep at most three current sources; withdraw an old source before adding another.')
                    candidate=candidates[command['video_id']]
                    youtube_scenes.duration_ms(candidate.get('duration'))
                    value=youtube_scenes.source(command['video_id'],600000,
                        command['permission_reference'],command['expires_at'],self.clock())
                    self.store.put_reference(self.scope(),operation,value)
                elif action == 'example':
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
                if action!='attach_url': value.update(media_sha256=hashlib.sha256(media).hexdigest(), video_id=command['video_id'])
                if value['rights']['expires_at'] is not None and value['rights']['expires_at'] <= self.clock():
                    raise PermissionError('The source rights have expired.')
                if action!='attach_url': self.store.put(self.scope(), operation, value, media)
                for prior in saved['preparation_drafts']:
                    if prior.get('kind') == 'scene_evidence' and prior['status'] == 'current':
                        try: previous = self.store.read(self.scope(), prior['id'])
                        except LookupError: continue
                        if previous['video_id'] == command['video_id']:
                            prior['status'] = 'superseded'
                            for dependent in saved['preparation_drafts']:
                                if dependent.get('evidence_id') == prior['id']: dependent['status'] = 'stale'
                artifact.update(kind='scene_evidence', title='Permitted scene evidence', shortlist_id=shortlist['id'])
                if action=='attach_url': artifact['source_kind']='youtube_url'
            elif action == 'inspect':
                item, value = self.source(current, command['evidence_id'])
                artifact.update(kind='scene_inspection', title='Sampled scene frames', evidence_id=item['id'],
                    binding=scenes.binding(item, value), inspection={'algorithm':'ffmpeg-scale320-jpeg7/v1',
                        'cue_ids':command['cue_ids'], 'frames':captured, 'coverage':'Two still frames at the window boundaries; unsampled motion and audio remain unverified.'})
            elif action in {'assess', 'propose', 'propose_visual'}:
                item, value = self.source(current, command['evidence_id'])
                if value.get('source_kind')=='youtube_url':
                    raise ValueError('Public YouTube references require the dedicated Gemini video scan, not a transcript proposal.')
                proposal = command.get('proposal')
                binding = self._binding(current, item, value, command.get('inspection_id'))
                mode = 'operator_proposal' if action != 'assess' else 'transcript_rules_baseline'
                if action == 'propose_visual':
                    value = self.visual_evidence(value, self.find(current, command['inspection_id']))
                if action == 'assess':
                    proposal = scenes.baseline(value, current['brief'])
                    proposal = {k: proposal[k] for k in scenes.ASSESSMENT_SCHEMA['required']}
                    task = current['brief']['task'].casefold()
                    if value['authored_example'] and 'narration' in task and 'clip' in task and current['brief']['constraints'].get('clip_seconds', 8) == 8:
                        mode = 'authored_example'
                        proposal = dict(task_fit='match', interruption='proposed_break', currency='unknown',
                                        reason='task_demonstrated', cue_ids=['task', 'break'])
                artifact.update(kind='scene_assessment', title='Grounded scene assessment', evidence_id=item['id'],
                                binding=binding, mode=mode, result=scenes.assessment(proposal, value))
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
                if assessed['status'] != 'current' or assessed['binding'] != self._binding(current, item, value, assessed['binding'].get('inspection_id')):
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
                    if prior.get('kind') in {'creative_handoff','creative_spec'} and prior.get('assessment_id') == assessed['id']:
                        prior['status'] = 'stale'
                artifact.update(kind='scene_review', title='Scene review', evidence_id=item['id'],
                                assessment_id=assessed['id'], decision=command['decision'], binding=assessed['binding'], claim_indices=indices)
            elif action in {'configure_handoff', 'export'}:
                reviewed = self.find(current, command['review_id'], 'scene_review')
                assessed = self.find(current, reviewed['assessment_id'], 'scene_assessment')
                item, value = self.source(current, reviewed['evidence_id'], export=True)
                if (reviewed['status'] != 'current' or reviewed['decision'] != 'select' or assessed['status'] != 'current'
                        or reviewed['binding'] != self._binding(current, item, value, reviewed['binding'].get('inspection_id'))):
                    raise PackageConflict('Select a current reviewed scene before exporting the handoff.')
                if action == 'configure_handoff':
                    specification = scenes.creative_spec(command['specification'], self.clock())
                    for prior in saved['preparation_drafts']:
                        if prior.get('assessment_id') == assessed['id']:
                            if prior['kind'] == 'creative_spec': prior['status'] = 'superseded'
                            if prior['kind'] == 'creative_handoff': prior['status'] = 'stale'
                    artifact.update(kind='creative_spec', title='Creative production references', evidence_id=item['id'],
                        assessment_id=assessed['id'], review_id=reviewed['id'], binding=reviewed['binding'], specification=specification)
                    saved['preparation_drafts'].append(artifact)
                    self.append(unit.drafts, saved); unit.commit()
                    return
                specification = next((x for x in reversed(current['preparation_drafts'])
                    if x.get('kind') == 'creative_spec' and x['status'] == 'current' and x['review_id'] == reviewed['id']), None)
                if specification:
                    scenes.creative_spec(specification['specification'], self.clock())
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
                if reviewed['binding'].get('inspection_id'):
                    artifact['handoff']['scene']['frame_ids'] = assessed['result']['frame_ids']
                    artifact['handoff']['sampled_evidence'] = deepcopy(self.find(current, reviewed['binding']['inspection_id'])['inspection'])
                if assessed.get('analysis_rubric') is not None:
                    artifact['handoff']['analysis_rubric']=scene_rubric.validate(assessed['analysis_rubric'])
                if value.get('source_kind')=='youtube_url':
                    artifact['handoff'].pop('media_sha256',None)
                    artifact['handoff'].update(source_url=value['url'],source_version=value['source_version'],
                        video_analysis=deepcopy(assessed.get('provider_evidence',{})),
                        timestamp_authority='Model-proposed intervals; operator playback review required. Publisher media bytes are not version-verified.')
                if specification:
                    spec = specification['specification']
                    artifact['handoff'].update(schema='creative-scene-handoff/v2', specification_id=specification['id'],
                        specification_fingerprint=digest(spec), cta=spec['cta'], destination={'url':spec['destination_url'],
                            'task':current['brief']['task'], 'verification':'Operator reference only; availability and product outcome not verified.'},
                        approved_production_assets=deepcopy(spec['asset_refs']), production_restrictions=spec['restrictions'],
                        asset_authority='Operator-attested approval/rights references. No asset-byte or approval-system verification; no production grant.',
                        production_readiness='References recorded; verify assets, approvals and destination before production. This remains an unapproved production brief.')
            saved['preparation_drafts'].append(artifact)
            self.append(unit.drafts, saved); unit.commit()

    def project(self, current):
        result = []
        if not any(x.get('kind') in {'scene_evidence', 'scene_inspection', 'scene_assessment', 'scene_review', 'creative_spec', 'creative_handoff'} for x in current['preparation_drafts']):
            return result
        with self.store.guard():
            for item in current['preparation_drafts']:
                if item.get('kind') not in {'scene_evidence', 'scene_inspection', 'scene_assessment', 'scene_review', 'creative_spec', 'creative_handoff'}:
                    continue
                projected = deepcopy(item)
                key = item['id'] if item['kind'] == 'scene_evidence' else item['evidence_id']
                try:
                    source, value = self.source(current, key, export=item['kind'] == 'creative_handoff')
                    if item.get('binding'):
                        self._binding(current, source, value, item['binding'].get('inspection_id'))
                    spec = item if item['kind'] == 'creative_spec' else (self.find(current, item['handoff']['specification_id'])
                        if item.get('handoff', {}).get('specification_id') else None)
                    if spec:
                        if spec['status'] != 'current': raise PackageConflict('The creative references changed.')
                        scenes.creative_spec(spec['specification'], self.clock())
                    projected['availability'] = 'available'
                    if item['kind'] == 'scene_evidence':
                        projected['source'] = {k: value[k] for k in ('title', 'duration_ms', 'cues', 'rights', 'media_sha256', 'authored_example', 'video_id')}
                        if value.get('source_kind')=='youtube_url':
                            projected['source'].update({k:value[k] for k in ('source_kind','url','source_version','coverage')})
                    if item.get('status') != 'current': projected.pop('handoff', None)
                    if projected.get('handoff'):
                        projected['handoff']['source_permissions'] = deepcopy(value['rights'])
                except (LookupError, PackageConflict, PermissionError, ValueError, KeyError):
                    projected.update(availability='unavailable', status='stale')
                    projected.pop('handoff', None)
                result.append(projected)
        return result
