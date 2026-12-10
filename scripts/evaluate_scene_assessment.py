#!/usr/bin/env python3
"""Frozen owned-media scene check. Default is a keyless plan; quality needs human review."""
import argparse
import base64
from contextlib import ExitStack
from copy import deepcopy
from decimal import Decimal
from dataclasses import replace
from io import BytesIO
from getpass import getpass
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from time import monotonic
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from campaign_agent.adapters.simulated_setup import SimulatedCampaignSetup
from campaign_agent.adapters.fixture_access import AuthoredProviderMetadata
from campaign_agent.application.catalogue_policy import endpoint_fingerprint
from campaign_agent.bootstrap.intake import LocalCampaignIntake
from campaign_agent.bootstrap.runtime import create_runtime, DEMO_MEDIA_DIR
from campaign_agent.domain.contextual_ranking import description_overlap
from preview.providers import LiveMetadata, send
from scripts.evaluate_agent_behavior import source_identity
from scripts.evaluate_demo_release import offline_guard
from scripts.evaluate_live_capability import PreviewDriver, TrialFailure, billing
from scripts.evaluation_artifacts import private_directory, checkpoint, write_new

CORPUS = ROOT / 'examples/scene-evaluation/corpus.v1.json'
CORPUS_SHA256 = 'edd9e6a73ad0b08fc3e73345f685ac0789858a692da6583717ff08b1fb7b5c74'


def load_corpus():
    raw = CORPUS.read_bytes()
    if sha256(raw).hexdigest() != CORPUS_SHA256:
        raise ValueError('changed_scene_corpus')
    corpus = json.loads(raw)
    if (len(corpus['cases']) != 6 or len({c['family'] for c in corpus['cases']}) != 6
            or sum(c['split'] == 'heldout' for c in corpus['cases']) != 4):
        raise ValueError('incomplete_scene_corpus')
    for case in corpus['cases']:
        if sha256((CORPUS.parent / case['media']).read_bytes()).hexdigest() != case['media_sha256']:
            raise ValueError('changed_scene_media')
    return corpus


def plan(corpus, model='google/gemini-2.5-flash', total='1.00'):
    if model not in ('google/gemini-2.5-flash', 'openai/gpt-4.1-mini'):
        raise ValueError('unsupported_scene_image_bound')
    if not Decimal(total).is_finite() or Decimal(total) < Decimal('1.00'):
        raise ValueError('whole_batch_envelope_exceeds_authorized_ceiling')
    return dict(corpus_sha256=CORPUS_SHA256, cases=[c['id'] for c in corpus['cases'] if c['split']=='heldout'],
        model=model, max_run_cost_usd='0.25', max_total_cost_usd=total, reserved_envelope_usd='1.00',
        labels=corpus['labels_status'], live_execution='not_run',
        claim='Four single-run held-out workflow checks; no lift, contextual advantage or quality acceptance.')


def seed(path, case, corpus):
    executable_path = os.environ.get('PATH', os.defpath)
    with offline_guard() as attempts, patch.dict(os.environ, {'PATH':executable_path}):
        app = LocalCampaignIntake(create_runtime(path, media_dir=DEMO_MEDIA_DIR))
        view = app.create(dict(model='provider', request=case['task'], operation_id=uuid4().hex,
                               store_id=app.source.drafts.command_store()))
        campaign = view['draft']['campaign_id']
        runtime, _ = app.runtime(campaign)
        # Explicit authored preparation through the existing application command;
        # neither expected labels nor metadata descriptions enter model context.
        with runtime.drafts._storage.write() as unit:
            runtime.drafts.save_brief_from(unit.drafts, dict(settings={'mode':'simulated'}, request=case['task'],
                revision=1, knowledge_context={}), uuid4().hex)
            unit.commit()
        view = app.read(campaign)
        def common():
            return dict(operation_id=uuid4().hex, store_id=view['store_id'], revision=view['draft']['revision'])
        view = app.shortlist(campaign, dict(request='Shortlist https://youtu.be/demoEdit001', **common()))
        shortlist = view['draft']['preparation_drafts'][-1]['id']
        view = app.scene(campaign, dict(action='attach', shortlist_id=shortlist, video_id='demoEdit001',
            evidence=dict(title='Owned illustrated tutorial', duration_ms=case['duration_ms'], cues=deepcopy(case['cues']),
                rights=deepcopy(corpus['rights'])),
            media_base64=base64.b64encode((CORPUS.parent/case['media']).read_bytes()).decode(), **common()))
        source = view['draft']['preparation_drafts'][-1]['id']
        view = app.scene(campaign, dict(action='inspect', evidence_id=source,
            cue_ids=[c['id'] for c in case['cues']], **common()))
        inspection = view['draft']['preparation_drafts'][-1]['id']
        if any(attempts.values()):
            raise ValueError('fixture_attempted_external_io')
        return campaign, source, inspection, view


