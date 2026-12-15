#!/usr/bin/env python3
"""Prepare and compare scene-quality artifacts offline. Never runs a provider or certifies quality."""
import argparse
from copy import deepcopy
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
if not __package__:sys.path.insert(0,str(ROOT))
from campaign_agent.domain import scene_rubric, youtube_scenes
from campaign_agent.domain.fingerprints import package_fingerprint as digest
from campaign_agent.domain.plain_text import request_text
from campaign_agent.domain.briefs import USE_GOAL
from scripts.evaluation_artifacts import private_directory,write_new

CALIBRATION=ROOT/'examples/scene-evaluation/corpus.v1.json'
CALIBRATION_SHA='edd9e6a73ad0b08fc3e73345f685ac0789858a692da6583717ff08b1fb7b5c74'
INSTRUCTIONS='''# Scene quality review

Read rubric.md before labeling. Review the complete permitted source, including
speech and transitions; record unknown when access or evidence is inadequate.
Fill human-labels.json before inspecting model results. Use an opaque reviewer ID,
attest independence from model outputs, record playback review and a bounded note
supporting each judgment. A checkbox records an assertion, not proof of independence.
Use a second independent playback reviewer and adjudicate disagreements before
treating labels as a quality reference; this tool cannot verify that process.
Use the supplied finite labels and up to three ordered 1–30 second intervals.
Return no_match or insufficient_evidence with no intervals when appropriate.
Do not infer viewer intent, advertising availability or outcomes.

The default six owned illustrations are calibration material, already inspected
during rubric development. Their historical authored labels are not independent
held-out evidence. A new held-out roster needs new families, explicit source-use
references and independent playback labels before model comparisons. Public URLs
identify publisher videos, not immutable media bytes. Recheck source identity and
record limitations; never invent a media hash for a URL.

Import finite results into model-results.json with original case hashes. This tool
does not fetch video, execute a model, verify provider receipts or approve spending.
Missing results remain in the frozen denominator. The comparison report cannot
approve a release or promote a rubric; a human must assess quality and limitations.
'''


def unique(pairs):
    value={}
    for key,item in pairs:
        if key in value:raise ValueError('duplicate_json_key')
        value[key]=item
    return value


def load(path):
    path=Path(path)
    if path.stat().st_size>2_000_000:raise ValueError('artifact_too_large')
    return json.loads(path.read_text(),object_pairs_hook=unique)


def bounded(value,maximum):
    if not isinstance(value,str) or len(request_text(value))>maximum:raise ValueError('invalid_bounded_text')
    return value


def plain_data(value):
    stack=[value]
    while stack:
        item=stack.pop()
        if isinstance(item,str):
            if item.strip():request_text(item)
        elif isinstance(item,dict):
            if any(not isinstance(key,str) for key in item):raise ValueError('use_plain_objective_data')
            stack.extend(item.keys());stack.extend(item.values())
        elif isinstance(item,list):stack.extend(item)
        elif item is not None and type(item) not in (bool,int,float):raise ValueError('use_plain_objective_data')


def calibration():
    raw=CALIBRATION.read_bytes()
    if sha256(raw).hexdigest()!=CALIBRATION_SHA:raise ValueError('changed_calibration_corpus')
    value=json.loads(raw)
    return [{'id':c['id'],'family':c['family'],'task':c['task'],'constraints':{},'first_use_goal':deepcopy(USE_GOAL),'duration_ms':c['duration_ms'],
             'source_use_reference':value['rights']['reference'],
             'source':{'kind':'owned_media','path':str(CALIBRATION.parent/c['media']),'sha256':c['media_sha256']}}
            for c in value['cases']]


