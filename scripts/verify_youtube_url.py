#!/usr/bin/env python3
"""Plan one URL smoke check, or inspect its local records without running inference."""
import argparse
from contextlib import closing, contextmanager
import fcntl
import json
from pathlib import Path
import re
import sqlite3
import sys
from time import time

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from campaign_agent.application.youtube_video_policy import MODEL, PROFILE, ROUTE
from campaign_agent.application.catalogue_policy import fingerprint, price
from campaign_agent.domain.access_binding import LOCAL_CONTEXT, LOCAL_OPERATOR
from campaign_agent.domain.fingerprints import package_fingerprint as digest
from campaign_agent.domain.plain_text import request_text
from campaign_agent.domain.video_sources import source_reference
from campaign_agent.domain import scenes, youtube_scenes
from campaign_agent.inference_ledger import money, actual_cost, nanos
from campaign_agent.ports.inference import ProviderError
from scripts.evaluate_agent_behavior import source_identity
from scripts.evaluation_artifacts import private_directory, write_new


def plan(url, task):
    source = source_reference(request_text(url))
    if source['kind'] != 'video':
        raise ValueError('choose_one_public_youtube_video')
    value = dict(schema='youtube-url-smoke-plan/v1', video_id=source['id'],
        url='https://www.youtube.com/watch?v='+source['id'], task=request_text(task),
        contract=youtube_scenes.CONTRACT, model=MODEL, endpoint=ROUTE,
        charging_profile=PROFILE, max_calls=1, max_video_duration_ms=600000,
        max_proposals=3, max_run_cost_usd='1.00', execution_authorized=False,
        duration_admission='requires_current_application_metadata', quality_acceptance='not_evaluated')
    return {**value, 'plan_id':digest(value)}


def load_plan(path):
    raw = Path(path).read_bytes()
    if len(raw)>32000:
        raise ValueError('plan_too_large')
    value = json.loads(raw)
    if not isinstance(value,dict) or value != plan(value.get('url',''),value.get('task','')):
        raise ValueError('changed_or_unsupported_plan')
    return value


@contextmanager
def source_guard(path):
    # The application takes this file lock before its native transaction.
    # Never create a lock, directory or source while inspecting a store.
    lock = Path(str(path)+'.scene-evidence')/'.lock'
    if not lock.exists():
        yield
        return
    with lock.open('rb') as stream:
        fcntl.flock(stream,fcntl.LOCK_SH)
        try:
            yield
        finally:
            fcntl.flock(stream,fcntl.LOCK_UN)


def decoded(value):
    if not isinstance(value,str) or len(value)>4_000_000:
        raise ValueError('unavailable_native_record')
    return json.loads(value)


def snapshot(db, campaign, run_id, store_id):
    context = LOCAL_CONTEXT
    owner = db.execute('SELECT client_id,brand_id FROM campaign_owners WHERE campaign_id=?',(campaign,)).fetchone()
    scope = (context.scope.client_id,context.scope.brand_id)
    workspace = db.execute('SELECT workspace_id,installation_id FROM brand_workspaces WHERE client_id=? AND brand_id=?',scope).fetchone()
    token = db.execute('SELECT token FROM command_store_identity WHERE singleton=1').fetchone()
    if (owner != scope or workspace != (context.workspace_id,context.installation_id) or not token
            or digest(dict(store=token[0],actor=LOCAL_OPERATOR.id,
                context=[*scope,*workspace],campaign=campaign)) != store_id):
        raise ValueError('wrong_local_store_or_campaign')
    run = db.execute('SELECT client_id,brand_id,actor_id,campaign_id,status FROM agent_runs WHERE id=?',(run_id,)).fetchone()
    if not run or run[:4] != (*scope,LOCAL_OPERATOR.id,campaign):
        raise ValueError('wrong_campaign_run')
    job = db.execute('SELECT snapshot FROM planner_jobs WHERE run_id=?',(run_id,)).fetchone()
    draft = db.execute('SELECT snapshot FROM campaign_revisions WHERE campaign_id=? ORDER BY revision DESC LIMIT 1',(campaign,)).fetchone()
    if not job or not draft:
        raise ValueError('missing_native_records')
    cursor = db.execute('SELECT * FROM inference_ledger WHERE run_id=? ORDER BY position',(run_id,))
    ledger = [dict(zip((c[0] for c in cursor.description),row)) for row in cursor.fetchall()]
    if len(ledger)>1 or any((r['client_id'],r['brand_id'],r['actor_id'],r['campaign_id'],r['workspace_id'],r['installation_id'])
            != (*scope,LOCAL_OPERATOR.id,campaign,*workspace) for r in ledger):
        raise ValueError('foreign_or_multiple_inference_records')
    return run[4],decoded(job[0]),decoded(draft[0]),ledger