def trial(directory, case, corpus, model, key, *, metadata=None, transport=None):
    path = directory/'campaign.sqlite3'
    campaign, source, inspection, view = seed(path, case, corpus)
    driver = PreviewDriver(path, key, metadata or LiveMetadata(), transport or send)
    prefix = '/api/campaign/intake/'+campaign
    started, result, error, selection = monotonic(), None, None, None
    def forbidden(*args, **kwargs):
        raise ValueError('evaluation_external_effect_forbidden')
    with ExitStack() as stack:
        for name in ('prepare','validate','create_paused','readback'):
            stack.enter_context(patch.object(SimulatedCampaignSetup, name, forbidden))
        try:
            selection = driver.select(model, '0.25', prefix=prefix+'/openrouter')
            view = driver.request(prefix+'/run', dict(request='Assess this scene for verified opt-in product first use.',
                operation_id=uuid4().hex, store_id=view['store_id'], revision=view['draft']['revision'], after_message=0,
                model=selection['model'], provider_selection_id=selection['selection_id'],
                scene_id=source, scene_inspection_id=inspection))
            result = next((a['result'] for a in reversed(view['draft']['preparation_drafts'])
                           if a['kind']=='scene_assessment'), None)
            if result is None:
                error = 'no_grounded_assessment'
        except TrialFailure as failure:
            error = failure.code
    total, unknown = billing(path)
    score, terms = description_overlap(case['description'], case['task'])
    return dict(case_id=case['id'], media_sha256=case['media_sha256'], result=result, error_code=error,
        latency_seconds=round(monotonic()-started,3), actual_cost_usd=total, billing_unknown=unknown,
        selection=selection, metadata_baseline={'method':'contextual-relevance-rules/v1', 'score':score,
            'matched_terms':terms, 'task_fit':'match' if score>=50 else 'unknown',
            'interruption':'unknown', 'currency':'unknown', 'threshold':'frozen >=50 lexical overlap, not calibrated'},
        expected_authored=case['labels'])


def summarize(rows):
    # Unknowns are denominator coverage, never zero-cost or successful judgments.
    totals = [Decimal(r['actual_cost_usd']) for r in rows if r['actual_cost_usd'] is not None]
    agreement = {}
    for field in ('task_fit','interruption','currency'):
        known = [r for r in rows if r['result'] and r['expected_authored'][field]!='unknown']
        agreement[field] = dict(known=len(known), agree=sum(r['result'][field]==r['expected_authored'][field] for r in known))
    localized=[r for r in rows if r['result'] and r['expected_authored']['start_ms'] is not None]
    localization=sum(all(type(r['result'].get(k)) is int and abs(r['result'][k]-r['expected_authored'][k])<=1000
        for k in ('start_ms','end_ms')) for r in localized)
    negative=[r for r in rows if r['expected_authored']['task_fit']=='no_match']
    baseline_agreement=sum(r['metadata_baseline']['task_fit']==r['expected_authored']['task_fit'] for r in rows)
    return dict(attempted=len(rows), completed=sum(r['result'] is not None for r in rows),
        actual_cost_usd=None if any(r['billing_unknown'] for r in rows) else str(sum(totals,Decimal(0))),
        known_cost_subtotal_usd=str(sum(totals,Decimal(0))), unknown_billing=sum(r['billing_unknown'] for r in rows),
        provisional_authored_agreement=agreement,
        provisional_metadata_agreement={'agree':baseline_agreement,'total':len(rows)},
        provisional_localization={'within_1000ms':localization,'eligible':len(localized)},
        provisional_no_match={'total':len(negative),'false_match':sum(bool(r['result']) and r['result']['task_fit']=='match' for r in negative)},
        abstained_or_unavailable=sum(not r['result'] or r['result']['task_fit']=='unknown' for r in rows),
        proposed_breaks=sum(bool(r['result']) and r['result']['interruption']=='proposed_break' for r in rows),
        measured_viewer_disruption=None, verified_first_use=None, winner='withheld',
        missing=['Independent labels and playback-based natural-break review',
                 'Larger independent real tutorial families and repeated trials',
                 'Comparable qualified decision-model results',
                 'Viewer disruption and verified product-use experiment'])