def validate_cases(cases,role):
    if role not in ('calibration','heldout') or not isinstance(cases,list) or not 1<=len(cases)<=24:raise ValueError('invalid_case_roster')
    known=calibration();known_families={c['family'] for c in known};known_media={c['source']['sha256'] for c in known}
    ids=set();families=set()
    for case in cases:
        if not isinstance(case,dict) or set(case)!={'id','family','task','constraints','first_use_goal','duration_ms','source_use_reference','source'}:raise ValueError('invalid_case_fields')
        if not isinstance(case['id'],str) or not re.fullmatch('[A-Za-z0-9_-]{1,40}',case['id']) or case['id'] in ids:raise ValueError('duplicate_or_invalid_case_id')
        bounded(case['id'],40);ids.add(case['id']);bounded(case['family'],120);bounded(case['task'],500);bounded(case['source_use_reference'],400)
        for key in ('constraints','first_use_goal'):
            if not isinstance(case[key],dict) or len(json.dumps(case[key],allow_nan=False).encode())>8000:raise ValueError('invalid_frozen_objective')
            plain_data(case[key])
        family=' '.join(case['family'].casefold().split())
        if family in families:raise ValueError('repeated_source_family')
        families.add(family)
        if role=='heldout' and family in known_families:raise ValueError('known_family_is_calibration')
        duration=case['duration_ms']
        if type(duration) is not int or not 1000<=duration<=600000:raise ValueError('invalid_case_duration')
        source=case['source']
        if not isinstance(source,dict):raise ValueError('invalid_source')
        if source.get('kind')=='owned_media' and set(source)=={'kind','path','sha256'}:
            path=Path(source['path'])
            if not path.is_absolute() or not path.is_file() or not 0<path.stat().st_size<=3_000_000:raise ValueError('unavailable_owned_source')
            actual=sha256(path.read_bytes()).hexdigest()
            if actual!=source['sha256']:raise ValueError('changed_owned_source')
            if role=='heldout' and actual in known_media:raise ValueError('known_media_is_calibration')
        elif source.get('kind')=='youtube_url' and set(source)=={'kind','url','source_version'}:
            if (not isinstance(source['url'],str) or not re.fullmatch(r'https://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]{11}',source['url'])
                    or source['source_version']!='canonical_identity_only'):raise ValueError('invalid_public_source')
        else:raise ValueError('invalid_source_fields')
    return cases


def plan(cases=None,role='calibration'):
    cases=deepcopy(calibration() if cases is None else cases);validate_cases(cases,role)
    value={'schema':'scene-quality-pack/v1','analysis_rubric':scene_rubric.reference(),'role':role,
        'cases':cases,'boundary_tolerance_ms':1000,
        'execution':'not_run','quality_acceptance':'human_decision_required',
        'script_sha256':sha256(Path(__file__).read_bytes()).hexdigest()}
    value['pack_sha256']=digest(value)
    return value


def prepare(directory,cases=None,role='calibration'):
    value=plan(cases,role);directory=private_directory(directory)
    write_new(directory/'plan.json',value)
    with (directory/'rubric.md').open('x') as stream:stream.write(scene_rubric.GUIDANCE)
    with (directory/'review-instructions.md').open('x') as stream:stream.write(INSTRUCTIONS)
    media=directory/'review-media';media.mkdir(mode=0o700)
    cards=['# Frozen review cases', 'Review the rubric and complete permitted source before opening model results.']
    for case in value['cases']:
        source=case['source']
        if source['kind']=='owned_media':
            raw=Path(source['path']).read_bytes()
            if sha256(raw).hexdigest()!=source['sha256']:raise ValueError('source_changed_during_pack_preparation')
            destination=media/(case['id']+'.mp4')
            with destination.open('xb') as stream:stream.write(raw)
            destination.chmod(0o600)
            link='review-media/'+destination.name
        else:link=source['url']
        objective={k:case[k] for k in ('family','task','constraints','first_use_goal')}
        encoded=json.dumps(objective,ensure_ascii=False,indent=2)
        fence='~'*max(3,1+max((len(v) for v in re.findall(r'~+',encoded)),default=0))
        cards.extend(['## '+case['id'], '[Open review source]('+link+')',fence+'json',encoded,fence,
                      'Source identity: '+source.get('sha256',source.get('source_version','unknown'))])
    with (directory/'cases.md').open('x') as stream:stream.write('\n\n'.join(cards)+'\n')
    write_new(directory/'heldout-intake.template.json',{'schema':'scene-quality-cases/v1','role':'heldout',
        'independent_new_families':None,'cases':[{'id':'HOLDOUT-001','family':None,'task':None,
        'constraints':{},'first_use_goal':deepcopy(USE_GOAL),'duration_ms':None,'source_use_reference':None,
        'source':{'kind':'youtube_url','url':None,'source_version':'canonical_identity_only'}}]})
    rows=[{'id':c['id'],'case_sha256':digest(c),'result':None} for c in value['cases']]
    write_new(directory/'human-labels.json',{'schema':'scene-quality-human/v1','pack_sha256':value['pack_sha256'],
        'reviewer_id':None,'independent_of_model_outputs':None,
        'cases':[{**row,'playback_reviewed':None,'evidence_note':None} for row in rows]})
    write_new(directory/'model-results.json',{'schema':'scene-quality-model/v1','pack_sha256':value['pack_sha256'],
        'execution_provenance':'not_run','cases':rows})
    for artifact in directory.rglob('*'):
        if artifact.is_file():artifact.chmod(0o600)
    return value


