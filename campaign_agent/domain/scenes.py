"""Scene evidence and proposed judgments, never media rights or effect authority."""
from copy import deepcopy
import re

from .plain_text import request_text
from .fingerprints import package_fingerprint

SCENE_CONTRACT = 'scene-assessment/v1'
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
        if (type(cue) is not dict or set(cue) != {'id', 'start_ms', 'end_ms', 'text'}
                or not isinstance(cue['id'], str) or not re.fullmatch('[A-Za-z0-9_-]{1,32}', cue['id'])
                or cue['id'] in ids or type(cue['start_ms']) is not int or type(cue['end_ms']) is not int
                or not end <= cue['start_ms'] < cue['end_ms'] <= duration
                or len(request_text(cue['text'])) > 400):
            raise ValueError('Use unique ordered cues within the media duration, with bounded plain text.')
        ids.add(cue['id']); end = cue['end_ms']
        request_text(cue['id'])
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
    if type(value) is not dict or set(value) != {*CHOICES, 'cue_ids'}:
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
    return {**deepcopy(value), 'selectable': selectable, 'grounding': 'timed_transcript_proposal',
            'start_ms': chosen[0]['start_ms'] if chosen else None,
            'end_ms': chosen[-1]['end_ms'] if chosen else None,
            'note': 'Transcript-grounded proposal. Visual task and natural break require operator preview; no viewer intent or outcome is inferred.'}


def baseline(source, brief):
    """An explicit lexical baseline; authored data is never a model-quality claim."""
    terms = {'narration', 'voice', 'clip', 'timing', 'generate', 'play'}
    goal = set(re.findall('[a-z]+', brief['task'].casefold()))
    cue = next((c for c in source['cues'] if len(set(re.findall('[a-z]+', c['text'].casefold())) & terms & goal) >= 2), None)
    return assessment(dict(task_fit='partial' if cue else 'unknown', interruption='unknown', currency='unknown',
                           reason='insufficient_evidence', cue_ids=[cue['id']] if cue else []), source)


def binding(artifact, source):
    return {'evidence_id': artifact['id'], 'evidence_fingerprint': package_fingerprint(source),
            'shortlist_id': artifact['shortlist_id'], 'brief_revision': artifact['brief_revision'],
            'contract': SCENE_CONTRACT}