def source_check(path, store_id, campaign, context, draft, planned, now):
    binding = context['scene_binding']
    key = binding.get('evidence_id','')
    if not re.fullmatch('[0-9a-f]{32}',key):
        raise ValueError('invalid_source_binding')
    artifacts = draft['preparation_drafts']
    evidence = next((a for a in artifacts if a['id']==key and a['kind']=='scene_evidence'),None)
    shortlist = next((a for a in artifacts if evidence and a['id']==evidence['shortlist_id']),None)
    if (not evidence or not shortlist or evidence['status']!='current' or shortlist['status']!='current'
            or evidence['brief_revision']!=draft['brief']['revision'] or draft['brief']['task']!=planned['task']):
        return 'stale_native_source'
    filename = Path(str(path)+'.scene-evidence')/digest(dict(store=store_id,campaign=campaign))/(key+'.json')
    try:
        raw = filename.read_bytes()
        if len(raw)>32000:
            return 'source_unavailable'
        value = json.loads(raw)
        youtube_scenes.validate_source(value,now)
        expected = scenes.binding(evidence,value)|{'contract':youtube_scenes.CONTRACT}
        if expected != binding or value['video_id']!=planned['video_id']:
            return 'source_binding_mismatch'
    except (OSError,ValueError,KeyError,TypeError):
        return 'source_unavailable'
    return 'reference_present_metadata_freshness_unverified'