def validate_plan(value):
    if not isinstance(value,dict) or set(value)!={'schema','analysis_rubric','role','cases','boundary_tolerance_ms','execution','quality_acceptance','script_sha256','pack_sha256'}:raise ValueError('invalid_plan_fields')
    if value['pack_sha256']!=digest({k:v for k,v in value.items() if k!='pack_sha256'}):raise ValueError('changed_pack_manifest')
    if value['schema']!='scene-quality-pack/v1' or type(value['boundary_tolerance_ms']) is not int or value['boundary_tolerance_ms']!=1000 or value['execution']!='not_run' or value['quality_acceptance']!='human_decision_required':raise ValueError('invalid_pack_contract')
    if value['script_sha256']!=sha256(Path(__file__).read_bytes()).hexdigest():raise ValueError('changed_evaluator_code')
    scene_rubric.validate(value['analysis_rubric']);validate_cases(value['cases'],value['role'])
    if value['role']=='calibration' and value['cases']!=calibration():raise ValueError('changed_calibration_roster')
    return value


def read_pack(directory):
    directory=Path(directory).resolve()
    if not directory.is_relative_to(ROOT/'.local') or directory==ROOT/'.local':raise ValueError('use_private_pack_below_repo_dot_local')
    value=validate_plan(load(directory/'plan.json'))
    if sha256((directory/'rubric.md').read_bytes()).hexdigest()!=value['analysis_rubric']['sha256']:raise ValueError('changed_pack_rubric')
    for case in value['cases']:
        if case['source']['kind']=='owned_media':
            media=directory/'review-media'/(case['id']+'.mp4')
            if (media.is_symlink() or not media.is_file() or not 0<media.stat().st_size<=3_000_000
                    or sha256(media.read_bytes()).hexdigest()!=case['source']['sha256']):raise ValueError('changed_pack_review_media')
    return value


def indexed(document,value,*,human):
    fields={'schema','pack_sha256','cases'}|({'reviewer_id','independent_of_model_outputs'} if human else {'execution_provenance'})
    if set(document)!=fields or document['schema']!=('scene-quality-human/v1' if human else 'scene-quality-model/v1') or document['pack_sha256']!=value['pack_sha256']:raise ValueError('mismatched_review_or_results')
    if not isinstance(document['cases'],list):raise ValueError('invalid_result_population')
    expected={c['id']:digest(c) for c in value['cases']};rows={}
    for row in document['cases']:
        required={'id','case_sha256','result'}|({'playback_reviewed','evidence_note'} if human else set())
        if not isinstance(row,dict) or set(row)!=required or row['id'] not in expected or row['id'] in rows:raise ValueError('extra_or_duplicate_case')
        if row['case_sha256']!=expected[row['id']]:raise ValueError('changed_case_binding')
        rows[row['id']]=row
    if human:
        if document['reviewer_id'] is not None:bounded(document['reviewer_id'],120)
        if document['independent_of_model_outputs'] is not None and type(document['independent_of_model_outputs']) is not bool:raise ValueError('invalid_independence_attestation')
        for row in rows.values():
            if row['evidence_note'] is not None:bounded(row['evidence_note'],1500)
            if row['playback_reviewed'] is not None and type(row['playback_reviewed']) is not bool:raise ValueError('invalid_playback_attestation')
    elif document['execution_provenance'] not in ('not_run','authored_fixture','imported_unverified'):raise ValueError('provider_execution_is_not_verified_by_this_tool')
    elif document['execution_provenance']=='not_run' and any(row['result'] is not None for row in rows.values()):raise ValueError('results_need_an_explicit_asserted_provenance')
    return rows


def selectable(scene):return scene['task_fit']=='match' and scene['interruption']=='proposed_break' and scene['currency']!='obsolete'


def matching(gold,predicted,tolerance):
    best=();score=(-1,float('-inf'))
    for assignment in product(range(-1,len(predicted)),repeat=len(gold)):
        chosen=[n for n in assignment if n>=0]
        if len(chosen)!=len(set(chosen)):continue
        distance=0;valid=True
        for i,j in enumerate(assignment):
            if j<0:continue
            differences=[abs(gold[i][k]-predicted[j][k]) for k in ('start_ms','end_ms')]
            if max(differences)>tolerance:valid=False;break
            distance+=sum(differences)
        candidate=(len(chosen),-distance)
        if valid and candidate>score:best=assignment;score=candidate
    return {i:j for i,j in enumerate(best) if j>=0}


