"""Run/inspect private authored task measurement; no network or real generation."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
if not __package__:sys.path.insert(0,str(ROOT))

from campaign_agent.bootstrap.runtime import create_runtime
from campaign_agent.bootstrap.task_measurement import create_task_measurement
from campaign_agent.adapters.fake_task_measurement import FakeDemoTaskProvider
from campaign_agent.creatives import EXAMPLES
from campaign_agent.domain.task_measurement import DAY_MS, WINDOW_MS, GRACE_MS
from scripts.evaluate_demo_release import offline_guard


def inspect(root):
    saved=json.loads((root/'rehearsal.json').read_text())
    runtime=create_runtime(root/'native.sqlite',media_dir=root/'media',initialize=False)
    app=create_task_measurement(runtime,root/'native.sqlite',clock=lambda:saved['clock_ms'],read_only=True)
    result={name:app.read('snapshot',saved[name]) for name in ('initial_snapshot','corrected_snapshot')}
    return result|{'provider_submissions':len(app.provider.calls),'provider_observations':len(app.provider.reads)}


def run(root):
    if root.exists() and any(root.iterdir()):raise ValueError('Choose an empty root; use --inspect for saved results.')
    root.mkdir(parents=True,exist_ok=True);media=root/'media';media.mkdir()
    for e in EXAMPLES:
        for name in {e.preview,*(t[2] for t in e.takes)}:
            (media/name).write_bytes(('Authored task media '+name).encode())
    now=[36000000]
    clock=lambda:now[0]
    with offline_guard() as attempts:
        runtime=create_runtime(root/'native.sqlite',media_dir=media)
        catalog=runtime.planner.catalogs.register('Authored task rehearsal',[
            {'video_id':'SAMPLE00001','description':'Video editing tutorial','source':'synthetic'}])
        provider=FakeDemoTaskProvider(clock,root/'fake-provider')
        app=create_task_measurement(runtime,root/'native.sqlite',clock=clock,provider=provider)
        link=app.create_link({'request_id':'link','catalog_id':catalog,'expected_revision':1,
                              'video_id':'SAMPLE00001','creative_version':EXAMPLES[0].creative_ref})
        assignments=[app.arrive({'request_id':name,'link_id':link['id'],'arrival_id':name})
                     for name in ('success','lost-acknowledgement','no-request')]
        app.request_sample({'request_id':'first','assignment_id':assignments[0]['id'],'text':'Authored fake task.'})
        submit=provider.submit
        def accepted_lost(job,text):
            submit(job,text)
            raise TimeoutError('Authored lost acknowledgement')
        provider.submit=accepted_lost
        uncertain=app.request_sample({'request_id':'second','assignment_id':assignments[1]['id'],
                                       'text':'Authored recovery task.'})
        day=link['created_at_ms']//DAY_MS*DAY_MS
        now[0]=day+DAY_MS+WINDOW_MS+GRACE_MS
        command={'request_id':'initial','link_id':link['id'],'day_start_ms':day,'supersedes':None}
        initial=app.snapshot(command)
        count=len(provider.calls)
        app.reconcile(uncertain['id'])
        recovery_submissions=len(provider.calls)-count
        corrected=app.snapshot(command|{'request_id':'corrected','supersedes':initial['id']})
        if (initial['counts'],corrected['counts'])!=({'S':1,'F':1,'U':1,'N':3},{'S':2,'F':1,'U':0,'N':3}):
            raise AssertionError('Rehearsal counts differ from independently known outcomes.')
        if len(provider.calls)!=2 or recovery_submissions:raise AssertionError('Recovery repeated submission.')
        if any(attempts.values()):raise AssertionError('Private rehearsal attempted an external effect.')
    saved={'schema':'trusted-task-rehearsal/v1','initial_snapshot':initial['id'],
           'corrected_snapshot':corrected['id'],'clock_ms':now[0]}
    (root/'rehearsal.json').write_text(json.dumps(saved,indent=2)+'\n')
    child=subprocess.run([sys.executable,'-B','-m','scripts.rehearse_task_measurement','--root',str(root),'--inspect'],
                         cwd=ROOT,capture_output=True,text=True,timeout=30)
    if child.returncode:raise RuntimeError('Fresh-process task inspection failed.')
    reopened=json.loads(child.stdout)
    if (reopened['initial_snapshot']!=initial or reopened['corrected_snapshot']!=corrected
            or reopened['provider_submissions'] or reopened['provider_observations']):
        raise AssertionError('Fresh-process inspection changed evidence or contacted provider.')
    report={'schema':'trusted-task-rehearsal-result/v1','source':'rehearsal',
            'initial_counts':initial['counts'],'initial_rate':initial['rehearsal_rate'],
            'initial_bounds':initial['missing_outcome_bounds'],'corrected_counts':corrected['counts'],
            'corrected_rate':corrected['rehearsal_rate'],'fake_provider_submissions':len(provider.calls),
            'recovery_submissions':recovery_submissions,'fresh_process_equal':True,
            'participant_support':0,'outbound_attempts':attempts,'snapshots':saved}
    (root/'results.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--inspect',action='store_true')
    args=parser.parse_args(argv)
    try:
        print(json.dumps(inspect(args.root) if args.inspect else run(args.root),indent=2))
        return 0
    except (ValueError,RuntimeError,OSError) as error:
        print(json.dumps({'error':type(error).__name__,'message':'Private task rehearsal unavailable.'}),file=sys.stderr)
        return 1


if __name__=='__main__':raise SystemExit(main())
