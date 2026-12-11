"""Public publisher identities and proposed intervals; no ownership or delivery grant."""
from copy import deepcopy
import re

from .plain_text import request_text
from .scenes import CHOICES

CONTRACT = 'youtube-url-scene-assessment/v1'
SCENE_SCHEMA = {'type':'object','additionalProperties':False,'properties':{
    **{k:{'type':'string','enum':v} for k,v in CHOICES.items()},
    'start_ms':{'type':'integer','minimum':0,'maximum':600000},
    'end_ms':{'type':'integer','minimum':1,'maximum':600000}},
    'required':[*CHOICES,'start_ms','end_ms']}
SCAN_SCHEMA = {'type':'object','additionalProperties':False,'properties':{
    'status':{'type':'string','enum':['proposed','no_match','insufficient_evidence']},
    'scenes':{'type':'array','maxItems':3,'items':SCENE_SCHEMA}},'required':['status','scenes']}


def duration_ms(value):
    match = re.fullmatch(r'PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', value or '')
    if not match or not any(match.groups()):
        raise ValueError('This shortlist has no usable source duration. Refresh its metadata first.')
    hours, minutes, seconds = (int(v or 0) for v in match.groups())
    total = (hours*3600+minutes*60+seconds)*1000
    if not 1000 <= total <= 600000:
        raise ValueError('Choose a public video between one second and ten minutes.')
    return total


def source(video_id, duration, reference, expires_at, now):
    if not isinstance(video_id,str) or not re.fullmatch('[A-Za-z0-9_-]{11}',video_id):
        raise ValueError('Choose an exact shortlisted YouTube video.')
    if type(duration) is not int or not 1000 <= duration <= 600000:
        raise ValueError('Choose a public video between one second and ten minutes.')
    if len(request_text(reference)) > 400:
        raise ValueError('Keep the source-use reference within 400 characters.')
    if expires_at is not None and (type(expires_at) is not int or not now < expires_at < 2**53):
        raise ValueError('The source-use permission has expired or has an invalid expiry.')
    return {'source_kind':'youtube_url','video_id':video_id,'url':'https://www.youtube.com/watch?v='+video_id,
        'title':'Public YouTube source','duration_ms':duration,'duration_basis':'policy_ceiling_not_observed_duration','cues':[], 'authored_example':False,
        'media_sha256':None,'rights':{'basis':'public_url','reference':reference,'analysis':True,
            'preview':True,'model_processing':True,'handoff':True,'expires_at':expires_at},
        'source_version':'canonical_video_identity_only; publisher content may change',
        'coverage':'Provider video access and temporal coverage remain unverified; playback review is required.'}


def validate_source(value, now):
    expected = source(value['video_id'],value['duration_ms'],value['rights']['reference'],value['rights']['expires_at'],now)
    if value != expected:
        raise ValueError('The public video reference changed. Attach it again before analysis.')
    return value


def scan(value, source):
    if (type(value) is not dict or set(value) != {'status','scenes'}
            or value['status'] not in ('proposed','no_match','insufficient_evidence')
            or type(value['scenes']) is not list or len(value['scenes']) > 3
            or bool(value['scenes']) != (value['status']=='proposed')):
        raise ValueError('Use a bounded video scan, supported abstention or no-match result.')
    previous = 0
    for scene in value['scenes']:
        if type(scene) is not dict or set(scene) != set(SCENE_SCHEMA['required']):
            raise ValueError('Use exact video scene judgment and timestamp fields.')
        if any(type(scene[k]) is not str or scene[k] not in options for k,options in CHOICES.items()):
            raise ValueError('Use finite scene judgment labels.')
        start,end=scene['start_ms'],scene['end_ms']
        if (type(start) is not int or type(end) is not int or not previous <= start < end <= source['duration_ms']
                or not 1000 <= end-start <= 30000):
            raise ValueError('Choose ordered non-overlapping 1–30 second proposals inside the source duration.')
        if scene['task_fit']=='match' and scene['reason'] not in ('task_demonstrated','workflow_outdated','disruptive'):
            raise ValueError('A proposed match needs a supported task judgment.')
        previous=end
    return deepcopy(value)


def results(value, source):
    value=scan(value,source)
    rows=value['scenes'] or [dict(task_fit='no_match' if value['status']=='no_match' else 'unknown',
        interruption='unknown',currency='unknown',reason='no_task_match' if value['status']=='no_match' else 'insufficient_evidence',
        start_ms=None,end_ms=None)]
    return [{**row,'cue_ids':[],'grounding':CONTRACT,'scan_status':value['status'],
        'selectable':row['task_fit']=='match' and row['interruption']=='proposed_break' and row['currency']!='obsolete',
        'semantic_boundary_verified':False,'note':'Gemini video proposal. Source version, exact boundaries, audio/frame coverage and natural break are unverified. Preview the complete moment before selecting.'} for row in rows]