def compare(value,human,model):
    # The independent expected roster is the pack, never the returned result rows.
    validate_plan(value)
    expected=value['cases'];labels=indexed(human,value,human=True);responses=indexed(model,value,human=False)
    gold={};pred={};invalid=[];unlabelled=[];missing=[]
    for case in expected:
        key=case['id'];label=labels.get(key)
        if label is None or label['result'] is None or label['playback_reviewed'] is not True or not label['evidence_note']:unlabelled.append(key)
        else:gold[key]=youtube_scenes.scan(label['result'],{'duration_ms':case['duration_ms']})
        response=responses.get(key)
        if response is None or response['result'] is None:missing.append(key)
        else:
            try:pred[key]=youtube_scenes.scan(response['result'],{'duration_ms':case['duration_ms']})
            except (ValueError,TypeError,KeyError):invalid.append(key)
    independent=bool(human['reviewer_id']) and human['independent_of_model_outputs'] is True
    metrics=None
    if not unlabelled and independent:
        fields=('task_fit','interruption','currency','reason');agreement={k:0 for k in fields}
        gold_windows=0;localized=0;positive=0;captured=0;false_selectable=0;status_agree=0
        for case in expected:
            key=case['id'];truth=gold[key];answer=pred.get(key);windows=truth['scenes'];proposals=answer['scenes'] if answer else []
            status_agree+=bool(answer) and answer['status']==truth['status']
            matches=matching(windows,proposals,value['boundary_tolerance_ms'])
            gold_windows+=len(windows);localized+=len(matches);positive+=sum(selectable(w) for w in windows)
            captured+=sum(selectable(windows[i]) and selectable(proposals[j]) for i,j in matches.items())
            inverse={j:i for i,j in matches.items()}
            false_selectable+=sum(selectable(p) and (j not in inverse or not selectable(windows[inverse[j]])) for j,p in enumerate(proposals))
            for field in fields:agreement[field]+=sum(windows[i][field]==proposals[j][field] for i,j in matches.items())
        metrics={'case_status':{'agree':status_agree,'expected':len(expected)},
            'localization':{'matched':localized,'expected_windows':gold_windows,'tolerance_ms':value['boundary_tolerance_ms']},
            'axis_agreement':{k:{'agree':v,'expected_windows':gold_windows} for k,v in agreement.items()},
            'selectable_recall':{'captured':captured,'expected_positive_windows':positive},'false_selectable_proposals':false_selectable}
    return {'schema':'scene-quality-comparison/v1','pack_sha256':value['pack_sha256'],'analysis_rubric':value['analysis_rubric'],
        'role':value['role'],'expected_cases':len(expected),'valid_model_cases':len(pred),'missing_model_cases':missing,
        'invalid_model_cases':invalid,'unlabelled_cases':unlabelled,'independence_attested':independent,
        'execution_provenance_asserted':model['execution_provenance'],'provider_execution_verified':False,
        'comparison_status':'labels_pending' if metrics is None else 'complete' if len(pred)==len(expected) else 'partial',
        'metrics':metrics,'quality_acceptance':'human_decision_required',
        'limitations':['Calibration examples are known development material, not fresh held-out quality evidence.',
                      'Independence and imported execution provenance are assertions, not verified facts.',
                      'Public URL identity does not version publisher media bytes.',
                      'No provider execution, paid approval, automatic promotion or release acceptance occurs here.']}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='action',required=True)
    for action in ('plan','prepare'):
        command=sub.add_parser(action);command.add_argument('--cases',type=Path)
        if action=='prepare':command.add_argument('--output-dir',type=Path,required=True)
    command=sub.add_parser('compare');command.add_argument('--pack',type=Path,required=True);command.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args(argv)
    try:
        if args.action in ('plan','prepare'):
            cases=None;role='calibration'
            if args.cases:
                intake=load(args.cases)
                if set(intake)!={'schema','role','independent_new_families','cases'} or intake['schema']!='scene-quality-cases/v1' or intake['role']!='heldout' or intake['independent_new_families'] is not True:raise ValueError('invalid_heldout_intake')
                cases=intake['cases'];role='heldout'
            result=plan(cases,role) if args.action=='plan' else prepare(args.output_dir,cases,role)
            print(json.dumps({'pack_sha256':result['pack_sha256'],'analysis_rubric':result['analysis_rubric'],'role':role,'expected_cases':len(result['cases']),'execution':'not_run','quality_acceptance':'human_decision_required'}))
        else:
            value=read_pack(args.pack);result=compare(value,load(args.pack/'human-labels.json'),load(args.pack/'model-results.json'))
            directory=private_directory(args.output_dir);write_new(directory/'report.json',result)
            print(json.dumps(result))
        return 0
    except (ValueError,TypeError,KeyError,OSError,RecursionError) as error:
        print(json.dumps({'error':str(error),'quality_acceptance':'withheld'}));return 2


if __name__=='__main__':raise SystemExit(main())
