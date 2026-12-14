"""One saved shortlist, a fixed aggregate mandate, and original single-scan children."""
from copy import deepcopy
from campaign_agent.domain import scene_batches as rules, youtube_scenes, scene_rubric
from campaign_agent.domain.errors import PackageConflict
from campaign_agent.domain.fingerprints import package_fingerprint as digest
from campaign_agent.application.youtube_video_policy import PROFILE
from campaign_agent.ports.live_metadata import MetadataAccessError


class CampaignSceneBatches:
    def __init__(self, drafts, scenes, read_run, shortlist_result, clock):
        self.drafts,self.scenes,self.read_run,self.shortlist_result,self.clock=drafts,scenes,read_run,shortlist_result,clock

    def current(self,records,store_id,revision=None):
        return self.scenes.current(records,store_id,revision)

    def find(self,current,key):return self.scenes.find(current,key,'analysis_batch')

    def valid(self,current,batch):
        if batch.get('analysis_rubric') is not None:scene_rubric.validate(batch['analysis_rubric'])
        if batch['actor_id']!=self.drafts.operator.id:raise PermissionError('Use your original analysis mandate.')
        if (batch['status']!='current' or batch['brief_fingerprint']!=digest(current['brief'])
                or self.scenes.find(current,batch['shortlist_id'],'video_shortlist')['status']!='current'):
            raise PackageConflict('The analysis plan is stale. Plan from the current brief and shortlist.')
        if batch['expires_at']<=self.clock():raise PackageConflict('The analysis plan expired. Prepare a new plan.')
        self.shortlist_result(batch['shortlist_id'])  # Fresh hydrated read only; never dispatches metadata.

    def manifest(self,batch):
        value=self.scenes.store.read(self.scenes.scope(),batch['id'])
        if digest(value)!=batch['manifest_hash']:raise PackageConflict('The original candidate population changed.')
        return value

    def plan(self,command):
        key=command['operation_id']
        with self.scenes.store.guard():
            manifest_written=False
            try:
                with self.drafts._storage.write() as unit:
                    current=self.current(unit.drafts,command['store_id'])
                    old=next((x for x in current['preparation_drafts'] if x['id']==key),None)
                    if old:
                        if old.get('kind')!='analysis_batch' or old['input_hash']!=digest(command):raise PackageConflict('This plan operation has different input.')
                        return
                    if current['revision']!=command['revision']:raise PackageConflict('Reopen the current campaign before planning analysis.')
                    shortlist=self.scenes.find(current,command['shortlist_id'],'video_shortlist')
                    if shortlist['status']!='current':raise PackageConflict('Choose the current shortlist.')
                    result=self.shortlist_result(shortlist['id'])
                    candidates=result.get('candidates',[])
                    if len(candidates)>10:raise ValueError('Use one bounded search page of at most ten candidates.')
                    rows=[];entries=[];seen=set();eligible=0
                    for index,candidate in enumerate(candidates):
                        video=candidate['video_id']
                        if video in seen:raise ValueError('The saved candidate population contains duplicate identities.')
                        seen.add(video)
                        reason='eligible'
                        try:youtube_scenes.duration_ms(candidate.get('duration'))
                        except ValueError:reason='duration_unavailable_or_out_of_bounds'
                        if reason=='eligible':eligible+=1
                        selected=reason=='eligible' and len(entries)<command['max_candidates']
                        evidence=rules.child(key,index,'source');run=rules.child(key,index,'scan')
                        rows.append({'video_id':video,'evidence_id':evidence,'disposition':'selected' if selected else 'deferred' if reason=='eligible' else reason})
                        if selected:entries.append({'evidence_id':evidence,'run_id':run,'allowance_cents':100})
                    planning=0
                    origin=shortlist.get('discovery_plan',{}).get('agent_plan_id')
                    if origin:
                        proposal=self.scenes.find(current,origin,'discovery_plan')
                        source=self.read_run(proposal['run_id'])['planner']
                        if proposal.get('proposal',{}).get('contract')!='agent-video-discovery/v1':raise PackageConflict('The discovery planning provenance is unavailable.')
                        planning=rules.cents(source['settings'].get('max_run_cost_usd','0'))
                    manifest={'contract':rules.CONTRACT,'rows':rows}
                    self.scenes.store.put_reference(self.scenes.scope(),key,manifest)
                    manifest_written=True
                    batch={'id':key,'kind':'analysis_batch','title':'Bounded Gemini analysis plan','status':'current','state':'planned',
                        'actor_id':self.drafts.operator.id,'input_hash':digest(command),'contract':rules.CONTRACT,
                        'analysis_rubric':scene_rubric.reference(),
                        'shortlist_id':shortlist['id'],'brief_fingerprint':digest(current['brief']),
                        'discovery_coverage':result.get('coverage','partial'),'manifest_hash':digest(manifest),'expires_at':int(self.clock())+3600,'entries':entries,
                        'planning_allowance_cents':planning,'required_total_cents':planning+100*len(entries),
                        'population':{'retrieved':len(rows),'eligible':eligible,'selected':len(entries),
                                      'ineligible':len(rows)-eligible,'deferred':eligible-len(entries),
                                      'upstream_exclusions':len(result.get('excluded',[]))}}
                    saved=deepcopy(current);saved['revision']+=1;saved['preparation_drafts'].append(batch)
                    self.scenes.append(unit.drafts,saved);unit.commit()
            except BaseException:
                if manifest_written:
                    with self.drafts._storage.read() as records:
                        current=self.drafts.read_from(records)
                    if not any(x['id']==key for x in current['preparation_drafts']):self.scenes.store.discard_unreferenced(self.scenes.scope(),key)
                raise

    def authorize(self,command,settings):
        self.drafts.require('youtube:agent.run')
        with self.scenes.store.guard():
            consent_written=False
            try:
                with self.drafts._storage.write() as unit:
                    current=self.current(unit.drafts,command['store_id']);batch=self.find(current,command['batch_id'])
                    if batch.get('authorization_hash'):
                        if batch['authorization_hash']!=digest(command):raise PackageConflict('This batch already has different original authorization.')
                        return
                    self.valid(current,batch);self.manifest(batch)
                    if current['revision']!=command['revision']:raise PackageConflict('Reopen the exact plan before authorizing analysis.')
                    if batch['state']!='planned' or not batch['entries']:raise PackageConflict('This plan has no candidates awaiting authorization.')
                    if any(b.get('kind')=='analysis_batch' and b['id']!=batch['id'] and b.get('state')=='authorized'
                           and any(not any(a.get('scan_id')==e['run_id'] for a in current['preparation_drafts']) for e in b['entries'])
                           for b in current['preparation_drafts']):raise PackageConflict('Finish or cancel the other authorized batch first.')
                    if (settings.get('model')!=rules.MODEL or settings.get('profile')!='youtube_video'
                            or settings.get('charging_profile')!=PROFILE or settings.get('max_run_cost_usd')!='1.00'):
                        raise ValueError('Use the existing full-context Gemini URL profile with a US$1 per-scan ceiling.')
                    total=rules.cents(command['max_total_usd'])
                    if total<batch['required_total_cents']:raise ValueError('The total allowance must cover discovery planning and every full per-scan ceiling.')
                    if sum(a.get('source_kind')=='youtube_url' and a['status']=='current' for a in current['preparation_drafts'])+len(batch['entries'])>3:
                        raise ValueError('Withdraw old URL sources before authorizing this batch; at most three current sources are allowed.')
                    # Consent prose remains erasable. Immutable native history holds only its reference/hash.
                    consent={'reference':command['permission_reference']}
                    self.scenes.store.put_reference(self.scenes.scope(),command['operation_id'],consent)
                    consent_written=True
                    saved=deepcopy(current);target=self.find(saved,batch['id']);saved['revision']+=1
                    target.update(state='authorized',authorization_hash=digest(command),permission_id=command['operation_id'],
                                  permission_hash=digest(consent),max_total_cents=total,selection_id=settings['selection_id'],
                                  settings_hash=digest(settings),connection_id=settings['connection_id'])
                    self.scenes.append(unit.drafts,saved);unit.commit()
            except BaseException:
                if consent_written:
                    try:
                        with self.drafts._storage.read() as records:
                            self.drafts._require_store(records,command['store_id'])
                            current=self.drafts.read_from(records)
                    except Exception:
                        # An unavailable native confirmation cannot prove rollback.
                        # Preserve the reference and the original operation error.
                        pass
                    else:
                        key=command['operation_id']
                        referenced=any(a.get('id')==key or a.get('permission_id')==key
                                       for a in current['preparation_drafts'])
                        if not referenced:self.scenes.store.discard_unreferenced(self.scenes.scope(),key)
                raise

    def cancel(self,command):
        with self.scenes.store.guard(),self.drafts._storage.write() as unit:
            # Cancellation must remain possible after expiry, source loss or a brief correction.
            self.drafts.require('youtube:campaign.draft');self.drafts._require_store(unit.drafts,command['store_id'])
            current=self.drafts.read_from(unit.drafts);batch=self.find(current,command['batch_id'])
            if batch['actor_id']!=self.drafts.operator.id:raise PermissionError('Use your original analysis mandate.')
            if batch.get('cancel_hash'):
                if batch['cancel_hash']!=digest(command):raise PackageConflict('Recover the original cancellation command.')
                return
            saved=deepcopy(current);saved['revision']+=1;self.find(saved,batch['id']).update(state='cancelled',cancel_hash=digest(command))
            self.scenes.append(unit.drafts,saved);unit.commit()

    def rubric_for(self,current,binding):
        for batch in current['preparation_drafts']:
            if batch.get('kind')=='analysis_batch' and any(e['evidence_id']==binding.get('evidence_id') for e in batch['entries']):
                value=batch.get('analysis_rubric')
                return scene_rubric.validate(value) if value is not None else None
        return scene_rubric.reference()

    def check_run(self,records,run_id,settings,binding,*,require_source=True):
        if not binding:return
        current=self.drafts.read_from(records)
        for batch in current['preparation_drafts']:
            if batch.get('kind')!='analysis_batch':continue
            entry=next((e for e in batch['entries'] if e['evidence_id']==binding.get('evidence_id')),None)
            if entry is None:continue
            self.current(records,self.drafts._store_from(records));self.valid(current,batch)
            if (batch['state']!='authorized' or entry['run_id']!=run_id or batch.get('settings_hash')!=digest(settings)
                    or batch['actor_id']!=self.drafts.operator.id):raise PackageConflict('This scan is outside its current original batch mandate.')
            source=next((a for a in current['preparation_drafts'] if a['id']==entry['evidence_id']),None)
            if source is None:
                if require_source:raise PackageConflict('The original batch source has not been admitted.')
            else:
                consent=self.scenes.store.read(self.scenes.scope(),batch['permission_id'])
                if digest(consent)!=batch['permission_hash']:raise PackageConflict('The original batch consent changed.')
                row=next(r for r in self.manifest(batch)['rows'] if r['evidence_id']==entry['evidence_id'])
                expected=youtube_scenes.source(row['video_id'],600000,consent['reference'],batch['expires_at'],self.clock())
                if (source.get('kind')!='scene_evidence' or source['status']!='current'
                        or source.get('shortlist_id')!=batch['shortlist_id']
                        or self.scenes.store.read(self.scenes.scope(),entry['evidence_id'])!=expected):
                    raise PackageConflict('The admitted source differs from the exact URL and consent in the approved batch.')
            return

    def completed(self,current,batch,entry,settings):
        if batch['actor_id']!=self.drafts.operator.id or batch.get('settings_hash')!=digest(settings):
            raise PackageConflict('Recover the child in its original batch and account.')
        run=self.read_run(entry['run_id'])
        return (run['status']=='ready_for_review' and any(a.get('kind')=='scene_assessment'
                and a.get('scan_id')==entry['run_id'] and a.get('evidence_id')==entry['evidence_id']
                for a in current['preparation_drafts']))

    def prepare_entry(self,command,settings):
        with self.scenes.store.guard():
            with self.drafts._storage.read() as records:
                current=self.current(records,command['store_id']);batch=self.find(current,command['batch_id'])
                entry=next((e for e in batch['entries'] if e['evidence_id']==command['entry_id']),None)
                if entry is None or command['operation_id']!=entry['run_id']:raise PackageConflict('Recover the exact original child operation.')
                self.check_run(records,entry['run_id'],settings,{'evidence_id':entry['evidence_id']},require_source=False)
                consent=self.scenes.store.read(self.scenes.scope(),batch['permission_id'])
                if digest(consent)!=batch['permission_hash']:raise PackageConflict('The batch source-use permission changed.')
                row=next(r for r in self.manifest(batch)['rows'] if r['evidence_id']==entry['evidence_id'])
                # Revalidate the complete population, not a silently shrinking subset.
                actual=self.shortlist_result(batch['shortlist_id']).get('candidates',[])
                if (len(actual)!=len(self.manifest(batch)['rows'])
                        or {c['video_id'] for c in actual}!={r['video_id'] for r in self.manifest(batch)['rows']}):
                    raise PackageConflict('The candidate population changed. Inspect and plan again.')
                youtube_scenes.duration_ms(next(c for c in actual if c['video_id']==row['video_id']).get('duration'))
                source=next((a for a in current['preparation_drafts'] if a['id']==entry['evidence_id']),None)
            if source is None:
                self.scenes.command({'action':'attach_url','operation_id':entry['evidence_id'],'store_id':command['store_id'],
                    'revision':current['revision'],'shortlist_id':batch['shortlist_id'],'video_id':row['video_id'],
                    'permission_reference':consent['reference'],'expires_at':batch['expires_at']})
            return entry


    def project(self,current):
        output=[]
        for batch in current['preparation_drafts']:
            if batch.get('kind')!='analysis_batch':continue
            value=deepcopy(batch);rows=[];analyzed=0
            available=True
            try:
                manifest=self.manifest(batch);self.shortlist_result(batch['shortlist_id'])
                population=manifest['rows'] if batch['expires_at']>self.clock() else []
            except (LookupError,ValueError,PackageConflict,MetadataAccessError):population=[];available=False
            value['availability']='available' if available else 'unavailable'
            for entry in batch['entries']:
                row=next((r for r in population if r['evidence_id']==entry['evidence_id']),{})
                result=next((a for a in current['preparation_drafts'] if a.get('scan_id')==entry['run_id']),None)
                state='pending'
                if result:state=result['result']['scan_status'];analyzed+=1
                else:
                    try:run=self.read_run(entry['run_id']);state='interrupted' if run['status']=='running' else 'not_evaluated'
                    except LookupError:pass
                rows.append({**entry,**({'video_id':row['video_id']} if 'video_id' in row else {}),'state':state})
            value['entries']=rows;value['population'].update(analyzed=analyzed,not_evaluated=len(rows)-analyzed)
            if batch['state']!='cancelled':
                if batch['status']!='current' or batch['brief_fingerprint']!=digest(current['brief']):value['state']='stale'
                elif batch['expires_at']<=self.clock():value['state']='expired'
                elif not available:value['state']='unavailable'
                elif batch['state']=='authorized' and analyzed==len(rows):value['state']='complete'
            value['required_total_usd']=rules.dollars(batch['required_total_cents']);output.append(value)
        return output
