"""Scene evidence and proposed judgments, never media rights or effect authority."""
from copy import deepcopy
import re

from .plain_text import request_text
from .fingerprints import package_fingerprint
from .knowledge import content as knowledge_content

SCENE_CONTRACT = 'scene-assessment/v1'
VISUAL_CONTRACT = 'scene-assessment/v2'
CHOICES = {
    'task_fit': ['match', 'partial', 'no_match', 'unknown'],
    'interruption': ['proposed_break', 'disruptive', 'unknown'],
    'currency': ['supported', 'obsolete', 'unknown'],
    'reason': ['task_demonstrated', 'insufficient_evidence', 'no_task_match', 'workflow_outdated', 'disruptive'],
}
ASSESSMENT_SCHEMA = {'type': 'object', 'additionalProperties': False, 'properties': {
    **{k: {'type': 'string', 'enum': v} for k, v in CHOICES.items()},
    'cue_ids': {'type': 'array', 'maxItems': 6, 'items': {'type': 'string', 'maxLength': 32}}},
    'required': [*CHOICES, 'cue_ids']}
VISUAL_ASSESSMENT_SCHEMA = deepcopy(ASSESSMENT_SCHEMA)
VISUAL_ASSESSMENT_SCHEMA['properties']['frame_ids'] = {'type': 'array', 'maxItems': 2,
    'items': {'type': 'string', 'enum': ['frame-1', 'frame-2']}}
VISUAL_ASSESSMENT_SCHEMA['required'].append('frame_ids')


def evidence(value):
    fields = {'title', 'duration_ms', 'cues', 'rights'}
    if type(value) is not dict or set(value) != fields:
        raise ValueError('Supply a title, duration, timed cues and explicit rights for this media.')
    if len(request_text(value['title'])) > 120:
        raise ValueError('Keep the source title within 120 characters.')
    duration = value['duration_ms']
    if type(duration) is not int or not 1000 <= duration <= 600_000:
        raise ValueError('Use a source between one second and ten minutes.')
    cues = value['cues']
    if type(cues) is not list or not 1 <= len(cues) <= 40:
        raise ValueError('Supply 1–40 timed transcript cues.')
    end, ids = 0, set()
    for cue in cues:
        visual = type(cue) is dict and cue.get('kind') == 'visual_window'
        if (type(cue) is not dict or set(cue) != {'id', 'start_ms', 'end_ms', 'text'} | ({'kind','operator_description'} if visual else set())
                or not isinstance(cue['id'], str) or not re.fullmatch('[A-Za-z0-9_-]{1,32}', cue['id'])
                or cue['id'] in ids or type(cue['start_ms']) is not int or type(cue['end_ms']) is not int
                or not end <= cue['start_ms'] < cue['end_ms'] <= duration
                or (cue['text'] != '' if visual else len(request_text(cue['text'])) > 400)):
            raise ValueError('Use unique ordered cues within the media duration, with bounded plain text.')
        ids.add(cue['id']); end = cue['end_ms']
        request_text(cue['id'])
        if visual and len(request_text(cue['operator_description'])) > 400:
            raise ValueError('Describe a visual-only window in at most 400 characters; do not fabricate captions.')
    rights = value['rights']
    if (type(rights) is not dict or set(rights) != {'basis', 'reference', 'analysis', 'model_processing', 'preview', 'handoff', 'expires_at'}
            or rights['basis'] not in {'owned', 'creator_supplied', 'licensed'}
            or any(type(rights[k]) is not bool for k in ('analysis', 'model_processing', 'preview', 'handoff'))
            or len(request_text(rights['reference'])) > 400):
        raise ValueError('Record independent source rights and each permitted operation.')
    if rights['expires_at'] is not None and (type(rights['expires_at']) is not int or not 0 < rights['expires_at'] < 2**53):
        raise ValueError('Use an explicit rights expiry timestamp or null.')
    if not rights['analysis'] or not rights['preview']:
        raise PermissionError('Analysis and private preview permission are required.')
    return deepcopy(value)


