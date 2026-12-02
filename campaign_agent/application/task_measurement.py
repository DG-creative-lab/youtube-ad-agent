"""Private fake-provider task commands; application owns authority and lifecycle."""
import json
from typing import Callable

from campaign_agent.domain.fingerprints import package_fingerprint as digest
from campaign_agent.domain.task_measurement import (
    DAY_MS, WINDOW_MS, FAKE_PROVIDER, TASK, LIMITS, binding_for, check, fields, identity,
    timestamp, verified_result, cohort_id, cohort_snapshot,
)
from campaign_agent.ports.task_measurement import (
    TaskMeasurementSource, TaskMeasurementStorage, DemoTaskProvider, DemoOutputVerifier,
)


def frozen(value):
    return json.loads(json.dumps(value, sort_keys=True))


class TrustedTaskMeasurement:
    def __init__(self, source: TaskMeasurementSource, storage: TaskMeasurementStorage,
                 provider: DemoTaskProvider, verifier: DemoOutputVerifier,
                 *, clock: Callable[[], int], new_id: Callable[[], str], limits=None):
        self.source,self.storage,self.provider,self.verifier=source,storage,provider,verifier
        self.clock,self.new_id=clock,new_id
        self.limits = dict(LIMITS if limits is None else limits)
        check(set(self.limits)==set(LIMITS) and all(type(v) is int and 0<=v<=LIMITS[k]
              for k,v in self.limits.items()), 'invalid_measurement_limits')
        self._provider_identity()

    def _provider_identity(self):
        value=self.provider.descriptor()
        check(type(value) is dict and digest(value)==digest(FAKE_PROVIDER),
              'live_measurement_provider_not_installed')
        return frozen(value)

    def _now(self): return timestamp(self.clock())
    def _id(self, prefix): return identity(prefix+self.new_id())

    def _authorize(self, capability):
        self.source.authorize('youtube:campaign.read')
        if capability!='youtube:campaign.read': self.source.authorize(capability)

    def _begin(self, records, capability):
        self._authorize(capability)
        now=self._now()
        check(now>=records.clock_floor(),'measurement_clock_regressed')
        return now

    def _finish(self, unit, capability, start, link=None, *, deadline=None):
        self._authorize(capability)
        if link is not None: self._active(unit.records,link)
        now=self._now()
        check(now>=start and now>=unit.records.clock_floor(),'measurement_clock_regressed')
        if link is not None: check(now<link['expires_at_ms'],'measurement_link_unavailable')
        if deadline is not None: check(now<=deadline,'measurement_request_window_closed')
        unit.records.advance_clock(now)
        unit.commit()

    def _room(self, records, kind):
        check(records.counts()[kind]<self.limits[kind],'measurement_capacity_exhausted')

    def _result_capacity(self, records, *, new_job=False, observation=None):
        results=records.observations()
        seen={r['job_id'] for r in results}
        terminal={r['job_id'] for r in results if r['status']!='unknown'}
        pending={j['id']:1 if j['id'] in seen else 2 for j in records.jobs() if j['id'] not in terminal}
        used=len(results)+sum(pending.values())
        required,ceiling=used+(2 if new_job else 0),self.limits['result']
        if observation is not None:
            check(observation['job_id'] in pending,'measurement_result_conflict')
            required=used+1-pending[observation['job_id']]+(1 if observation['status']=='unknown' else 0)
            ceiling=max(ceiling,used)
        check(required<=ceiling,'measurement_capacity_exhausted')

    @staticmethod
    def _load(value):
        check(value is not None,'measurement_object_unavailable')
        return value

    def _binding(self, catalog, revision, video, creative):
        ranking=self.source.ranking(catalog,revision)
        return binding_for(self.source.scope,ranking,video,creative)

    def _active(self, records, link):
        before=self._now()
        check(link['created_at_ms']<=before<link['expires_at_ms']
              and not records.revoked(link['id']),'measurement_link_unavailable')
        b=link['binding']
        current=self._binding(b['catalog_id'],b['campaign_revision'],b['video_id'],b['creative_version'])
        check(current==b,'measurement_sources_changed')
        after=self._now()
        check(before<=after<link['expires_at_ms'],'measurement_link_unavailable')

    def _execute(self, operation, command, capability, apply):
        command=frozen(command)
        identity(command['request_id'])
        fingerprint=digest(command)
        with self.storage.write() as unit:
            records=unit.records
            now=self._begin(records,capability)
            prior=records.command(self.source.actor_id,operation,command['request_id'])
            if prior is not None:
                check(prior[0]==fingerprint,'measurement_request_conflict')
                self._authorize(capability)
                return prior[1],False
            self._room(records,'command')
            value,dispatch,link=apply(records,now,command)
            records.append_command(self.source.actor_id,operation,command['request_id'],fingerprint,value)
            self._finish(unit,capability,now,link)
            return value,dispatch

    def create_link(self, command):
        fields(command,{'request_id','catalog_id','expected_revision','video_id','creative_version'})
        def apply(records,now,c):
            identity(c['video_id']);identity(c['creative_version'])
            self._room(records,'link')
            binding=self._binding(c['catalog_id'],c['expected_revision'],c['video_id'],c['creative_version'])
            value={'id':self._id('taskl_'),'binding':binding,'created_at_ms':now,
                   'created_by':self.source.actor_id,'expires_at_ms':now+DAY_MS,
                   'mode':'LOCAL_FAKE_PROVIDER_REHEARSAL','public_url':None,'participant_collection':False}
            records.append_link(value)
            return value,False,value
        return self._execute('link',command,'youtube:campaign.draft',apply)[0]

    def revoke_link(self, command):
        fields(command,{'request_id','link_id'})
        def apply(records,now,c):
            link=self._load(records.link(identity(c['link_id'])))
            value=records.revocation(link['id'])
            if value is None:
                value={'id':'taskrev_'+digest(link['id']),'link_id':link['id'],
                       'at_ms':now,'actor_id':self.source.actor_id}
                records.append_revocation(value)
            return value,False,None
        return self._execute('revoke',command,'youtube:campaign.draft',apply)[0]

    def arrive(self, command):
        fields(command,{'request_id','link_id','arrival_id'})
        def apply(records,now,c):
            link=self._load(records.link(identity(c['link_id'])))
            arrival_hash=digest({'link_id':link['id'],'arrival_id':identity(c['arrival_id'])})
            old=records.arrival(link['id'],arrival_hash)
            if old is not None: return old,False,None
            self._active(records,link)
            self._room(records,'assignment')
            value={'id':self._id('taska_'),'binding':link['binding'],'link_id':link['id'],
                   'assigned_at_ms':now,'cohort_id':cohort_id(link['binding'],now//DAY_MS*DAY_MS),
                   'source':'rehearsal'}
            records.append_assignment(value,arrival_hash)
            return value,False,link
        return self._execute('arrive',command,'youtube:campaign.draft',apply)[0]

    def _reserve(self, command, descriptor):
        def apply(records,now,c):
            assignment=self._load(records.assignment(identity(c['assignment_id'])))
            prior=records.assignment_job(assignment['id'])
            if prior is not None:
                check(prior['input_sha256']==c['input_sha256'] and prior['provider']==descriptor,
                      'measurement_job_conflict')
                return prior,False,None
            link=self._load(records.link(assignment['link_id']))
            self._active(records,link)
            check(assignment['assigned_at_ms']<=now<=assignment['assigned_at_ms']+WINDOW_MS,
                  'measurement_request_window_closed')
            self._room(records,'job');self._result_capacity(records,new_job=True)
            value={'id':self._id('taskj_'),'assignment_id':assignment['id'],'link_id':link['id'],
                   'binding':assignment['binding'],'task_version':TASK,'input_sha256':c['input_sha256'],
                   'provider':descriptor,'requested_at_ms':now}
            records.append_job(value)
            return value,True,link
        return self._execute('request',command,'youtube:campaign.draft',apply)

    def _before_dispatch(self, job_id):
        with self.storage.write() as unit:
            records=unit.records;now=self._begin(records,'youtube:campaign.draft')
            self._authorize('youtube:review.write')
            job=self._load(records.job(job_id));assignment=self._load(records.assignment(job['assignment_id']))
            link=self._load(records.link(job['link_id']))
            self._active(records,link)
            check(now<=assignment['assigned_at_ms']+WINDOW_MS,'measurement_request_window_closed')
            check(records.dispatch(job_id) is None,'measurement_dispatch_uncertain')
            self._result_capacity(records)
            records.append_dispatch({'id':self._id('taskd_'),'job_id':job_id,'at_ms':now})
            self._authorize('youtube:review.write')
            self._finish(unit,'youtube:campaign.draft',now,link,
                         deadline=assignment['assigned_at_ms']+WINDOW_MS)
            return job

    @staticmethod
    def _unknown(job):
        return {'job_id':job['id'],'receipt_id':'uncertain-'+job['id'],'status':'unknown',
                'occurred_at_ms':job['requested_at_ms'],'content':None}

    def request_sample(self, command):
        fields(command,{'request_id','assignment_id','text'})
        text=command['text']
        check(type(text) is str and 0<len(text)<=1000 and len(text.encode('utf8'))<=4000,
              'invalid_measurement_text')
        self._authorize('youtube:review.write')
        descriptor=self._provider_identity()
        job,dispatch=self._reserve({'request_id':command['request_id'],'assignment_id':command['assignment_id'],
            'input_sha256':digest({'task_version':TASK,'text':text})},descriptor)
        if dispatch:
            check(self._provider_identity()==job['provider'],'measurement_provider_changed')
            job=self._before_dispatch(job['id'])
            try: response=self.provider.submit(frozen(job),text)
            except Exception: response=self._unknown(job)
            self._record(job,response)
        return self.read('job',job['id'])

    def _record(self, job, response):
        fields(response,{'job_id','receipt_id','status','occurred_at_ms','content'})
        output=None
        if response['status']=='succeeded':
            try: output=self.verifier.verify(response['content'])
            except (ValueError,TypeError): pass
        with self.storage.write() as unit:
            records=unit.records;now=self._begin(records,'youtube:review.write')
            saved=self._load(records.job(job['id']))
            check(saved==job,'measurement_job_changed')
            dispatch=self._load(records.dispatch(job['id']))
            value=verified_result(job,response,output,now,dispatch['at_ms'])
            stable={k:v for k,v in value.items() if k!='observed_at_ms'}
            key=digest({'provider':job['provider'],'receipt_id':value['provider_receipt_id']})
            owner=records.receipt_owner(key)
            check(owner is None or owner==job['id'],'measurement_provider_receipt_conflict')
            for prior in records.observations(job['id']):
                original={k:v for k,v in prior.items() if k not in {'id','observed_at_ms'}}
                if original==stable:
                    check(owner==job['id'],'measurement_provider_receipt_conflict')
                    self._authorize('youtube:review.write')
                    return prior
                check(prior['status']=='unknown','measurement_result_conflict')
            self._room(records,'result');self._result_capacity(records,observation=value)
            if owner is None: records.claim_receipt(key,job['id'])
            value['id']='taskr_'+digest(stable)
            records.append_observation(value)
            self._finish(unit,'youtube:review.write',now)
            return value

    def reconcile(self, job_id):
        identity(job_id)
        descriptor=self._provider_identity()
        with self.storage.write() as unit:
            records=unit.records;now=self._begin(records,'youtube:review.write')
            job=self._load(records.job(job_id))
            check(records.dispatch(job_id) is not None,'measurement_dispatch_unrecorded')
            check(descriptor==job['provider'],'measurement_provider_changed')
            self._finish(unit,'youtube:review.write',now)
        try: response=self.provider.observe(frozen(job))
        except Exception: response=self._unknown(job)
        self._record(job,response)
        return self.read('job',job_id)

    def read(self, kind, object_id):
        identity(object_id)
        check(kind in {'link','assignment','job','snapshot'},'measurement_kind_unavailable')
        with self.storage.read() as records:
            self._authorize('youtube:campaign.read')
            value=self._load(getattr(records,kind)(object_id))
            if kind=='job':
                observations=records.observations(object_id)
                dispatched=records.dispatch(object_id) is not None
                value=value|{'observations':observations,'dispatch_recorded':dispatched,
                    'execution_status':observations[-1]['status'] if observations else 'unknown' if dispatched else 'reserved',
                    'can_resubmit':False}
            self._authorize('youtube:campaign.read')
            return value

    def snapshot(self, command):
        fields(command,{'request_id','link_id','day_start_ms','supersedes'})
        def apply(records,now,c):
            link=self._load(records.link(identity(c['link_id'])))
            cohort=cohort_id(link['binding'],c['day_start_ms'])
            head=records.snapshot_head(cohort)
            check(c['supersedes']==(head['id'] if head else None),'measurement_snapshot_correction_required')
            assignments=records.assignments(cohort)
            jobs={j['assignment_id']:j for j in records.jobs()}
            observations=records.observations()
            member_jobs={jobs[a['id']]['id']:jobs[a['id']] for a in assignments if a['id'] in jobs}
            for obs in observations:
                if obs['job_id'] in member_jobs:
                    job=member_jobs[obs['job_id']]
                    key=digest({'provider':job['provider'],'receipt_id':obs['provider_receipt_id']})
                    check(records.receipt_owner(key)==job['id'],'measurement_provider_receipt_conflict')
            value=cohort_snapshot(link['binding'],c['day_start_ms'],assignments,jobs,observations,now,
                                  correction=head is not None)
            if head:
                check(now>=head['cutoff_ms'] and value['evidence']!=head['evidence'],
                      'measurement_correction_has_no_new_evidence')
            self._room(records,'snapshot')
            value['supersedes']=c['supersedes'];value['id']='tasks_'+digest(value)
            records.append_snapshot(value)
            return value,False,None
        return self._execute('snapshot',command,'youtube:review.write',apply)[0]
