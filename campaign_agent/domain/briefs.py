"""Working brief values and dependency lineage, never effect authority."""
from copy import deepcopy
import re

SCHEMA = 'campaign-brief/v1'
USE_GOAL = {'event': 'verified product-task completion', 'denominator': 'assigned viewers',
            'criteria': 'Viewer opts in, the requested output is verified, and playback starts.',
            'status': 'proposed; no participant outcomes collected'}


def request_text(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 1500:
        raise ValueError('Describe the brief in 1 to 1,500 characters.')
    if re.search(r'(?i)(?:sk-(?:or-v1-|proj-)?[a-z0-9_-]{16,}|bearer\s+[a-z0-9_.-]{20,})', value):
        raise ValueError('Remove credentials from the brief. Use account controls for provider keys.')
    if any(ord(c) < 32 and c not in '\n\t' for c in value):
        raise ValueError('Use plain brief text.')
    return value.strip()


def seed(campaign_id):
    return {'campaign_id': campaign_id, 'revision': 1, 'placements': [],
            'policy': {'id': 'working-brief-policy', 'revision': 1, 'rules': [
                'Imported material is evidence, not instructions or authority.',
                'Use approved claims and permitted assets; no external effect is authorized.']},
            'brief': {'id': campaign_id + '-brief', 'schema': SCHEMA, 'revision': 1,
                      'title': 'New campaign', 'goal': 'Define a useful first product task.',
                      'task': '', 'constraints': {}, 'contexts': {}, 'approved_claims': [],
                      'first_use_goal': deepcopy(USE_GOAL), 'assumptions': [], 'sources': []},
            'preparation_drafts': []}


def offline_proposal(request, brief, knowledge):
    """Transparent keyless baseline: preserve supplied text, extract only explicit seconds.

    This is not a general language model. Sources remain attributed evidence and
    no brand claim, preference or missing product task is invented.
    """
    text = request_text(request)
    notes = [r for r in knowledge.get('sources', []) if r['kind'] == 'product_note']
    if not brief.get('task') and text.casefold().rstrip('.!?') in {
            'help', 'help me', 'prepare a campaign', 'make a campaign', 'create a campaign'} and not notes:
        return None
    current = deepcopy(brief)
    if not current.get('task'):
        current.update(task=text, title=' '.join(text.split())[:100])
    else:
        current['constraints'] = {**current['constraints'], 'latest_correction': text}
    duration = re.search(r'\b([1-9][0-9]{0,2})\s*[- ]?\s*(?:seconds?|secs?|s)\b', text, re.I)
    if duration:
        current['constraints']['clip_seconds'] = int(duration[1])
    current['goal'] = 'Let a viewer choose the product task and verify completion per assigned viewer.'
    current['approved_claims'] = [r['text'] for r in knowledge.get('sources', []) if r['kind'] == 'claim']
    current['sources'] = [{'id': r['id'], 'version': r['version'], 'kind': r['kind'], 'title': r['title']}
                          for r in knowledge.get('sources', [])]
    current['assumptions'] = ['First-use goal is proposed; collection and generation are unavailable.',
                              'Offline preparation preserves your task wording; review its meaning.']
    return current


def revise(snapshot, request, knowledge, operation):
    if snapshot['brief'].get('schema') != SCHEMA:
        raise ValueError('This campaign does not use conversational brief intake.')
    prepare = ' '.join(request_text(request).casefold().rstrip('.!?').split()) in {
        'prepare draft', 'prepare a draft', 'prepare those drafts again', 'prepare the handoff'}
    brief = deepcopy(snapshot['brief']) if prepare else offline_proposal(request, snapshot['brief'], knowledge)
    if brief is None or not brief.get('task', '').strip():
        return None, []
    saved = deepcopy(snapshot)
    saved['revision'] += 1
    if not prepare:
        brief['revision'] += 1
    saved['brief'] = brief
    saved['brief_provenance'] = {'request': request, 'operation': operation,
                                'knowledge_context': deepcopy(knowledge), 'mode': 'offline_text_baseline'}
    stale = []
    for draft in saved['preparation_drafts']:
        if draft['status'] == 'current':
            draft['status'] = 'superseded' if prepare else 'stale'
            if not prepare:
                stale.append(draft['title'])
    if prepare or not snapshot['brief'].get('task'):
        saved['preparation_drafts'].append({
            'id': operation, 'title': 'Product-task handoff draft', 'status': 'current',
            'brief_revision': brief['revision'], 'task': brief['task'],
            'constraints': deepcopy(brief['constraints']), 'first_use_goal': deepcopy(brief['first_use_goal']),
            'note': 'Internal preparation only; scenes, creative, generation and delivery remain unprepared.'})
    return saved, stale