def assessment(value, source):
    frames = source.get('frames')
    if type(value) is not dict or set(value) != {*CHOICES, 'cue_ids'} | ({'frame_ids'} if frames is not None else set()):
        raise ValueError('Use the exact scene judgment fields.')
    for key, choices in CHOICES.items():
        if value[key] not in choices:
            raise ValueError('Use supported scene judgment labels.')
    ids = value['cue_ids']
    known = [c['id'] for c in source['cues']]
    if (type(ids) is not list or len(ids) > 6 or any(type(x) is not str or x not in known for x in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError('Cite original cue IDs only.')
    indices = [known.index(x) for x in ids]
    if indices and indices != list(range(indices[0], indices[0] + len(indices))):
        raise ValueError('Choose a contiguous ordered transcript window.')
    selectable = value['task_fit'] == 'match' and value['interruption'] == 'proposed_break' and value['currency'] != 'obsolete'
    if selectable and (not ids or value['reason'] != 'task_demonstrated'):
        raise ValueError('A proposed match needs timed supporting evidence.')
    chosen = [c for c in source['cues'] if c['id'] in ids]
    if frames is not None:
        cited = value['frame_ids']
        known_frames = {f['id'] for f in frames}
        if (type(cited) is not list or len(cited) > 2
                or any(type(x) is not str or x not in known_frames for x in cited) or len(set(cited)) != len(cited)
                or selectable and (not cited or any(not chosen[0]['start_ms'] <= f['at_ms'] < chosen[-1]['end_ms']
                    for f in frames if f['id'] in cited))):
            raise ValueError('Cite sampled frames inside the supported timed window.')
    return {**deepcopy(value), 'selectable': selectable, 'grounding': 'timed_transcript_proposal',
            'start_ms': chosen[0]['start_ms'] if chosen else None,
            'end_ms': chosen[-1]['end_ms'] if chosen else None,
            'note': 'Transcript-grounded proposal. Visual task and natural break require operator preview; no viewer intent or outcome is inferred.'} | ({
            'grounding': 'sampled_frames_and_timed_windows',
            'note': 'Sampled-frame proposal. Unsampled motion and audio are unverified; preview the complete moment before judging interruption. No viewer intent or outcome is inferred.'} if frames is not None else {})


def baseline(source, brief):
    """An explicit lexical baseline; authored data is never a model-quality claim."""
    terms = {'narration', 'voice', 'clip', 'timing', 'generate', 'play'}
    goal = set(re.findall('[a-z]+', brief['task'].casefold()))
    cue = next((c for c in source['cues'] if len(set(re.findall('[a-z]+', c['text'].casefold())) & terms & goal) >= 2), None)
    return assessment(dict(task_fit='partial' if cue else 'unknown', interruption='unknown', currency='unknown',
                           reason='insufficient_evidence', cue_ids=[cue['id']] if cue else []), source)


def binding(artifact, source, inspection=None):
    return {'evidence_id': artifact['id'], 'evidence_fingerprint': package_fingerprint(source),
            'shortlist_id': artifact['shortlist_id'], 'brief_revision': artifact['brief_revision'],
            'contract': SCENE_CONTRACT} | ({'contract': VISUAL_CONTRACT, 'inspection_id': inspection['id'],
                'inspection_fingerprint': package_fingerprint(inspection['inspection'])} if inspection is not None else {})


def sampled_window(ids, source):
    if type(ids) is not list or not ids or len(ids) > 6 or any(type(i) is not str for i in ids):
        raise ValueError('Choose 1–6 contiguous timed evidence windows.')
    result = assessment(dict(task_fit='partial', interruption='unknown', currency='unknown',
        reason='insufficient_evidence', cue_ids=ids), source)
    start, end = result['start_ms'], result['end_ms']
    if end - start > 30_000:
        raise ValueError('Choose a brief scene window of at most thirty seconds for sampled inspection.')
    return [start, max(start, end - 250)] if end - start >= 500 else [start]


def creative_spec(value, now):
    if type(value) is not dict or set(value) != {'cta','destination_url','asset_refs','restrictions'}:
        raise ValueError('Record the CTA, destination, asset references and production restrictions.')
    cta, restrictions = request_text(value['cta']), request_text(value['restrictions'])
    if len(cta) > 120 or len(restrictions) > 400:
        raise ValueError('Keep the CTA within 120 characters and restrictions within 400.')
    url = value['destination_url']
    if not isinstance(url, str):
        raise ValueError('Use an optional HTTPS destination reference.')
    if url:
        request_text(url)
        if not url.startswith('https://'):
            raise ValueError('Use an HTTPS destination reference without credentials.')
        knowledge_content('Destination', 'reference', 'Operator-supplied destination; not verified.', url)
    assets = value['asset_refs']
    if type(assets) is not list or len(assets) > 10:
        raise ValueError('Record at most ten approved asset references.')
    ids = set()
    for asset in assets:
        if (type(asset) is not dict or set(asset) != {'id','sha256','approval_reference','rights_reference','expires_at'}
                or not isinstance(asset['sha256'], str) or not re.fullmatch('[0-9a-f]{64}', asset['sha256'])
                or len(request_text(asset['id'])) > 80 or asset['id'] in ids
                or len(request_text(asset['approval_reference'])) > 300 or len(request_text(asset['rights_reference'])) > 300):
            raise ValueError('Use unique asset references with exact hashes, approval and rights references.')
        ids.add(asset['id'])
        expiry = asset['expires_at']
        if expiry is not None and (type(expiry) is not int or not now < expiry < 2**53):
            raise ValueError('An asset reference has expired or has an invalid expiry.')
    return {**deepcopy(value), 'cta':cta, 'restrictions':restrictions}