def inspect_store(path, campaign, run_id, store_id, planned, *, now=None):
    if planned != plan(planned.get('url',''),planned.get('task','')):
        raise ValueError('changed_or_unsupported_plan')
    if (not re.fullmatch('[A-Za-z0-9_-]{1,100}',campaign) or not re.fullmatch('[0-9a-f]{32}',run_id)
            or not re.fullmatch('[0-9a-f]{64}',store_id)):
        raise ValueError('invalid_native_identity')
    path = Path(path).resolve()
    observed_at=time() if now is None else now
    try:
        with source_guard(path), closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
            status,context,draft,ledger = snapshot(db,campaign,run_id,store_id)
            if not isinstance(context,dict) or any(not isinstance(context.get(k),dict) for k in ('settings','scene_binding','scene_goal')):
                raise ValueError('invalid_video_run_context')
            settings = context['settings']
            if (context.get('scene_binding',{}).get('contract')!=youtube_scenes.CONTRACT
                    or context.get('scene_goal',{}).get('task')!=planned['task']
                    or settings.get('profile')!='youtube_video' or settings.get('model')!=MODEL
                    or settings.get('charging_profile')!=PROFILE or settings.get('max_calls')!=1
                    or price(settings.get('max_run_cost_usd','invalid'))>price(planned['max_run_cost_usd'])
                    or settings.get('routing',{}).get('only')!=[ROUTE]
                    or settings.get('routing',{}).get('allow_fallbacks') is not False):
                raise ValueError('wrong_planned_video_run')
            source = source_check(path,store_id,campaign,context,draft,planned,observed_at)
    except sqlite3.Error:
        raise ValueError('store_unavailable_or_unsupported_schema') from None
    except ProviderError:
        raise ValueError('invalid_inference_settings') from None
    report = dict(schema='youtube-url-smoke-report/v1',plan_id=planned['plan_id'],
        reporter_code=source_identity(),observed_at=observed_at,campaign_id=campaign,run_id=run_id,
        status='no_inference_recorded',native_run_status=status if status in {
            'running','ready_for_review','needs_input','completed','failed','cancelled'} else 'unrecognized',source_state=source,
        model=MODEL,endpoint=ROUTE,provider_reported=None,proposals=[],
        inference=None,quality_acceptance='not_evaluated',execution_authenticity='not_verified_by_report',
        current_eligibility='requires_current_application_check',actual_processing='unverified',
        temporal_coverage='unknown',publisher_bytes_version='unverified',handoff_authority='none')
    if not ledger:
        return report
    row = ledger[0]
    if row['state'] not in {'reserved','dispatching','unknown','received','settled','released_unsent'}:
        raise ValueError('invalid_inference_state')
    if (row['selection_id']!=settings['selection_id'] or row['connection_id']!=settings['connection_id']
            or row['settings_hash']!=fingerprint(settings)):
        raise ValueError('inference_settings_mismatch')
    if type(row['reserved_nanos']) is not int or not 0<=row['reserved_nanos']<=nanos(settings['max_run_cost_usd']):
        raise ValueError('inference_budget_mismatch')
    cost=actual_cost(row['actual_cost']) if row['actual_cost'] is not None else None
    if ((row['actual_nanos'] is None)!=(row['actual_cost'] is None)
            or row['actual_nanos'] is not None and (cost is None or cost[0]!=int(row['actual_nanos']))):
        raise ValueError('inconsistent_cost_record')
    report['inference'] = dict(state=row['state'],reserved_cost_usd=money(row['reserved_nanos']),
        actual_cost_usd=cost[1] if cost else None,billing_unknown=row['actual_nanos'] is None and row['state']!='released_unsent',
        ledger_elapsed_seconds=max(0,row['updated_at']-row['created_at']),
        cost_anomaly=bool(row['anomaly']) or cost is not None and cost[0]>row['reserved_nanos'])
    report['status']='inference_unresolved'
    if report['inference']['cost_anomaly']:
        report['status']='cost_anomaly';return report
    if row['receipt'] is None or row['state'] not in {'received','settled'}:
        return report
    receipt=decoded(row['receipt'])
    if not isinstance(receipt,dict) or not isinstance(receipt.get('inference'),dict):
        report['status']='no_valid_video_proposal';return report
    inference=receipt['inference']
    report['provider_reported']='Google AI Studio' if inference.get('response_provider')=='Google AI Studio' else 'unverified'
    if report['provider_reported']=='unverified' or inference.get('response_model')!=MODEL:
        report['status']='provider_or_model_unverified';return report
    try:
        calls=receipt['message']['tool_calls']
        if len(calls)!=1 or calls[0]['function']['name']!='save_scene_assessment':
            raise ValueError()
        arguments=decoded(calls[0]['function']['arguments'])
        if set(arguments)!={'proposal'}:
            raise ValueError()
        proposal=arguments['proposal']
        expected=youtube_scenes.results(proposal,{'duration_ms':planned['max_video_duration_ms']})
    except (ValueError,KeyError,TypeError):
        report['status']='no_valid_video_proposal';return report
    actual=[a for a in draft['preparation_drafts'] if a.get('scan_id')==run_id]
    expected_ids=[run_id if i==0 else digest([run_id,i])[:32] for i in range(len(expected))]
    if (len(actual)!=len(expected) or len({a['id'] for a in actual})!=len(actual)
            or {a['id'] for a in actual}!=set(expected_ids)
            or any(a['kind']!='scene_assessment' or a['binding']!=context['scene_binding'] for a in actual)
            or any(next(a['result'] for a in actual if a['id']==key)!=value for key,value in zip(expected_ids,expected))):
        report['status']='proposal_persistence_incomplete';return report
    if source!='reference_present_metadata_freshness_unverified' or any(a['status']!='current' for a in actual):
        report['status']='source_or_proposals_unavailable';return report
    if report['inference']['billing_unknown'] or status!='ready_for_review':
        report['status']='billing_or_native_outcome_unresolved';return report
    report['status']='recorded_'+proposal['status']+'_quality_pending'
    report['proposals']=[{k:r[k] for k in ('task_fit','interruption','currency','reason','start_ms','end_ms','selectable')} for r in expected]
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=('plan','inspect'))
    parser.add_argument('--url');parser.add_argument('--task')
    parser.add_argument('--plan',type=Path);parser.add_argument('--store',type=Path)
    parser.add_argument('--campaign');parser.add_argument('--run-id');parser.add_argument('--store-id')
    parser.add_argument('--output-dir',required=True,type=Path)
    args=parser.parse_args(argv)
    try:
        if args.command=='plan':
            value=plan(args.url,args.task)
        else:
            if any(v is None for v in (args.plan,args.store,args.campaign,args.run_id,args.store_id)):
                parser.error('Inspect needs a plan, existing local store, campaign, run ID and store ID.')
            value=inspect_store(args.store,args.campaign,args.run_id,args.store_id,load_plan(args.plan))
        directory=private_directory(args.output_dir)
        write_new(directory/('plan.json' if args.command=='plan' else 'report.json'),value)
        if args.command=='plan':
            write_new(directory/'human-review.json',dict(schema='youtube-url-smoke-human-review/v1',
                plan_id=value['plan_id'],reviewer=None,independent_labels_before_model_outputs=None,
                playback_reviewed=None,expected_intervals=None,task_fit=None,interruption=None,
                currency=None,notes=None,quality_acceptance='not_evaluated'))
        print(json.dumps({'status':value.get('status','planned_not_authorized'),'plan_id':value['plan_id']}))
        return 0 if args.command=='plan' or value['status'] in {
            'recorded_proposed_quality_pending','recorded_no_match_quality_pending',
            'recorded_insufficient_evidence_quality_pending'} else 2
    except (ValueError,OSError,KeyError,TypeError):
        print(json.dumps({'status':'unavailable','error':'check_local_plan_store_and_scope'}))
        return 1


if __name__=='__main__':
    raise SystemExit(main())