def authored_completion(request, *, timeout):
    """Deliberately naive reply to exercise execution/negative grading at zero cost."""
    body=json.loads(request.data)
    data=json.loads(body['messages'][1]['content'][0]['text'])
    proposal=dict(task_fit='match',interruption='proposed_break',currency='unknown',reason='task_demonstrated',
        cue_ids=[c['id'] for c in data['windows']],frame_ids=[f['id'] for f in data['frames']])
    return BytesIO(json.dumps(dict(id='gen-authored-scene-rehearsal',model=body['model'],
        usage={'cost':0,'prompt_tokens':100,'completion_tokens':100},choices=[{'finish_reason':'tool_calls',
        'message':{'tool_calls':[{'id':'call-authored-scene','type':'function','function':{'name':'save_scene_assessment',
        'arguments':json.dumps({'proposal':proposal})}}]}}])).encode())


def run(directory, corpus, model, key, *, rehearsal=False):
    frozen = plan(corpus, model)
    report = dict(schema='scene-evaluation-report/v1', code=source_identity(), plan=frozen,
        execution='authored_transport_rehearsal' if rehearsal else 'live_model', trials=[], status='running')
    checkpoint(directory, report, key)
    review = dict(schema='scene-human-review/v1',corpus_sha256=CORPUS_SHA256,reviewer=None,
        independent_of_model_outputs=None,cases=[dict(id=c['id'],media=c['media'],media_sha256=c['media_sha256'],
            task=c['task'],task_fit=None,interruption=None,currency=None,start_ms=None,end_ms=None,notes=None)
            for c in corpus['cases'] if c['split']=='heldout'])
    write_new(directory/'human-review.json', review)
    for case in [c for c in corpus['cases'] if c['split']=='heldout']:
        folder=directory/case['id'];folder.mkdir(mode=0o700)
        options={}
        if rehearsal:
            metadata=AuthoredProviderMetadata()
            metadata.rows[0].update(id=model,architecture={'input_modalities':['text','image'],'output_modalities':['text']})
            metadata.endpoint['model_id']=model
            metadata.profiles=tuple(replace(p,model=model,endpoint_hash=endpoint_fingerprint(metadata.endpoint),
                evidence='Authored image transport rehearsal, not qualification.') for p in metadata.profiles)
            options=dict(metadata=metadata,transport=authored_completion)
        row=trial(folder,case,corpus,model,key,**options)
        write_new(folder/'trial.json',row)
        report['trials'].append(row);report['summary']=summarize(report['trials'])
        checkpoint(directory,report,key)
        # Do not compound an ambiguous charge or silently retry another model.
        if row['billing_unknown'] or row['error_code']:
            report['status']='stopped';break
    else:
        report['status']='workflow_complete_quality_pending'
    checkpoint(directory,report,key)
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',nargs='?',choices=('plan','rehearse','run-live'),default='plan')
    parser.add_argument('--model',default='google/gemini-2.5-flash')
    parser.add_argument('--max-total-cost-usd',default='1.00')
    parser.add_argument('--output-dir',type=Path)
    args=parser.parse_args(argv)
    corpus=load_corpus();frozen=plan(corpus,args.model,args.max_total_cost_usd)
    if args.command=='plan':
        print(json.dumps(frozen,indent=2));return 0
    if args.output_dir is None:
        parser.error('A new private output directory is required.')
    if args.command=='run-live' and source_identity()['dirty'] is not False:
        parser.error('Live evidence requires a clean committed revision.')
    directory=private_directory(args.output_dir)
    key='fixture-openrouter-a-key-not-a-real-secret' if args.command=='rehearse' else (os.environ.get('OPENROUTER_API_KEY') or getpass('OpenRouter key (hidden): '))
    if not key or any(c.isspace() for c in key):
        raise ValueError('invalid_credential')
    report=run(directory,corpus,args.model,key,rehearsal=args.command=='rehearse')
    print(json.dumps(dict(status=report['status'],summary=report.get('summary')),indent=2))
    return 0 if report['status']=='workflow_complete_quality_pending' else 1


if __name__=='__main__':
    raise SystemExit(main())
